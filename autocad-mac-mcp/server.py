# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.2,<2", "pyproj>=3.6"]
# ///
"""MCP server for AutoCAD for Mac.

Each operation uses a unique LISP file and matching start, result and completion
files under ~/.acmcp. System Events sends the LOAD command to the active AutoCAD
window. The Mac runner uses pure AutoLISP.

Run:   uv run --python ">=3.11" --script server.py            (MCP over stdio)
Setup: uv run --python ">=3.11" --script server.py --setup    (open a test drawing first, verifies ~/.acmcp)
Test:  uv run --python ">=3.11" --script server.py --selftest (needs AutoCAD open with a drawing)
"""
import asyncio
import contextlib
import tempfile
import functools
import contextvars
import ctypes
import plistlib
import re
import fcntl
import json
import os
import stat
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

from mcp.server.fastmcp import FastMCP, Image

def _detect_autocad_bundle() -> str:
    env = os.environ.get("ACMCP_BUNDLE_ID", "").strip()
    if env:
        return env
    for year in ("2026", "2025", "2024"):
        app = Path(f"/Applications/Autodesk/AutoCAD {year}/AutoCAD {year}.app")
        if app.exists():
            return f"com.autodesk.AutoCAD{year}"
    return "com.autodesk.AutoCAD2026"


BUNDLE = _detect_autocad_bundle()
DIR = Path.home() / ".acmcp"
LSP, OUT, STARTED, DONE = DIR / "run.lsp", DIR / "out.txt", DIR / "started", DIR / "done"
LOCK_FLOCK = DIR / ".agent.flock"
AGENT_LOCK = DIR / "agent.lock"
DIR.mkdir(exist_ok=True, mode=0o700)

mcp = FastMCP("autocad-mac")
_LOCK = threading.Lock()  # legacy alias kept for callers/tests
_LEASE_GUARD = threading.Lock()
_TASK_TOKEN: contextvars.ContextVar[str | None] = contextvars.ContextVar("acmcp_task_token", default=None)
_ACTIVE_LEASE: dict[str, object] = {"token": None, "depth": 0, "fd": None, "task": None}
_OP_SEQ = 0
TARGET = DIR / "target"  # last drawing the caller asked for; every call re-checks it


class AutoCADBusyError(RuntimeError):
    """Raised when another process or concurrent same-process task holds the AutoCAD lease."""


def _canonical_path(path: str | Path) -> str:
    raw = os.path.expanduser(str(path).strip())
    if not raw:
        return ""
    resolved = os.path.realpath(raw)
    if len(resolved) > 1:
        resolved = resolved.rstrip("/")
    return resolved


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _read_agent_lock_info() -> dict:
    try:
        raw = AGENT_LOCK.read_text(encoding="utf-8").strip()
        if not raw:
            return {}
        if raw.startswith("{"):
            data = json.loads(raw)
            return data if isinstance(data, dict) else {"raw": raw}
        info: dict[str, object] = {"raw": raw}
        for part in raw.split():
            if "=" in part:
                k, v = part.split("=", 1)
                info[k] = int(v) if k == "pid" and v.isdigit() else v
        return info
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise AutoCADBusyError("A02: unreadable lease metadata") from exc


def _owner():
    try:
        task = asyncio.current_task()
    except RuntimeError:
        task = None
    return os.getpid(), threading.current_thread(), task


@contextlib.contextmanager
def session_lease(task: str = "autocad", agent: str = "autocad-mcp", blocking: bool = False):
    """Reentry requires the original process, thread, async task and logical token."""
    DIR.mkdir(exist_ok=True, mode=0o700)
    owner = _owner()
    reset = None
    with _LEASE_GUARD:
        active = _ACTIVE_LEASE
        token = active["token"]
        if token:
            if owner != active["owner"] or _TASK_TOKEN.get() != token:
                raise AutoCADBusyError("A02: concurrent task in same process")
            active["depth"] += 1
        else:
            fd = os.open(LOCK_FLOCK, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
            token = uuid.uuid4().hex
            tmp = DIR / f".agent.{token}.tmp"
            try:
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
                except BlockingIOError as exc:
                    raise AutoCADBusyError("A02: locked by another process") from exc
                if AGENT_LOCK.exists() or AGENT_LOCK.is_symlink():
                    pid = _read_agent_lock_info().get("pid")
                    if (type(pid) is not int or not 0 < pid <= 2147483647
                            or AGENT_LOCK.is_symlink() or _pid_alive(pid)):
                        raise AutoCADBusyError("A02: active or unrecognized agent.lock")
                meta = dict(agent=agent, pid=os.getpid(), task=task.split(":")[0],
                            token=token, started=time.strftime("%Y-%m-%dT%H:%M:%S%z"))
                with tmp.open("x", encoding="utf-8") as f:
                    json.dump(meta, f)
                os.replace(tmp, AGENT_LOCK)
                reset = _TASK_TOKEN.set(token)
                active.update(token=token, owner=owner, fd=fd, depth=1, task=task, unresolved=False)
            except BaseException:
                os.close(fd)
                tmp.unlink(missing_ok=True)
                raise
    try:
        yield token
    finally:
        with _LEASE_GUARD:
            active["depth"] -= 1
            if reset is not None:
                _TASK_TOKEN.reset(reset)
            if not active["depth"]:
                try:
                    if _read_agent_lock_info().get("token") == token:
                        AGENT_LOCK.unlink(missing_ok=True)
                finally:
                    fd = active["fd"]
                    active.clear()
                    active.update(token=None, depth=0, fd=None, task=None)
                    os.close(fd)


def _serialized(fn):
    @functools.wraps(fn)
    def call(*args, **kwargs):
        with session_lease(fn.__name__):
            return fn(*args, **kwargs)
    return call


@contextlib.contextmanager
def batch_focus():
    """Restore the original input source, frontmost app and environment on exit."""
    previous = os.environ.get("ACMCP_KEEP_FOCUS")
    front = _frontmost()
    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    restore = None
    try:
        restore = _switch_to_ascii_input_source()
        yield
    finally:
        if previous is None:
            os.environ.pop("ACMCP_KEEP_FOCUS", None)
        else:
            os.environ["ACMCP_KEEP_FOCUS"] = previous
        # Restore both independently. A cleanup failure must not mask the CAD error.
        for action in (restore, lambda: front and front != BUNDLE and _frontmost() == BUNDLE
                       and _osa(f'tell application id {_lsp_str(front)} to activate', retry=False)):
            if action:
                try:
                    action()
                except Exception as exc:
                    print(f"[A07] focus cleanup failed ({type(exc).__name__})", file=sys.stderr)


def missing_references():
    return bool(_ACTIVE_LEASE.get("unresolved"))


def _next_op_id() -> str:
    global _OP_SEQ
    with _LEASE_GUARD:
        _OP_SEQ += 1
        seq = _OP_SEQ
    return f"{os.getpid()}_{seq:04d}_{uuid.uuid4().hex[:6]}"
# Dialogs it is always safe to answer without asking (nothing is lost).
SAFE_DIALOGS = {
    "Font Not Found": "Replace",
    "Proxy Information": "OK",
    "未找到字体": "替换",
    "代理信息": "确定",
    "文件已恢复": "取消",
    "Files Recovered": "Cancel",
    "Drawing Recovery": "Close",
    # Common Chinese renovation / TArch DWG open popups (Codex real-world field report)
    "不支持的对象": "确定",
    "Unsupported Objects": "OK",
    "未找到参照": "忽略未解决的参照文件",
    "未解析的参照": "忽略未解决的参照文件",
    "Unresolved Reference": "Ignore unresolved reference files",
    # Non-Autodesk / third-party Chinese CAD (TArch / ZWCAD / GstarCAD) Foreign DWG alert window
    "外来 DWG 文件": "继续打开 DWG 文件",
    "此 DWG 文件不是使用 Autodesk": "继续打开 DWG 文件",
    "Foreign DWG": "Continue opening DWG file",
    "not developed or licensed by Autodesk": "Continue opening DWG file",
}


def _menu_bar_names() -> list[str]:
    raw = _osa(
        'tell application "System Events" to tell process "AutoCAD" to get name of every menu bar item of menu bar 1',
        timeout=15,
    )
    return [n.strip() for n in raw.split(",") if n.strip()]


def _window_menu_items() -> list[str]:
    menus = _menu_bar_names()
    win_menus = [m for m in ("Window", "窗口") if m in menus]
    if not win_menus:
        if (any(m.startswith("AutoCAD") for m in menus) and {"File", "文件"}.intersection(menus)
                and {"Help", "帮助"}.intersection(menus)
                and all(m.startswith("AutoCAD") or m in {"Apple", "苹果", "File", "文件",
                        "Edit", "编辑", "Help", "帮助", "View", "视图"} for m in menus)):
            return []
        raise RuntimeError("A05: unknown AutoCAD menu state")
    for menu_name in win_menus:
        try:
            raw = _osa(
                f'tell application "System Events" to tell process "AutoCAD" to set namesList to name of every menu item of menu "{menu_name}" of menu bar 1',
                'set resultList to {}',
                'repeat with itemName in namesList',
                'if contents of itemName is not missing value then set end of resultList to contents of itemName',
                'end repeat',
                'set AppleScript\'s text item delimiters to character id 30',
                'return resultList as text', timeout=15)
            if not raw:
                raise ValueError("empty menu")
            return raw.split(chr(30))
        except Exception as exc:
            last_error = exc
    raise RuntimeError("A05: failed to read AutoCAD Window menu") from last_error


def _open_docs_full() -> list[tuple[str, str, str]]:
    items = _window_menu_items()
    out = []
    for item in items:
        # Commands include a drawing name, but have no document identity.
        if re.fullmatch(r"(?:New Task for .+\.(?:dwg|dxf|dwt)|.+\.(?:dwg|dxf|dwt)\s*的新任务)", item, re.I):
            continue
        if re.fullmatch(r"(?:Drawing|图形|绘图)\s*\d+\.dwg\s*\*?", item, re.I):
            # Unsaved drawings participate in enumeration, never in full-path matching.
            out.append((item.rstrip("* "), "", item))
            continue
        name, sep, rest = item.partition(" - /")
        if sep:
            full = "/" + rest
            if not name or Path(full).name != name:
                raise RuntimeError("A05: ambiguous drawing menu item")
            out.append((name, _canonical_path(full), item))
        elif any(ext in item.lower() for ext in (".dwg", ".dxf", ".dwt")):
            raise RuntimeError("A05: unrecognized drawing menu item")
    if items and not out:
        raise RuntimeError("A05: cannot establish open drawing identities")
    return out


def _open_docs() -> list[str]:
    """Names of open drawings (Window menu). Empty on the Start tab or while loading."""
    return [name for name, _, _ in _open_docs_full()]


def is_doc_open(path: str | Path) -> bool:
    """Return True if the exact canonical file path is currently open in AutoCAD."""
    if not _running():
        return False
    want = _canonical_path(path)
    return any(full == want for _, full, _ in _open_docs_full())


def _active_doc_path() -> str:
    raw = _run_lisp('(if (= (getvar "DWGTITLED") 0) (getvar "DWGNAME") '
                    '(strcat (getvar "DWGPREFIX") (getvar "DWGNAME")))', 120, allow_retry=True).strip().strip('"')
    if not raw.startswith("/"):
        if re.fullmatch(r"(?:Drawing|图形|绘图)\s*\d+\.dwg", raw, re.I):
            return ""
        raise RuntimeError("A01: invalid active path receipt")
    return _canonical_path(raw)


def _launch() -> None:
    """Retry only a cold start that lost its process, never a busy session."""
    cold = not _running()
    if cold:
        subprocess.run(["open", "-b", BUNDLE], check=True, timeout=30)
    seen = not cold
    retried = False
    missing = 0
    for _ in range(60):
        if not _running():
            # LaunchServices may return before the process first appears.
            missing += 1
            if seen or missing >= 3:
                if not cold or retried:
                    raise RuntimeError("A05: AutoCAD exited before its menu was ready")
                subprocess.run(["open", "-b", BUNDLE], check=True, timeout=30)
                seen, retried, missing = False, True, 0
            time.sleep(2)
            continue
        seen = True
        try:
            _osa('tell application "System Events" to tell process "AutoCAD" to get name of menu bar 1', timeout=10)
        except subprocess.CalledProcessError as e:
            err = (e.stderr or "") + (e.stdout or "")
            if "不允许辅助访问" in err or "not allowed assistive access" in err:
                raise PermissionError(
                    "macOS Accessibility denied for osascript (-1719). "
                    "Re-enable Accessibility for Antigravity / terminal in System Settings -> Privacy & Security -> Accessibility. "
                    f"Details: {err.strip()}"
                ) from e
        except TimeoutError:
            pass
        else:
            if cold:
                time.sleep(0.5)
            if _running():
                return
        time.sleep(2)
    raise TimeoutError("AutoCAD did not start within 120s")


def _clear_safe_dialogs() -> dict | None:
    """Answer dialogs from SAFE_DIALOGS; return the first one that needs a human, else None."""
    for _ in range(40):  # a drawing can miss a dozen fonts; a click during the sheet animation is ignored
        d = _dialog()
        if not d:
            return None
        hit = next((b for k, b in SAFE_DIALOGS.items() if k in d["text"] and b in d["buttons"]), None)
        if "安全问题" in d["text"] or "Security Concern" in d["text"]:
            return d
        if not hit:
            return d
        if any(key in d["text"] for key in ("未找到参照", "未解析的参照", "Unresolved Reference")):
            _ACTIVE_LEASE["unresolved"] = True
        wname = (d.get("window") or "").replace("\\", "\\\\").replace('"', '\\"')
        if wname:
            _osa(
                f'tell application "System Events" to tell process "AutoCAD" to '
                f'click button "{hit}" of (first window whose name is "{wname}")', retry=False
            )
        else:
            _osa(f'tell application "System Events" to tell process "AutoCAD" to click button "{hit}" of window 1', retry=False)
        time.sleep(1.5)
    return _dialog()


def ensure(path: str = "") -> str:
    """Make `path` (or the remembered target) the active drawing: launch AutoCAD, open the
    file, answer safe dialogs, switch to it, and verify full canonical path. Returns active drawing name."""
    with session_lease("ensure"):
        return _ensure(path)


def _ensure(path: str) -> str:
    if not path:
        path = TARGET.read_text(encoding="utf-8").strip() if TARGET.exists() else ""
    _launch()
    if _dialog():
        raise RuntimeError("A08: resolve the pre-existing AutoCAD dialog before opening a drawing")
    docs_full = _open_docs_full()
    if not path:
        if not docs_full:
            raise RuntimeError("no drawing open and no target remembered: call autocad_target(path) first")
        path = _active_doc_path()
        if not path:
            raise RuntimeError("A01: save the current drawing or choose a saved file")
    want_real = _canonical_path(path)
    name = Path(want_real).name
    if not any(full == want_real for _, full, _ in docs_full):
        if not Path(want_real).exists():
            raise FileNotFoundError(want_real)
        subprocess.run(["open", "-b", BUNDLE, want_real], check=True, timeout=30)
        for _ in range(150):
            time.sleep(2)
            d = _clear_safe_dialogs()
            if d:
                raise RuntimeError(f"open blocked by dialog {d['buttons']}: {d['text']} -> autocad_dialog(press=...)")
            if any(full == want_real for _, full, _ in _open_docs_full()):
                time.sleep(2)
                break
        else:
            raise TimeoutError(f"{want_real} did not open within 300s")
    active_real = _active_doc_path()
    if active_real != want_real:
        _switch(name, expected_path=want_real)
        active_real = _active_doc_path()
    if active_real != want_real:
        raise RuntimeError(
            f"A01: active drawing verification failed after switch: expected {want_real!r}, got {active_real!r}"
        )
    TARGET.write_text(active_real, encoding="utf-8")
    return Path(active_real).name


def _running() -> bool:
    status = subprocess.run(["pgrep", "-f", r"AutoCAD 20[0-9][0-9]\.app/Contents/MacOS/AutoCAD($| )"], capture_output=True).returncode
    if status not in (0, 1):
        raise RuntimeError("A05: could not check AutoCAD process state")
    return status == 0


def _frontmost() -> str:
    return subprocess.run(["osascript", "-e", 'tell application "System Events" to get bundle identifier of first process whose frontmost is true'], capture_output=True, text=True, timeout=10).stdout.strip()


def _switch(name: str, expected_path: str | Path | None = None) -> None:
    docs_full = _open_docs_full()
    if expected_path is not None:
        want = _canonical_path(expected_path)
        hits = [raw for _, full, raw in docs_full if full == want]
        if len(hits) != 1:
            raise ValueError(f"A01: {len(hits)} open drawings match canonical path {want!r}: {docs_full}")
    else:
        hits = [raw for nm, _, raw in docs_full if name.lower() in nm.lower()]
        if len(hits) != 1:
            raise ValueError(f"{len(hits)} drawings match {name!r}: {hits}")
    item_esc = hits[0].replace("\\", "\\\\").replace('"', '\\"')
    for menu_name in ("Window", "窗口"):
        try:
            _osa(
                f'tell application "System Events" to tell process "AutoCAD" to click menu item "{item_esc}" of menu "{menu_name}" of menu bar 1',
                retry=False,
            )
            time.sleep(2)
            return
        except Exception:
            continue
    raise RuntimeError(f"failed to click Window menu item {hits[0]!r}")


def _osa(*lines: str, timeout: float = 45, retry: bool = True) -> str:
    """Run AppleScript lines; only retry read-only queries (retry=False for mutating clicks/keys)."""
    cmd = ["osascript", *sum((["-e", l] for l in lines), [])]
    attempts = (1, 2) if retry else (1,)
    for attempt in attempts:
        try:
            return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
        except subprocess.TimeoutExpired:
            if attempt == attempts[-1]:
                raise TimeoutError("AutoCAD is not responding to Apple events (busy regenerating, or a modal dialog is open)")
            time.sleep(3)


def _switch_to_ascii_input_source():
    """Explicitly switch macOS keyboard layout to native ABC/US (NEVER leave Doubao/Sogou/WeChat/Pinyin IME active!).

    Note: Third-party Chinese IMEs (Doubao / Sogou / WeChat / Apple Pinyin) often declare themselves
    ASCII-capable, so TISCopyCurrentASCIICapableKeyboardInputSource() can return the Chinese IME itself
    and swallow '(' or '"' in AutoCAD's command line! Enumerating native com.apple.keylayout.ABC / US
    completely eliminates IME keystroke corruption across all Macs.
    """
    try:
        carbon = ctypes.CDLL("/System/Library/Frameworks/Carbon.framework/Carbon")
        cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
        cf.CFArrayGetCount.argtypes = [ctypes.c_void_p]
        cf.CFArrayGetCount.restype = ctypes.c_long
        cf.CFArrayGetValueAtIndex.argtypes = [ctypes.c_void_p, ctypes.c_long]
        cf.CFArrayGetValueAtIndex.restype = ctypes.c_void_p
        cf.CFStringGetCString.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_long, ctypes.c_uint32]
        cf.CFStringGetCString.restype = ctypes.c_bool
        cf.CFRelease.argtypes = [ctypes.c_void_p]
        cf.CFRetain.argtypes = [ctypes.c_void_p]
        cf.CFRetain.restype = ctypes.c_void_p
        carbon.TISCopyCurrentKeyboardInputSource.restype = ctypes.c_void_p
        carbon.TISCreateInputSourceList.argtypes = [ctypes.c_void_p, ctypes.c_bool]
        carbon.TISCreateInputSourceList.restype = ctypes.c_void_p
        carbon.TISGetInputSourceProperty.argtypes = [ctypes.c_void_p, ctypes.c_void_p]
        carbon.TISGetInputSourceProperty.restype = ctypes.c_void_p
        carbon.TISSelectInputSource.argtypes = [ctypes.c_void_p]
        carbon.TISSelectInputSource.restype = ctypes.c_int32
        carbon.TISCopyCurrentASCIICapableKeyboardInputSource.restype = ctypes.c_void_p

        k_id = ctypes.c_void_p.in_dll(carbon, "kTISPropertyInputSourceID")
        prev = carbon.TISCopyCurrentKeyboardInputSource()

        def _src_id(src) -> str:
            if not src:
                return ""
            val = carbon.TISGetInputSourceProperty(src, k_id)
            if not val:
                return ""
            buf = ctypes.create_string_buffer(256)
            if cf.CFStringGetCString(val, buf, 256, 0x08000100):  # kCFStringEncodingUTF8
                return buf.value.decode("utf-8", errors="ignore")
            return ""

        target = None
        preferred = ("com.apple.keylayout.ABC", "com.apple.keylayout.US", "com.apple.keylayout.British")
        src_list = carbon.TISCreateInputSourceList(None, False)
        if src_list:
            best_rank = 999
            count = cf.CFArrayGetCount(src_list)
            for idx in range(count):
                s = cf.CFArrayGetValueAtIndex(src_list, idx)
                sid = _src_id(s)
                if sid in preferred:
                    rank = preferred.index(sid)
                    if rank < best_rank:
                        best_rank = rank
                        target = s
                elif best_rank == 999 and sid.startswith("com.apple.keylayout.") and "Chinese" not in sid:
                    best_rank = 50
                    target = s
            if target:
                cf.CFRetain(target)
            cf.CFRelease(src_list)

        if not target:
            target = carbon.TISCopyCurrentASCIICapableKeyboardInputSource()

        if target:
            carbon.TISSelectInputSource(target)
            time.sleep(0.2)
            carbon.TISSelectInputSource(target)
            cf.CFRelease(target)
        return lambda: (carbon.TISSelectInputSource(prev), cf.CFRelease(prev)) if prev else None
    except Exception:
        return lambda: None


_FRONT_GUARD = (f'tell application "System Events" to if (bundle identifier of first process '
                f'whose frontmost is true) is not "{BUNDLE}" then error "A07 focus lost"')


def _send_keys(text: str, *, recovery_markers=(), allow_cancel: bool = False) -> None:
    """Focus AutoCAD, verify it is frontmost, cancel any pending command, type text + Return."""
    text = text.replace("\\", "\\\\").replace('"', '\\"')
    prev = _frontmost()
    for _ in range(10):
        subprocess.run(["open", "-b", BUNDLE], capture_output=True, timeout=10)
        _osa(
            f'tell application id "{BUNDLE}" to activate',
            f'tell application "System Events" to tell (first process whose bundle identifier is "{BUNDLE}") to set frontmost to true',
            f'tell application "System Events" to tell (first process whose bundle identifier is "{BUNDLE}") to if (count of windows) > 0 then perform action "AXRaise" of window 1',
            "delay 0.3",
        )
        front = subprocess.run(["osascript", "-e", 'tell application "System Events" to get bundle identifier of first process whose frontmost is true'], capture_output=True, text=True, timeout=10).stdout.strip()
        if front == BUNDLE:
            break
        time.sleep(0.25)
    else:
        raise RuntimeError(f"AutoCAD is not frontmost (got {front!r}); refusing to type")
    restore_ime = _switch_to_ascii_input_source()
    try:
        time.sleep(0.2)
        cancel = (_FRONT_GUARD, 'tell application "System Events" to key code 53') * 2
        if recovery_markers:
            if any(p.exists() for p in recovery_markers):
                return
            if not allow_cancel:
                # A late first trigger may already be executing a write. Never send Escape on recovery.
                cancel = ()
        _osa(
            *cancel, "delay 0.2", _FRONT_GUARD,
            f'tell application "System Events" to keystroke "{text}"',
            "delay 0.25", _FRONT_GUARD,
            'tell application "System Events" to key code 36',  # Return
            retry=False,
        )
        time.sleep(0.3)
    finally:
        try:
            restore_ime()
        finally:
            if prev and prev != BUNDLE and os.environ.get("ACMCP_KEEP_FOCUS") != "1" and _frontmost() == BUNDLE:
                subprocess.run(["osascript", "-e", f'tell application id "{prev}" to activate'], capture_output=True, timeout=10)


def _wrap(
    code: str,
    *,
    out_path: Path | None = None,
    started_path: Path | None = None,
    done_path: Path | None = None,
    op_id: str = "",
    expected_path: str | Path | None = None,
) -> str:
    out = str(out_path or OUT).replace("\\", "/")
    started = str(started_path or STARTED).replace("\\", "/")
    done = str(done_path or DONE).replace("\\", "/")
    op_hdr = f'(princ {_lsp_str(f"OP:{op_id}" + chr(10))} _mcp_f)\n' if op_id else ""
    done_write = f'(princ {_lsp_str(op_id)} _mcp_f) ' if op_id else ""

    if expected_path is not None:
        raw_p = str(Path(expected_path)).replace("\\", "/")
        real_p = _canonical_path(expected_path).replace("\\", "/")
        body = f"""(defun _mcp_main ()
  (setq _mcp_cur (strcat (getvar "DWGPREFIX") (getvar "DWGNAME")))
  (if (or (= (getvar "DWGTITLED") 0)
          (not (or (= _mcp_cur {_lsp_str(raw_p)})
                   (= _mcp_cur {_lsp_str(real_p)}))))
    (strcat "A01_WRONG_DRAWING: expected " {_lsp_str(real_p)} ", got " _mcp_cur)
    (progn {code})))"""
    else:
        body = f"(defun _mcp_main () {code})"

    return f"""(if (not (findfile {_lsp_str(started)}))
  (progn
    (setq _mcp_s (open {_lsp_str(started)} "w"))
    (if (not _mcp_s) (exit))
    (close _mcp_s)
    (if (not (findfile {_lsp_str(started)})) (exit))
    {body}
    (setq _mcp_r (vl-catch-all-apply '_mcp_main nil))
    (setq _mcp_f (open {_lsp_str(out)} "w"))
    {op_hdr}(if (vl-catch-all-error-p _mcp_r)
      (princ (strcat "ERROR: " (vl-catch-all-error-message _mcp_r)) _mcp_f)
      (princ (vl-prin1-to-string _mcp_r) _mcp_f))
    (close _mcp_f)
    (setq _mcp_f (open {_lsp_str(done)} "w")) {done_write}(close _mcp_f)))
(princ)
"""


def _write_target(path=""):
    target = path or (TARGET.read_text(encoding="utf-8").strip() if TARGET.is_file() else "")
    if not target or not Path(target).is_file():
        raise RuntimeError("A01: bind an existing drawing using autocad_target before writing")
    return str(target)


def run_lisp(
    code: str,
    timeout: float = 30,
    *,
    expected_path: str | Path | None = None,
    allow_retry: bool = False,
) -> str:
    with session_lease("run_lisp"):
        if not allow_retry:
            expected_path = _write_target(expected_path)
        return _run_lisp(code, timeout, expected_path=expected_path, allow_retry=allow_retry)


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _parse_op_receipt(out_path: Path, done_path: Path, op_id: str) -> str | None:
    if not done_path.exists() or not out_path.exists():
        return None
    done_tok = _read_text_auto(done_path).strip()
    if done_tok != op_id:
        return None
    body = _read_text_auto(out_path)
    prefix = f"OP:{op_id}\n"
    if not body.startswith(prefix):
        return None
    return body[len(prefix):]


def _run_lisp(
    code: str,
    timeout: float,
    *,
    expected_path: str | Path | None = None,
    allow_retry: bool = False,
) -> str:
    if not _running():
        raise RuntimeError("AutoCAD is not running: call autocad_target(path) to launch it and open the drawing")
    if not _open_docs():
        raise RuntimeError("no drawing is open (Start tab): call autocad_target(path)")
    op_id = _next_op_id()
    lsp_file = DIR / f"run_{op_id}.lsp"
    out_file = DIR / f"out_{op_id}.txt"
    started_file = DIR / f"started_{op_id}"
    done_file = DIR / f"done_{op_id}"
    for p in (lsp_file, out_file, started_file, done_file):
        p.unlink(missing_ok=True)
    lsp_src = _wrap(
        code,
        out_path=out_file,
        started_path=started_file,
        done_path=done_file,
        op_id=op_id,
        expected_path=expected_path,
    )
    try:
        lsp_file.write_bytes(lsp_src.encode("gb18030"))
    except UnicodeEncodeError:
        lsp_file.write_text(lsp_src, encoding="utf-8")
    # Pure ASCII trigger works even on Macs with Chinese usernames or spaces in $HOME!
    load_cmd = f'(load (strcat (getenv "HOME") "/.acmcp/{lsp_file.name}"))'
    try:
        _send_keys(load_cmd)
        t0 = time.time()
        last_dlg_chk = t0
        retried = False
        while time.time() - t0 < timeout:
            res = _parse_op_receipt(out_file, done_file, op_id)
            if res is not None:
                stripped = res.strip().strip('"')
                if stripped.startswith("A01_WRONG_DRAWING:"):
                    raise RuntimeError(stripped)
                return res
            # Retry only the same guarded LOAD. Both triggers point to the same
            # per-operation start marker, drawing guard and receipt (one CAD writer).
            markers = (started_file, done_file, out_file)
            if ((allow_retry or expected_path) and not retried and time.time() - t0 > 3.5
                    and not any(p.exists() for p in markers)):
                if _clear_safe_dialogs():
                    raise TimeoutError("A06: dialog blocked recovery")
                if not any(p.exists() for p in markers):
                    retried = True
                    # Read-only queries (expected_path is None) may safely send Escape before retrying
                    # to clear a truncated Lisp reader prompt '(("_>' if OS UI interrupted keystrokes.
                    if allow_retry and expected_path is None:
                        _send_keys(load_cmd, recovery_markers=markers, allow_cancel=True)
                    else:
                        _send_keys(load_cmd, recovery_markers=markers)
            if time.time() - last_dlg_chk > 1.0:
                last_dlg_chk = time.time()
                d = _clear_safe_dialogs()
                if d:
                    raise TimeoutError(f"AutoCAD is blocked by a dialog {d['buttons']}: {d['text']} -> autocad_dialog(press=...)")
            time.sleep(0.2)
        d = _dialog()
        if d:
            raise TimeoutError(f"AutoCAD is blocked by a dialog {d['buttons']}: {d['text']} -> autocad_dialog(press=...)")
        raise TimeoutError(
            f"AutoCAD did not respond in {timeout}s (op_id={op_id}, started={started_file.exists()}). "
            "Is the command line free? Does the terminal have Accessibility permission?"
        )
    finally:
        for p in (lsp_file, out_file, started_file, done_file):
            p.unlink(missing_ok=True)


@mcp.tool()
def autocad_target(path: str = "") -> str:
    """Point every following call at this .dwg: launches AutoCAD if it is not running,
    opens the file if it is not open, answers harmless dialogs (missing fonts), switches
    to it, and remembers it. No path = re-check the remembered target. Returns
    'ready: <name>'. Call this first; nothing else needs the app clicked."""
    return "ready: " + ensure(path)


@mcp.tool()
def autocad_lisp(code: str, timeout: float = 30, drawing: str = "") -> str:
    """Run AutoLISP in the active AutoCAD drawing and return the value of the last
    expression (printed with prin1). Pure AutoLISP only: entget/entmake/ssget/
    tblnext/getvar/setvar/command work; vla-*/vlax-* (ActiveX) do NOT exist on Mac.
    Multiple expressions are allowed; the last one is the return value.
    drawing = .dwg path to open/switch to first (else the remembered target is checked)."""
    with session_lease("autocad_lisp"):
        exp = _write_target(drawing)
        _ensure(exp)
        return _run_lisp(code, timeout, expected_path=exp, allow_retry=False)


@mcp.tool()
def autocad_command(command: str | list[str], timeout: float = 30, drawing: str = "") -> str:
    """Run a native AutoCAD command sequence, e.g. 'ZOOM E' or
    'CIRCLE 0,0 10' or '_.LAYER _M IRRIGATION'. Pass a list for paths containing spaces
    and empty confirmations. A legacy string is split on whitespace. Returns 'OK' or an error.
    drawing = .dwg path to open/switch to first (else the remembered target is checked)."""
    with session_lease("autocad_command"):
        exp = _write_target(drawing)
        _ensure(exp)
        tokens = command.split() if isinstance(command, str) else command
        if not tokens or not all(isinstance(t, str) for t in tokens):
            raise ValueError("H06: expected command tokens")
        args = " ".join(_lsp_str(t) for t in tokens)
        return _run_lisp(f'(command {args}) "OK"', timeout, expected_path=exp, allow_retry=False)


@mcp.tool()
def autocad_drawing_info() -> str:
    """Name/path of the active drawing, its units, extents, layer list, and
    entity count of model space."""
    return run_lisp("""
      (setq _n 0 _ss (ssget "_X" '((410 . "Model"))))
      (if _ss (setq _n (sslength _ss)))
      (setq _lay nil _t (tblnext "LAYER" T))
      (while _t (setq _lay (cons (cdr (assoc 2 _t)) _lay) _t (tblnext "LAYER")))
      (list (cons "name" (getvar "DWGNAME")) (cons "path" (getvar "DWGPREFIX"))
            (cons "insunits" (getvar "INSUNITS"))
            (cons "extmin" (getvar "EXTMIN")) (cons "extmax" (getvar "EXTMAX"))
            (cons "entities" _n) (cons "layers" (reverse _lay)))""", 60, allow_retry=True)


@mcp.tool()
@_serialized
def autocad_entities(layer: str = "*", types: str = "*", limit: int = 200, to_file: str = "") -> str:
    """List model-space entities, one per line, tab-separated:
    handle  type  layer  [block name]  x,y[;bulge] ...  (3-decimal precision; LWPOLYLINE gives all
    vertices with bulge, CIRCLE/ARC give centre then radius[,start,end] in the last columns).
    layer/types accept AutoCAD wildcards, e.g. layer='IRRIG*', types='LWPOLYLINE,LINE'.
    Set to_file='/path.tsv' to write everything there (no limit) and get back only the count."""
    path = to_file or str(DIR / f"entities_{uuid.uuid4().hex}.tsv")
    r = run_lisp(f"""
      (defun _s (_x) (rtos _x 2 3))
      (setq _ss (ssget "_X" '((0 . {_lsp_str(types)}) (8 . {_lsp_str(layer)}) (410 . "Model"))) _i 0 _n 0
            _f (open {_lsp_str(path)} "w") _max {0 if to_file else int(limit)})
      (if _ss (while (and (< _i (sslength _ss)) (or (= _max 0) (< _i _max)))
        (setq _e (entget (ssname _ss _i)) _t (cdr (assoc 0 _e)))
        (princ (strcat (cdr (assoc 5 _e)) "\t" _t "\t" (cdr (assoc 8 _e)) (if (assoc 2 _e) (strcat "\t" (cdr (assoc 2 _e))) "")) _f)
        (foreach _g _e (cond ((or (= (car _g) 10) (= (car _g) 11)) (princ (strcat "\t" (_s (cadr _g)) "," (_s (caddr _g))) _f))
                             ((= (car _g) 42) (if (/= 0.0 (cdr _g)) (princ (strcat ";" (_s (cdr _g))) _f)))))
        (if (member _t '("CIRCLE" "ARC")) (princ (strcat "\t" (_s (cdr (assoc 40 _e)))) _f))
        (if (= _t "ARC") (princ (strcat "\t" (_s (cdr (assoc 50 _e))) "\t" (_s (cdr (assoc 51 _e)))) _f))
        (princ "\n" _f) (setq _i (1+ _i) _n (1+ _n))))
      (close _f) (list (if _ss (sslength _ss) 0) _n)""", 300, allow_retry=True)
    total, written = r.strip("() ").split()
    if to_file:
        return f"{written} of {total} matching entities written to {path}"
    return f"# {written} of {total} matching entities (limit={limit}; use to_file for all)\n" + _read_text_auto(Path(path))


@mcp.tool()
def autocad_drawings() -> str:
    """List open drawings (from AutoCAD's Window menu); the active one is marked with *."""
    with session_lease("autocad_drawings"):
        _launch()
        names = _open_docs()
        if not names:
            return "(no drawing open — Start tab)"
        active = _run_lisp('(getvar "DWGNAME")', 60, allow_retry=True).strip('"')
        return "\n".join(("* " if n == active else "  ") + n for n in names)


@mcp.tool()
def autocad_switch_drawing(name: str) -> str:
    """Make another open drawing active. name = file name as shown in autocad_drawings
    (a unique substring is enough). Returns the new active drawing name."""
    with session_lease("autocad_switch_drawing"):
        matches = [path for nm, path, _ in _open_docs_full() if name.lower() in nm.lower()]
        if len(matches) != 1:
            raise ValueError("A01: expected one matching drawing")
        if not matches[0]:
            raise ValueError("A01: save the untitled drawing before switching to it as a write target")
        return _ensure(matches[0])


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _draw_lisp(ents: list) -> str:
    """Translate entity dicts into entmake calls. Coordinates are drawing units."""
    out = []
    for e in ents:
        t, lay = e["type"].upper(), _lsp_str(e.get("layer", "0"))
        pts = e.get("points", [])
        if t == "POLYLINE":
            closed = 1 if e.get("closed") else 0
            vs = " ".join(f"(cons 10 (list {x} {y}))" for x, y in pts)
            out.append(f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {lay}) (cons 100 "AcDbPolyline") (cons 90 {len(pts)}) (cons 70 {closed}) {vs}))')
        elif t == "LINE":
            (x0, y0), (x1, y1) = pts[:2]
            out.append(f'(entmake (list (cons 0 "LINE") (cons 8 {lay}) (cons 10 (list {x0} {y0} 0)) (cons 11 (list {x1} {y1} 0))))')
        elif t == "CIRCLE":
            (x, y), r = pts[0], e["radius"]
            out.append(f'(entmake (list (cons 0 "CIRCLE") (cons 8 {lay}) (cons 10 (list {x} {y} 0)) (cons 40 {r})))')
        elif t == "TEXT":
            (x, y) = pts[0]
            out.append(f'(entmake (list (cons 0 "TEXT") (cons 8 {lay}) (cons 10 (list {x} {y} 0)) (cons 40 {e.get("height", 2.5)}) (cons 1 {_lsp_str(e["text"])})))')
        elif t == "INSERT":
            (x, y) = pts[0]
            out.append(f'(entmake (list (cons 0 "INSERT") (cons 8 {lay}) (cons 2 {_lsp_str(e["block"])}) (cons 10 (list {x} {y} 0)) (cons 50 {e.get("rotation", 0)}) (cons 41 {e.get("scale", 1)}) (cons 42 {e.get("scale", 1)}) (cons 43 {e.get("scale", 1)})))')
        else:
            raise ValueError(f"unsupported type {t}")
    layers = {e.get("layer", "0") for e in ents}
    mk = " ".join(f'(if (not (tblsearch "LAYER" {_lsp_str(l)})) (entmake (list (cons 0 "LAYER") (cons 100 "AcDbSymbolTableRecord") (cons 100 "AcDbLayerTableRecord") (cons 2 {_lsp_str(l)}) (cons 70 0) (cons 62 7))))' for l in layers)
    return f"{mk} (setq _n 0) (foreach _x (list {' '.join(out)}) (if _x (setq _n (1+ _n)))) _n"


@mcp.tool()
@_serialized
def autocad_draw(entities: list[dict]) -> str:
    """Draw entities in the active drawing (one undo step per call: autocad_command('U')).
    Each dict: {"type": "polyline"|"line"|"circle"|"text"|"insert", "layer": "...",
    "points": [[x,y],...], plus "closed": true (polyline), "radius" (circle),
    "text"/"height" (text), "block"/"rotation"/"scale" (insert)}. Coordinates in
    drawing units. Missing layers are created. Returns the number of entities made."""
    n = run_lisp(_draw_lisp(entities), 300, expected_path=_write_target())
    return f"{n} entities drawn"


def _transformer(epsg: int, inverse: bool = False):
    from pyproj import Transformer
    a, b = f"EPSG:{epsg}", "EPSG:4326"
    return Transformer.from_crs(*((b, a) if inverse else (a, b)), always_xy=True)


@mcp.tool()
@_serialized
def autocad_kml_export(layers: str, out_path: str, dx: float = 0, dy: float = 0, epsg: int = 26191) -> str:
    """Export polylines/lines/circles/arcs/block-inserts on `layers` (wildcards, comma-separated)
    to a KML file. Drawing coords are shifted by (dx, dy) into the projected CRS `epsg`
    (default 26191 = Merchich / Nord Maroc), then converted to WGS84. Closed polylines
    become polygons, open ones lines, circles polygons, inserts/circles<2m points."""
    import math
    tsv = DIR / "kml_export.tsv"
    autocad_entities(layer=layers, types="LWPOLYLINE,LINE,CIRCLE,ARC,INSERT", to_file=str(tsv))
    tr = _transformer(epsg)
    def ll(x, y):
        lon, lat = tr.transform(x + dx, y + dy); return f"{lon},{lat},0"
    pm = []
    for line in tsv.read_text().splitlines():
        f = line.split("\t"); t, lay = f[1], f[2]
        if t == "INSERT":
            x, y = map(float, f[4].split(",")); pm.append(f"<Placemark><name>{f[3]}</name><Point><coordinates>{ll(x,y)}</coordinates></Point></Placemark>")
        elif t == "CIRCLE":
            x, y = map(float, f[3].split(",")); r = float(f[4])
            if r < 2: pm.append(f"<Placemark><name>{lay}</name><Point><coordinates>{ll(x,y)}</coordinates></Point></Placemark>"); continue
            ring = " ".join(ll(x + r*math.cos(a*math.pi/18), y + r*math.sin(a*math.pi/18)) for a in range(37))
            pm.append(f"<Placemark><name>{lay}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>{ring}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>")
        elif t == "ARC":
            x, y = map(float, f[3].split(",")); r, a0, a1 = map(float, f[4:7]); a1 += 2*math.pi if a1 < a0 else 0
            ring = " ".join(ll(x + r*math.cos(a0+(a1-a0)*i/24), y + r*math.sin(a0+(a1-a0)*i/24)) for i in range(25))
            pm.append(f"<Placemark><name>{lay}</name><LineString><coordinates>{ring}</coordinates></LineString></Placemark>")
        else:  # LINE / LWPOLYLINE  (bulges ignored: straight segments)
            pts = [tuple(map(float, c.split(";")[0].split(","))) for c in f[3:] if "," in c]
            closed = t == "LWPOLYLINE" and len(pts) > 2 and pts[0] == pts[-1]
            coords = " ".join(ll(*p) for p in pts)
            if t == "LWPOLYLINE" and len(pts) > 2:
                coords += " " + ll(*pts[0])
                pm.append(f"<Placemark><name>{lay}</name><Polygon><outerBoundaryIs><LinearRing><coordinates>{coords}</coordinates></LinearRing></outerBoundaryIs></Polygon></Placemark>")
            else:
                pm.append(f"<Placemark><name>{lay}</name><LineString><coordinates>{coords}</coordinates></LineString></Placemark>")
    Path(out_path).write_text('<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Document>' + "".join(pm) + "</Document></kml>")
    return f"{len(pm)} placemarks written to {out_path}"


@mcp.tool()
@_serialized
def autocad_kml_import(kml_path: str, layer: str, dx: float = 0, dy: float = 0, epsg: int = 26191) -> str:
    """Draw the polygons, lines and points of a KML/KMZ-extracted KML file into the active
    drawing on `layer`. WGS84 -> `epsg` (default Merchich / Nord Maroc) -> minus (dx, dy)
    to get drawing units. Polygons -> closed polylines, lines -> polylines, points -> circles r=1."""
    import re
    tr = _transformer(epsg, inverse=True)
    txt = Path(kml_path).read_text()
    ents = []
    for m in re.finditer(r"<(Polygon|LineString|Point)>.*?<coordinates>(.*?)</coordinates>.*?</\1>", txt, re.S):
        pts = []
        for tok in m.group(2).split():
            lon, lat = map(float, tok.split(",")[:2]); x, y = tr.transform(lon, lat); pts.append([round(x - dx, 3), round(y - dy, 3)])
        if m.group(1) == "Point": ents.append({"type": "circle", "layer": layer, "points": pts[:1], "radius": 1})
        elif m.group(1) == "Polygon":
            if pts[0] == pts[-1]: pts = pts[:-1]
            ents.append({"type": "polyline", "layer": layer, "points": pts, "closed": True})
        else: ents.append({"type": "polyline", "layer": layer, "points": pts})
    if not ents:
        return "no geometry found in KML"
    return autocad_draw(ents) + f" on layer {layer} from {kml_path}"


def _dialog() -> dict | None:
    """Return {'window':..., 'text':..., 'buttons':[...]} for a real modal alert in AutoCAD, or None.

    Detects BOTH standard AXDialog/AXSystemDialog sheets AND top-level AutoCAD modal alert windows
    (such as '打开 - 外来 DWG 文件' / 'Open - Foreign DWG File', which AutoCAD 2026 presents as an
    AXStandardWindow rather than AXDialog). Ignores macOS 15/26/27 floating screen-sharing indicator
    pills ('WindowSharingSessionButton').
    """
    try:
        r = _osa('tell application "System Events" to tell process "AutoCAD"',
                 'if (count of windows) is 0 then return ""',
                 'repeat with w in windows',
                 '  try',
                 '    set sr to subrole of w',
                 '    set wn to name of w',
                 '    set is_modal to (sr is in {"AXDialog", "AXSystemDialog"})',
                 '    if not is_modal then',
                 '      if (wn contains "外来 DWG") or (wn contains "Foreign DWG") or (wn contains "安全问题") or (wn contains "Security Concern") or (wn contains "代理信息") or (wn contains "Proxy Information") or (wn contains "不支持的对象") or (wn contains "Unsupported Objects") or (wn contains "未找到") or (wn contains "未解析") then set is_modal to true',
                 '    end if',
                 '    if is_modal then',
                 '      set bs to name of every button of w',
                 '      if (count of bs) > 0 then',
                 '        set ts to value of every static text of w',
                 '        set AppleScript\'s text item delimiters to ","',
                 '        set bstr to (bs as text)',
                 '        set tstr to (ts as text)',
                 '        if bstr is not "WindowSharingSessionButton" then return wn & "||" & bstr & "||" & tstr',
                 '      end if',
                 '    end if',
                 '  end try',
                 'end repeat',
                 'return ""', 'end tell', timeout=20)
    except Exception as exc:
        raise RuntimeError("A05: cannot read dialog state") from exc
    if "||" not in r:
        return None
    parts = r.split("||", 2)
    if len(parts) == 3:
        wn, b, t = parts
    else:
        wn, b, t = "", parts[0], parts[1]
    buttons = [x.strip() for x in b.split(",") if x.strip() and x.strip() != "WindowSharingSessionButton"]
    if not buttons:
        return None
    full_text = f"{wn.strip()} {t.strip()}".strip()
    return {"window": wn.strip(), "buttons": buttons, "text": full_text}


@mcp.tool()
@_serialized
def autocad_dialog(press: str = "") -> str:
    """Read the modal dialog AutoCAD is showing (text + buttons). Pass press='No' etc. to click
    a button by its exact name. Use this whenever a tool reports a dialog is blocking."""
    d = _dialog()
    if not d:
        return "no dialog"
    if press:
        if press not in d["buttons"]:
            raise ValueError(f"button {press!r} not in {d['buttons']}")
        wname = (d.get("window") or "").replace("\\", "\\\\").replace('"', '\\"')
        click_line = (
            f'tell application "System Events" to tell process "AutoCAD" to click button {_lsp_str(press)} of (first window whose name is "{wname}")'
            if wname
            else f'tell application "System Events" to tell process "AutoCAD" to click button {_lsp_str(press)} of window 1'
        )
        _osa(
            f'tell application id "{BUNDLE}" to activate',
            "delay 0.25",
            _FRONT_GUARD, click_line, retry=False,
        )
        time.sleep(1)
        return f"pressed {press}; was: {d['text']}"
    return f"buttons {d['buttons']}: {d['text']}"


def verified_save(work_dwg: str | Path, timeout: float = 300) -> dict:
    """A03: Save active work_dwg with in-LISP path guard and verify DBMOD==0, canonical path,
    and readable DWG magic header. Allows equal or smaller saved file size."""
    work_path = Path(work_dwg)
    want_real = _canonical_path(work_path)
    with session_lease("verified_save"):
        res = _run_lisp(
            '(command "_.QSAVE") '
            '(strcat "SAVED|" (itoa (getvar "DBMOD")) "|" (getvar "DWGPREFIX") (getvar "DWGNAME"))',
            timeout,
            expected_path=work_path,
            allow_retry=False,
        )
    text = res.strip().strip('"')
    if text.startswith("ERROR:") or not text.startswith("SAVED|"):
        raise RuntimeError(f"A03: QSAVE failed or returned unexpected receipt: {res!r}")
    parts = text.split("|", 2)
    if len(parts) != 3:
        raise RuntimeError(f"A03: malformed save receipt: {res!r}")
    dbmod = int(parts[1])
    saved_real = _canonical_path(parts[2])
    if saved_real != want_real:
        raise RuntimeError(f"A03: saved path mismatch: expected {want_real!r}, got {saved_real!r}")
    if dbmod != 0:
        raise RuntimeError(f"A03: drawing still modified after QSAVE (DBMOD={dbmod})")
    if not work_path.is_file():
        raise RuntimeError(f"A03: saved work file missing on disk: {work_path}")
    size = work_path.stat().st_size
    if size < 128:
        raise RuntimeError(f"A03: saved work file implausibly small ({size} bytes): {work_path}")
    with work_path.open("rb") as fh:
        magic = fh.read(4)
    if magic != b"AC10":
        raise RuntimeError(f"A03: saved work file lacks valid DWG header (got {magic!r}): {work_path}")
    return {"dbmod": dbmod, "path": saved_real, "size": size}


@mcp.tool()
def autocad_file(action: str, path: str = "") -> str:
    """File operations without dialogs. action: open | save | saveas | close | export_dxf | export_pdf.
    path required for open/saveas/export_*. export_pdf plots the model extents with the
    default PDF plotter. close discards nothing and verifies the close succeeded."""
    a = action.lower()
    with session_lease(f"file:{a}"):
        if a == "open":  # same as autocad_target (LISP _.OPEN is ignored on Mac; Finder route works)
            return _ensure(path)
        if a == "save":
            info = verified_save(_write_target(path))
            return f"saved {info['path']} (DBMOD=0, {info['size']} bytes)"
        if a in {"saveas", "export_dxf", "export_pdf"}:
            original = _write_target()
            dest = Path(path).expanduser()
            if not path or dest.exists() or dest.is_symlink() or not dest.is_absolute():
                raise ValueError("A03: choose a new absolute destination")
            if a == "export_pdf":
                code = (f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)" '
                        f'"_M" "_L" "_N" "_E" "_F" "_C" "_Y" "acad.ctb" "_Y" "_A" {_lsp_str(str(dest))} "_N" "_Y")')
            else:
                fmt = '"DXF" "16"' if a == "export_dxf" else '""'
                code = f'(command "_.SAVEAS" {fmt} {_lsp_str(str(dest))})'
            res = _run_lisp(code + ' "export_ok"', 600, expected_path=original)
            if res.strip('"') != "export_ok" or not dest.is_file() or not dest.stat().st_size:
                raise RuntimeError("A03: unverified export")
            if a == "saveas":
                verified_save(dest)
                TARGET.write_text(str(dest), encoding="utf-8")
            if a == "export_dxf":
                autocad_file("close", str(dest))
                _ensure(original)
            return f"{a} complete"
        if a == "close":
            want_real = _canonical_path(_write_target(path))
            active_real = _active_doc_path()
            if active_real != want_real:
                raise RuntimeError("A05: refusing to close wrong drawing")
            if _run_lisp('(getvar "DBMOD")', 30, expected_path=want_real, allow_retry=True).strip() != "0":
                raise RuntimeError("A05: refusing to close modified drawing (DBMOD), retained for recovery")
            name = Path(active_real).name
            clicked = False
            last_err: Exception | None = None
            for file_menu, close_item in (("File", "Close"), ("文件", "关闭")):
                try:
                    _osa(
                        f'tell application id "{BUNDLE}" to activate',
                        "delay 0.3", _FRONT_GUARD,
                        f'tell application "System Events" to tell process "AutoCAD" to click menu item "{close_item}" of menu "{file_menu}" of menu bar 1',
                        retry=False,
                    )
                    clicked = True
                    break
                except TimeoutError as exc:
                    raise RuntimeError("A05: ambiguous close timeout, inspect the active drawing") from exc
                except Exception as exc:
                    last_err = exc
                    continue
            if not clicked:
                raise RuntimeError(f"A05: failed to click File/Close menu in both English and Chinese ({last_err})")
            time.sleep(2)
            d = _dialog()
            if d:
                raise RuntimeError(
                    f"A05: close of {name} blocked by dialog {d['buttons']}: {d['text']} -> answer with autocad_dialog(press=...)"
                )
            if active_real and any(full == active_real for _, full, _ in _open_docs_full()):
                raise RuntimeError(f"A05: drawing {active_real!r} is still open after Close")
            return f"closed {name}"
        raise ValueError("action must be open|save|saveas|close|export_dxf|export_pdf")


@mcp.tool()
@_serialized
def autocad_modify(handles: list[str], erase: bool = False, move: list[float] | None = None,
                   layer: str = "", color: int = -1) -> str:
    """Bulk-modify entities by handle (from autocad_entities): erase, move by [dx, dy],
    change layer, set color index (1-255, 256=bylayer). Returns count changed."""
    hs = " ".join(_lsp_str(h) for h in handles)
    ops = []
    if erase: ops.append("(entdel _en)")
    else:
        if move: ops.append(f'(command "_.MOVE" _en "" "_non" "0,0" "_non" "{move[0]},{move[1]}")')
        if layer: ops.append(f'(entmod (subst (cons 8 {_lsp_str(layer)}) (assoc 8 (entget _en)) (entget _en)))')
        if color >= 0: ops.append(f'(setq _e (entget _en)) (entmod (if (assoc 62 _e) (subst (cons 62 {color}) (assoc 62 _e) _e) (append _e (list (cons 62 {color})))))')
    return run_lisp(f'(setq _n 0) (foreach _h (list {hs}) (setq _en (handent _h)) (if _en (progn {" ".join(ops)} (setq _n (1+ _n))))) _n', 300, expected_path=_write_target()) + " entities modified"


@mcp.tool()
@_serialized
def autocad_gui(action: str, text: str = "", x: int = 0, y: int = 0) -> Image:
    """Escape hatch for dialogs/UI the command line cannot reach. action: key (text = chord,
    e.g. 'return', 'escape', 'cmd+s'), type (text typed literally), click (x, y in points of
    the primary screen). Returns a screenshot afterwards so you can see the result."""
    _osa(f'tell application id "{BUNDLE}" to activate', "delay 0.3")
    def send(line):
        _osa(_FRONT_GUARD, line, retry=False)

    if action == "key":
        mods = [m for m in text.lower().split("+")[:-1]]; key = text.split("+")[-1]
        codes = {"return": 36, "escape": 53, "tab": 48, "space": 49, "delete": 51, "up": 126, "down": 125, "left": 123, "right": 124}
        allowed = {"cmd": "command", "command": "command", "ctrl": "control", "control": "control",
                   "shift": "shift", "option": "option", "alt": "option"}
        if any(m not in allowed for m in mods):
            raise ValueError("unknown modifier")
        mods = [allowed[m] for m in mods]
        using = (" using {" + ", ".join(f"{m} down" for m in mods) + "}") if mods else ""
        if key.lower() in codes: send(f'tell application "System Events" to key code {codes[key.lower()]}{using}')
        else: send(f'tell application "System Events" to keystroke {_lsp_str(key)}{using}')
    elif action == "type":
        send(f'tell application "System Events" to keystroke {_lsp_str(text)}')
    elif action == "click":
        send(f'tell application "System Events" to click at {{{int(x)}, {int(y)}}}')
    else:
        raise ValueError("action must be key|type|click")
    time.sleep(0.8)
    return autocad_screenshot()


def _onscreen_windows():
    """Read a front-to-back CGWindowList snapshot without a PyObjC dependency."""
    cg = ctypes.CDLL("/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics")
    cf = ctypes.CDLL("/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation")
    ptr, index = ctypes.c_void_p, ctypes.c_long
    cg.CGWindowListCopyWindowInfo.argtypes = (ctypes.c_uint32, ctypes.c_uint32)
    cg.CGWindowListCopyWindowInfo.restype = ptr
    cf.CFPropertyListCreateData.argtypes = (ptr, ptr, index, index, ptr)
    cf.CFPropertyListCreateData.restype = ptr
    cf.CFDataGetBytePtr.argtypes = cf.CFDataGetLength.argtypes = cf.CFRelease.argtypes = (ptr,)
    cf.CFDataGetBytePtr.restype = ptr
    cf.CFDataGetLength.restype = index
    cf.CFRelease.restype = None
    windows = cg.CGWindowListCopyWindowInfo(1 | 16, 0)  # on screen, exclude desktop
    if not windows:
        raise RuntimeError("B07: unavailable window list")
    data = None
    try:
        data = cf.CFPropertyListCreateData(None, windows, 200, 0, None)  # binary plist
        if not data:
            raise RuntimeError("B07: unavailable window attributes")
        return plistlib.loads(ctypes.string_at(cf.CFDataGetBytePtr(data), cf.CFDataGetLength(data)))
    finally:
        if data:
            cf.CFRelease(data)
        cf.CFRelease(windows)


def _capture_window():
    # Limit selection to the verified front process, never title prefixes or screen regions.
    pid = _osa(_FRONT_GUARD, f'tell application "System Events" to get unix id of first process whose bundle identifier is "{BUNDLE}" and frontmost is true')
    if pid.isdecimal() and int(pid) > 0:
        for win in _onscreen_windows():
            bounds = win.get("kCGWindowBounds", {})
            number = win.get("kCGWindowNumber")
            if (win.get("kCGWindowOwnerPID") == int(pid) and win.get("kCGWindowLayer") == 0
                    and win.get("kCGWindowAlpha", 1) > 0 and win.get("kCGWindowIsOnscreen", True)
                    and bounds.get("Width", 0) >= 200 and bounds.get("Height", 0) >= 150
                    and isinstance(number, int) and number > 0):
                return str(number)
    raise RuntimeError("B07: cannot identify an AutoCAD window")


@mcp.tool()
@_serialized
def autocad_screenshot() -> Image:
    """Capture the front AutoCAD window only, scaled to 1920 pixels."""
    _osa(f'tell application id "{BUNDLE}" to activate', "delay 0.5")
    window = _capture_window()
    with tempfile.TemporaryDirectory(dir=DIR) as tmp:
        png = Path(tmp) / "window.png"
        subprocess.run(["screencapture", "-x", "-o", "-l", window, str(png)], check=True, timeout=15)
        if _capture_window() != window:
            raise RuntimeError("B07: window changed while capturing")
        subprocess.run(["sips", "-Z", "1920", str(png)], check=True, capture_output=True, timeout=15)
        return Image(data=png.read_bytes(), format="png")


def _private_setup_dir(*, tighten: bool = False) -> None:
    """Check before locking. Tighten only with a lease and an open drawing."""
    if DIR.is_symlink() or any(c in str(DIR) for c in (';', '\r', '\n', '"')):
        raise ValueError("A08: unsafe ~/.acmcp path")
    fd = os.open(DIR, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        info = os.fstat(fd)
        if info.st_uid != os.getuid() or info.st_mode & 0o022:
            raise PermissionError("A08: inspect ownership and writable permissions of ~/.acmcp before trusting it")
        if tighten and stat.S_IMODE(info.st_mode) != 0o700:
            os.fchmod(fd, 0o700)
    finally:
        os.close(fd)


def _setup_document() -> None:
    hint = "请先在 AutoCAD 中新建或打开一张图纸，不能停在开始页。"
    try:
        opened = _running() and _open_docs()
    except RuntimeError as exc:
        raise RuntimeError(f"A08: {exc} {hint}") from exc
    if not opened:
        raise RuntimeError(f"A08: {hint}")
    if _dialog():
        raise RuntimeError("A08: 请先处理 AutoCAD 当前的对话框。")


def _setup_file(path: Path) -> str:
    # Only a generated ASCII relative name reaches the keyboard, never user data.
    return f'(strcat (getenv "HOME") "/.acmcp/{path.relative_to(DIR).as_posix()}")'


def _read_setup_paths(path: Path) -> tuple[str, str]:
    # The first LOAD would itself require trust. Bootstrap with built-ins only.
    _send_keys(
        '((lambda (f) (write-line (getenv "HOME") f) (write-line (getvar "TRUSTEDPATHS") f) '
        f'(write-line "OK" f) (close f)) (open {_setup_file(path)} "w"))'
    )
    for _ in range(100):
        data = path.read_bytes() if path.exists() else b""
        if data.endswith(b"OK\n") or data.endswith(b"OK\r\n"):
            for encoding in ("utf-8", "gb18030"):
                try:
                    home, paths, done = data.decode(encoding).splitlines()
                except ValueError:
                    continue
                if home == str(DIR.parent) and done == "OK":
                    return paths, encoding
            raise RuntimeError("A08: invalid TRUSTEDPATHS receipt or unexpected AutoCAD HOME")
        time.sleep(0.1)
    raise TimeoutError("A08: no TRUSTEDPATHS receipt. Check the active drawing and keyboard focus.")


def _trusted_path_list(current: str) -> str:
    """Keep unrelated entries in order and trust only the direct script folder."""
    result = []
    seen = set()
    for item in [*current.split(";"), str(DIR)]:
        entry = item.strip()
        key = entry.rstrip("/") or "/"
        if key == "~/.acmcp":
            key = str(DIR)
        if entry and key not in seen:
            seen.add(key)
            result.append(str(DIR) if key == str(DIR) else entry)
    return ";".join(result)


def _setup_trusted_paths() -> None:
    _private_setup_dir()
    with session_lease("setup"), tempfile.TemporaryDirectory(dir=DIR, prefix="tp_") as tmp:
        folder = Path(tmp)
        _setup_document()
        _private_setup_dir(tighten=True)
        current, encoding = _read_setup_paths(folder / "before")
        desired = _trusted_path_list(current)
        if current != desired:
            # Read the pair as data, not Lisp. Do not overwrite a concurrent edit.
            pair = folder / "pair"
            pair.write_bytes(f"{current}\n{desired}\n".encode(encoding))
            _setup_document()
            _send_keys(
                '((lambda (f / a b) (setq a (read-line f) b (read-line f)) (close f) '
                '(if (and b (= a (getvar "TRUSTEDPATHS"))) (setvar "TRUSTEDPATHS" b))) '
                f'(open {_setup_file(pair)} "r"))'
            )
            _setup_document()
            actual, _ = _read_setup_paths(folder / "after")
            if actual != desired:
                raise RuntimeError("A08: TRUSTEDPATHS did not match after setup. Check the preferences manually.")
        # Only now is it safe to try the regular, receipt-checked LOAD channel.
        _setup_document()
        receipt = _run_lisp('(getvar "TRUSTEDPATHS")', 20, allow_retry=True)
        try:
            verified = json.loads(receipt)
        except json.JSONDecodeError as exc:
            raise RuntimeError("A08: invalid TRUSTEDPATHS verification receipt") from exc
        if verified != desired:
            raise RuntimeError("A08: TRUSTEDPATHS verification failed")


if __name__ == "__main__":
    if "--setup" in sys.argv:
        try:
            _setup_trusted_paths()
        except (OSError, RuntimeError, ValueError, subprocess.SubprocessError) as exc:
            sys.exit(f"[FAIL] {exc}\n请在 AutoCAD 的 TRUSTEDPATHS 中核对 ~/.acmcp，保持 SECURELOAD>=1。")
        print("[OK] Verified ~/.acmcp in TRUSTEDPATHS")
    elif "--selftest" in sys.argv:
        t0 = time.time()
        if len(sys.argv) > 2:
            print("target ->", ensure(sys.argv[2]))
        r = run_lisp('(list (getvar "DWGNAME") (+ 1 2))', allow_retry=True)
        assert '"' in r and "3" in r, r
        print(f"selftest OK in {time.time()-t0:.1f}s ->", r)
    else:
        mcp.run()

# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.2,<2", "pyproj>=3.6"]
# ///
"""MCP server for AutoCAD for Mac.

Transport: file IPC. Each tool writes ~/.acmcp/run.lsp, types `(load ...)` into
AutoCAD's command line via System Events, then polls ~/.acmcp/out.txt (+ .done
marker) that the LISP wrapper writes. Pure AutoLISP only - no vla-*/ActiveX on Mac.

Run:   uv run --script server.py            (MCP over stdio)
Setup: uv run --script server.py --setup    (once; trusts ~/.acmcp in AutoCAD)
Test:  uv run --script server.py --selftest (needs AutoCAD open with a drawing)
"""
import ctypes
import os
import subprocess
import sys
import threading
import time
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
DIR.mkdir(exist_ok=True)

mcp = FastMCP("autocad-mac")
_LOCK = threading.Lock()  # keystrokes go to the frontmost app: never two at once
TARGET = DIR / "target"  # last drawing the caller asked for; every call re-checks it
# Dialogs it is always safe to answer without asking (nothing is lost).
SAFE_DIALOGS = {
    "Font Not Found": "Replace",
    "Proxy Information": "OK",
    "未找到字体": "替换",
    "代理信息": "确定",
    "文件加载 - 安全问题": "加载",
    "File Loading - Security Concern": "Load",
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


def _window_menu_items() -> list[str]:
    for menu_name in ("Window", "窗口"):
        try:
            items = _osa(
                f'tell application "System Events" to tell process "AutoCAD" to get name of every menu item of menu "{menu_name}" of menu bar 1',
                timeout=15,
            )
            if items:
                return [n.strip() for n in items.split(",")]
        except Exception:
            continue
    return []


def _open_docs() -> list[str]:
    """Names of open drawings (Window menu). Empty on the Start tab or while loading."""
    return [n.split(" - ")[0] for n in _window_menu_items() if " - /" in n]


def _launch() -> None:
    """Start AutoCAD if needed and wait until its menu bar answers."""
    if not _running():
        subprocess.run(["open", "-b", BUNDLE], check=True, timeout=30)
    for _ in range(60):
        try:
            _osa('tell application "System Events" to tell process "AutoCAD" to get name of menu bar 1', timeout=10)
            return
        except subprocess.CalledProcessError as e:
            err = (e.stderr or "") + (e.stdout or "")
            if "不允许辅助访问" in err or "not allowed assistive access" in err:
                raise PermissionError(
                    "macOS Accessibility denied for osascript (-1719). "
                    "Re-enable Accessibility for Antigravity / terminal in System Settings -> Privacy & Security -> Accessibility. "
                    f"Details: {err.strip()}"
                ) from e
            time.sleep(2)
        except Exception:
            time.sleep(2)
    raise TimeoutError("AutoCAD did not start within 120s")


def _clear_safe_dialogs() -> dict | None:
    """Answer dialogs from SAFE_DIALOGS; return the first one that needs a human, else None."""
    for _ in range(40):  # a drawing can miss a dozen fonts; a click during the sheet animation is ignored
        d = _dialog()
        if not d:
            return None
        hit = next((b for k, b in SAFE_DIALOGS.items() if k in d["text"] and b in d["buttons"]), None)
        if not hit:
            return d
        wname = (d.get("window") or "").replace("\\", "\\\\").replace('"', '\\"')
        if wname:
            _osa(
                f'tell application "System Events" to tell process "AutoCAD" to '
                f'click button "{hit}" of (first window whose name is "{wname}")'
            )
        else:
            _osa(f'tell application "System Events" to tell process "AutoCAD" to click button "{hit}" of window 1')
        time.sleep(1.5)
    return _dialog()


def ensure(path: str = "") -> str:
    """Make `path` (or the remembered target) the active drawing: launch AutoCAD, open the
    file, answer safe dialogs, switch to it. Returns the active drawing name."""
    with _LOCK:
        return _ensure(path)


def _ensure(path: str) -> str:
    if path:
        TARGET.write_text(path)
    else:
        path = TARGET.read_text().strip() if TARGET.exists() else ""
    _launch()
    d = _clear_safe_dialogs()
    if d:
        raise RuntimeError(f"AutoCAD is blocked by a dialog {d['buttons']}: {d['text']} -> autocad_dialog(press=...)")
    docs = _open_docs()
    if not path:
        if not docs:
            raise RuntimeError("no drawing open and no target remembered: call autocad_target(path) first")
        return docs[0]  # ponytail: no target remembered, trust whatever is open
    name = Path(path).name
    if name not in docs:
        if not Path(path).exists():
            raise FileNotFoundError(path)
        subprocess.run(["open", "-b", BUNDLE, path], check=True, timeout=30)
        for _ in range(150):
            time.sleep(2)
            d = _clear_safe_dialogs()
            if d:
                raise RuntimeError(f"open blocked by dialog {d['buttons']}: {d['text']} -> autocad_dialog(press=...)")
            if name in _open_docs():
                time.sleep(2)
                break
        else:
            raise TimeoutError(f"{path} did not open within 300s")
    active = _run_lisp('(getvar "DWGNAME")', 120).strip('"')
    if active != name:
        _switch(name)
        active = _run_lisp('(getvar "DWGNAME")', 120).strip('"')
    return active


def _running() -> bool:
    return subprocess.run(["pgrep", "-f", r"AutoCAD 20[0-9][0-9]\.app/Contents/MacOS/AutoCAD($| )"], capture_output=True).returncode == 0


def _frontmost() -> str:
    return subprocess.run(["osascript", "-e", 'tell application "System Events" to get bundle identifier of first process whose frontmost is true'], capture_output=True, text=True, timeout=10).stdout.strip()


def _switch(name: str) -> None:
    hits = [n for n in _window_menu_items() if " - /" in n and name.lower() in n.split(" - ")[0].lower()]
    if len(hits) != 1:
        raise ValueError(f"{len(hits)} drawings match {name!r}: {hits}")
    for menu_name in ("Window", "窗口"):
        try:
            _osa(f'tell application "System Events" to tell process "AutoCAD" to click menu item "{hits[0]}" of menu "{menu_name}" of menu bar 1')
            time.sleep(2)
            return
        except Exception:
            continue
    raise RuntimeError(f"failed to click Window menu item {hits[0]!r}")


def _osa(*lines: str, timeout: float = 45) -> str:
    """Run AppleScript lines; one retry because AutoCAD ignores Apple events while regenerating."""
    cmd = ["osascript", *sum((["-e", l] for l in lines), [])]
    for attempt in (1, 2):
        try:
            return subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=timeout).stdout.strip()
        except subprocess.TimeoutExpired:
            if attempt == 2:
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
        keep_ascii = os.environ.get("ACMCP_KEEP_FOCUS") == "1"
        if keep_ascii:
            if prev:
                cf.CFRelease(prev)
            return lambda: None
        return lambda: (carbon.TISSelectInputSource(prev), cf.CFRelease(prev)) if prev else None
    except Exception:
        return lambda: None


def _send_keys(text: str) -> None:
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
        _osa(
            'tell application "System Events" to key code 53',  # Esc
            'tell application "System Events" to key code 53',
            "delay 0.2",
            f'tell application "System Events" to keystroke "{text}"',
            "delay 0.25",
            'tell application "System Events" to key code 36',  # Return
        )
        time.sleep(0.3)
    finally:
        restore_ime()
    # Give the user their window back: the keystroke is in, AutoCAD works in the background.
    if prev and prev != BUNDLE and os.environ.get("ACMCP_KEEP_FOCUS") != "1":
        subprocess.run(["osascript", "-e", f'tell application id "{prev}" to activate'], capture_output=True, timeout=10)


def _wrap(code: str) -> str:
    out = str(OUT).replace("\\", "/")
    started = str(STARTED).replace("\\", "/")
    done = str(DONE).replace("\\", "/")
    return f"""(setq _mcp_s (open "{started}" "w")) (if _mcp_s (close _mcp_s))
(defun _mcp_main () {code})
(setq _mcp_r (vl-catch-all-apply '_mcp_main nil))
(setq _mcp_f (open "{out}" "w"))
(if (vl-catch-all-error-p _mcp_r)
  (princ (strcat "ERROR: " (vl-catch-all-error-message _mcp_r)) _mcp_f)
  (princ (vl-prin1-to-string _mcp_r) _mcp_f))
(close _mcp_f)
(setq _mcp_f (open "{done}" "w")) (close _mcp_f)
(princ)
"""


def run_lisp(code: str, timeout: float = 30) -> str:
    with _LOCK:
        return _run_lisp(code, timeout)


def _read_text_auto(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8", "gb18030"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _run_lisp(code: str, timeout: float) -> str:
    if not _running():
        raise RuntimeError("AutoCAD is not running: call autocad_target(path) to launch it and open the drawing")
    if not _open_docs():
        raise RuntimeError("no drawing is open (Start tab): call autocad_target(path)")
    for p in (OUT, STARTED, DONE):
        p.unlink(missing_ok=True)
    lsp_src = _wrap(code)
    try:
        LSP.write_bytes(lsp_src.encode("gb18030"))
    except UnicodeEncodeError:
        LSP.write_text(lsp_src, encoding="utf-8")
    # Pure ASCII trigger works even on Macs with Chinese usernames or spaces in $HOME!
    load_cmd = '(load (strcat (getenv "HOME") "/.acmcp/run.lsp"))'
    _send_keys(load_cmd)
    t0 = time.time()
    last_dlg_chk = t0
    retried = False
    while time.time() - t0 < timeout:
        if DONE.exists():
            return _read_text_auto(OUT)
        # Self-heal once if keystroke was swallowed by a third-party IME (Doubao/Sogou) or transient focus lag
        if not retried and not STARTED.exists() and (time.time() - t0) > 2.8:
            d = _clear_safe_dialogs()
            if d:
                raise TimeoutError(f"AutoCAD is blocked by a dialog {d['buttons']}: {d['text']} -> autocad_dialog(press=...)")
            if not STARTED.exists() and not DONE.exists():
                retried = True
                _send_keys(load_cmd)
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
        f"AutoCAD did not respond in {timeout}s. Is the command line free? "
        "Does the terminal have Accessibility permission?")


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
    ensure(drawing)
    return run_lisp(code, timeout)


@mcp.tool()
def autocad_command(command: str, timeout: float = 30, drawing: str = "") -> str:
    """Run a native AutoCAD command sequence, e.g. 'ZOOM E' or
    'CIRCLE 0,0 10' or '_.LAYER _M IRRIGATION'. Tokens are split on spaces and
    passed to (command ...). Returns 'OK' or an error.
    drawing = .dwg path to open/switch to first (else the remembered target is checked)."""
    ensure(drawing)
    args = " ".join(f'"{t}"' for t in command.split())
    return run_lisp(f'(command {args}) "OK"', timeout)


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
            (cons "entities" _n) (cons "layers" (reverse _lay)))""", 60)


@mcp.tool()
def autocad_entities(layer: str = "*", types: str = "*", limit: int = 200, to_file: str = "") -> str:
    """List model-space entities, one per line, tab-separated:
    handle  type  layer  [block name]  x,y[;bulge] ...  (3-decimal precision; LWPOLYLINE gives all
    vertices with bulge, CIRCLE/ARC give centre then radius[,start,end] in the last columns).
    layer/types accept AutoCAD wildcards, e.g. layer='IRRIG*', types='LWPOLYLINE,LINE'.
    Set to_file='/path.tsv' to write everything there (no limit) and get back only the count."""
    path = to_file or str(DIR / "entities.tsv")
    r = run_lisp(f"""
      (defun _s (_x) (rtos _x 2 3))
      (setq _ss (ssget "_X" '((0 . "{types}") (8 . "{layer}") (410 . "Model"))) _i 0 _n 0
            _f (open "{path}" "w") _max {0 if to_file else int(limit)})
      (if _ss (while (and (< _i (sslength _ss)) (or (= _max 0) (< _i _max)))
        (setq _e (entget (ssname _ss _i)) _t (cdr (assoc 0 _e)))
        (princ (strcat (cdr (assoc 5 _e)) "\t" _t "\t" (cdr (assoc 8 _e)) (if (assoc 2 _e) (strcat "\t" (cdr (assoc 2 _e))) "")) _f)
        (foreach _g _e (cond ((or (= (car _g) 10) (= (car _g) 11)) (princ (strcat "\t" (_s (cadr _g)) "," (_s (caddr _g))) _f))
                             ((= (car _g) 42) (if (/= 0.0 (cdr _g)) (princ (strcat ";" (_s (cdr _g))) _f)))))
        (if (member _t '("CIRCLE" "ARC")) (princ (strcat "\t" (_s (cdr (assoc 40 _e)))) _f))
        (if (= _t "ARC") (princ (strcat "\t" (_s (cdr (assoc 50 _e))) "\t" (_s (cdr (assoc 51 _e)))) _f))
        (princ "\n" _f) (setq _i (1+ _i) _n (1+ _n))))
      (close _f) (list (if _ss (sslength _ss) 0) _n)""", 300)
    total, written = r.strip("() ").split()
    if to_file:
        return f"{written} of {total} matching entities written to {path}"
    return f"# {written} of {total} matching entities (limit={limit}; use to_file for all)\n" + _read_text_auto(Path(path))


@mcp.tool()
def autocad_drawings() -> str:
    """List open drawings (from AutoCAD's Window menu); the active one is marked with *."""
    _launch()
    names = _open_docs()
    if not names:
        return "(no drawing open — Start tab)"
    active = run_lisp('(getvar "DWGNAME")').strip('"')
    return "\n".join(("* " if n == active else "  ") + n for n in names)


@mcp.tool()
def autocad_switch_drawing(name: str) -> str:
    """Make another open drawing active. name = file name as shown in autocad_drawings
    (a unique substring is enough). Returns the new active drawing name."""
    _switch(name)
    return run_lisp('(getvar "DWGNAME")', timeout=120).strip('"')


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
def autocad_draw(entities: list[dict]) -> str:
    """Draw entities in the active drawing (one undo step per call: autocad_command('U')).
    Each dict: {"type": "polyline"|"line"|"circle"|"text"|"insert", "layer": "...",
    "points": [[x,y],...], plus "closed": true (polyline), "radius" (circle),
    "text"/"height" (text), "block"/"rotation"/"scale" (insert)}. Coordinates in
    drawing units. Missing layers are created. Returns the number of entities made."""
    n = run_lisp(_draw_lisp(entities), 300)
    return f"{n} entities drawn"


def _transformer(epsg: int, inverse: bool = False):
    from pyproj import Transformer
    a, b = f"EPSG:{epsg}", "EPSG:4326"
    return Transformer.from_crs(*((b, a) if inverse else (a, b)), always_xy=True)


@mcp.tool()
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
    except Exception:
        return None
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
            f'tell application "System Events" to tell process "AutoCAD" to click button "{press}" of (first window whose name is "{wname}")'
            if wname
            else f'tell application "System Events" to tell process "AutoCAD" to click button "{press}" of window 1'
        )
        _osa(
            f'tell application id "{BUNDLE}" to activate',
            "delay 0.25",
            click_line,
        )
        time.sleep(1)
        return f"pressed {press}; was: {d['text']}"
    return f"buttons {d['buttons']}: {d['text']}"


@mcp.tool()
def autocad_file(action: str, path: str = "") -> str:
    """File operations without dialogs. action: open | save | saveas | close | export_dxf | export_pdf.
    path required for open/saveas/export_*. export_pdf plots the model extents with the
    default PDF plotter. close discards nothing: it saves first if the drawing has a name."""
    a = action.lower()
    if a == "open":  # same as autocad_target (LISP _.OPEN is ignored on Mac; Finder route works)
        return ensure(path)
    if a == "save":
        return run_lisp('(command "_.QSAVE") (strcat "saved " (getvar "DWGPREFIX") (getvar "DWGNAME"))', 300)
    if a == "saveas":
        res = run_lisp(f'(command "_.SAVEAS" "" {_lsp_str(path)}) (strcat "saved as " (getvar "DWGPREFIX") (getvar "DWGNAME"))', 300)
        TARGET.write_text(path)
        return res
    if a == "export_dxf":
        orig = run_lisp('(strcat (getvar "DWGPREFIX") (getvar "DWGNAME"))').strip('"')
        run_lisp(f'(command "_.SAVEAS" "DXF" "16" {_lsp_str(path)}) "ok"', 600)
        # SAVEAS renames the active doc to the .dxf: close it (just saved, no prompt) and reopen the original
        autocad_file("close")
        autocad_file("open", orig)
        return f"dxf written to {path}; reopened {Path(orig).name}"
    if a == "export_pdf":
        return run_lisp(f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)" "_M" "_L" "_N" "_E" "_F" "_C" "_Y" "acad.ctb" "_Y" "_A" {_lsp_str(path)} "_N" "_Y") "pdf written"', 600)
    if a == "close":  # typed CLOSE is ignored on Mac; use the File menu. Unsaved changes -> dialog (see autocad_gui)
        name = run_lisp('(getvar "DWGNAME")').strip('"')
        for file_menu, close_item in (("File", "Close"), ("文件", "关闭")):
            try:
                _osa(f'tell application id "{BUNDLE}" to activate', "delay 0.3",
                     f'tell application "System Events" to tell process "AutoCAD" to click menu item "{close_item}" of menu "{file_menu}" of menu bar 1')
                break
            except Exception:
                continue
        time.sleep(2)
        d = _dialog()
        if d and "DXF format" in d["text"]:  # "save as DWG?" after a DXF export: harmless, decline
            autocad_dialog(press="No")
            return f"closed {name}"
        if d:
            return f"close of {name} blocked by dialog {d['buttons']}: {d['text']} -> answer with autocad_dialog(press=...)"
        return f"closed {name}"
    raise ValueError("action must be open|save|saveas|close|export_dxf|export_pdf")


@mcp.tool()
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
    return run_lisp(f'(setq _n 0) (foreach _h (list {hs}) (setq _en (handent _h)) (if _en (progn {" ".join(ops)} (setq _n (1+ _n))))) _n', 300) + " entities modified"


@mcp.tool()
def autocad_gui(action: str, text: str = "", x: int = 0, y: int = 0) -> Image:
    """Escape hatch for dialogs/UI the command line cannot reach. action: key (text = chord,
    e.g. 'return', 'escape', 'cmd+s'), type (text typed literally), click (x, y in points of
    the primary screen). Returns a screenshot afterwards so you can see the result."""
    _osa(f'tell application id "{BUNDLE}" to activate', "delay 0.3")
    if action == "key":
        mods = [m for m in text.lower().split("+")[:-1]]; key = text.split("+")[-1]
        codes = {"return": 36, "escape": 53, "tab": 48, "space": 49, "delete": 51, "up": 126, "down": 125, "left": 123, "right": 124}
        using = (" using {" + ", ".join(f"{m} down" for m in mods) + "}") if mods else ""
        if key.lower() in codes: _osa(f'tell application "System Events" to key code {codes[key.lower()]}{using}')
        else: _osa(f'tell application "System Events" to keystroke "{key}"{using}')
    elif action == "type":
        _osa(f'tell application "System Events" to keystroke {_lsp_str(text)}')
    elif action == "click":
        _osa(f'tell application "System Events" to click at {{{x}, {y}}}')
    else:
        raise ValueError("action must be key|type|click")
    time.sleep(0.8)
    return autocad_screenshot()


@mcp.tool()
def autocad_screenshot() -> Image:
    """Screenshot of the AutoCAD window (brings it to front, downscaled to <=1920px for MCP stability on 5K/6K Macs)."""
    _osa(f'tell application id "{BUNDLE}" to activate', "delay 0.5")
    png = DIR / "shot.png"
    subprocess.run(["screencapture", "-x", str(png)], check=True, timeout=15)
    subprocess.run(["sips", "-Z", "1920", str(png)], capture_output=True, timeout=15)
    return Image(path=str(png))


if __name__ == "__main__":
    if "--setup" in sys.argv:  # trust ~/.acmcp so SECURELOAD never prompts (works even for Chinese $HOME!)
        _send_keys('(setvar "TRUSTEDPATHS" (strcat (getvar "TRUSTEDPATHS") ";" (getenv "HOME") "/.acmcp"))')
        print("added ~/.acmcp to TRUSTEDPATHS")
    elif "--selftest" in sys.argv:
        t0 = time.time()
        if len(sys.argv) > 2:
            print("target ->", ensure(sys.argv[2]))
        r = run_lisp('(list (getvar "DWGNAME") (+ 1 2))')
        assert '"' in r and "3" in r, r
        print(f"selftest OK in {time.time()-t0:.1f}s ->", r)
    else:
        mcp.run()

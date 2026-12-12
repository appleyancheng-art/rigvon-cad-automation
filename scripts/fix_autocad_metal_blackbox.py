# /// script
# requires-python = ">=3.11"
# dependencies = ["mcp>=1.2,<2", "pyproj>=3.6"]
# ///
"""Optional OpenGL fallback helper for AutoCAD 2026 for Mac (METALMODE = 0).

Note: For the macOS 26/27 (Tahoe+) right-side grey/blank viewport gap on window
resize or fullscreen, use `python3 scripts/fix_autocad_viewport.py` (primary fix,
snaps the frozen AXSplitter divider to the real window width).

Use this script only if you specifically want to switch AutoCAD 2026 from Metal
(`METALMODE = 1`) to OpenGL compatibility mode (`METALMODE = 0`) and restart it.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

BUNDLE = "com.autodesk.AutoCAD2026"
PROC = f'(first process whose bundle identifier is "{BUNDLE}")'
TARGET_DWG = ROOT / "outputs" / "珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版.dwg"
SHOT = ROOT / "workspace_data" / "autocad_metal0_verified.png"


def osa(*lines: str, timeout: float = 20) -> str:
    cmd = ["osascript", *sum((["-e", l] for l in lines), [])]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    return res.stdout.strip()


def main() -> None:
    dwg = str(TARGET_DWG) if TARGET_DWG.exists() else ""
    if dwg:
        print("0. Opening drawing:", server.autocad_target(dwg))

    cur = server.run_lisp('(getvar "METALMODE")', timeout=30).strip()
    print("1. Current METALMODE:", cur)
    if cur != "0":
        res = server.run_lisp('(setvar "METALMODE" 0) (list (cons "METALMODE" (getvar "METALMODE")) (cons "DBMOD" (getvar "DBMOD")))', timeout=30)
        print("   Set result:", res)
        print("2. Cleanly quitting AutoCAD 2026 so METALMODE=0 takes effect...")
        osa(f'tell application id "{BUNDLE}" to quit')
        for _ in range(25):
            time.sleep(0.8)
            dlg = server.autocad_dialog()
            if dlg and "不保存" in dlg:
                server.autocad_dialog("不保存")
                time.sleep(0.8)
            if not server._running():
                break
        print("   AutoCAD exited cleanly:", not server._running())
        time.sleep(1.5)
        print("3. Relaunching AutoCAD 2026 with drawing...")
        if dwg:
            print("   Target:", server.autocad_target(dwg))
    else:
        print("   METALMODE is already 0 — confirmed active!")

    verify = server.run_lisp('(list (cons "METALMODE" (getvar "METALMODE")) (cons "DWGNAME" (getvar "DWGNAME")))', timeout=60)
    print("4. Post-restart verification:", verify)

    # Stretch AutoCAD window to nearly full desktop width & capture verification screenshot!
    osa(
        f'tell application id "{BUNDLE}" to activate',
        f'tell application "System Events" to tell {PROC} to set frontmost to true',
        "delay 0.6",
        f'tell application "System Events" to tell {PROC} to set position of window 1 to {{20, 40}}',
        f'tell application "System Events" to tell {PROC} to set size of window 1 to {{1680, 1000}}',
        "delay 1.2",
    )
    server.run_lisp('(command "_.ZOOM" "_E") (command "_.REGEN") "zoom_ok"', timeout=30)
    time.sleep(0.8)
    osa(
        f'tell application id "{BUNDLE}" to activate',
        f'tell application "System Events" to tell {PROC} to set frontmost to true',
        "delay 0.5",
    )
    SHOT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["screencapture", "-x", str(SHOT)], check=True, timeout=15)
    print("5. Saved wide-window verification screenshot:", SHOT)


if __name__ == "__main__":
    main()

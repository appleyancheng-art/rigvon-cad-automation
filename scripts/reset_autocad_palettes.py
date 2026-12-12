"""Capture AutoCAD 2026's main window directly by CGWindowID (works across Spaces!),
and if --reset is passed, click 窗口 -> 重置选项板 -> 重置选项板 first!
"""
from __future__ import annotations

import argparse
import subprocess
import time
from pathlib import Path

BUNDLE = "com.autodesk.AutoCAD2026"
SHOT = Path(__file__).resolve().parent.parent / "workspace_data" / "autocad_palette_fixed.png"
PROC = f'(first process whose bundle identifier is "{BUNDLE}")'


def _osa(*lines: str, timeout: float = 20) -> str:
    cmd = ["osascript", *sum((["-e", l] for l in lines), [])]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if res.returncode != 0:
        raise RuntimeError(f"osascript rc={res.returncode}: {res.stderr.strip() or res.stdout.strip()}")
    return res.stdout.strip()


def _bring_front() -> None:
    subprocess.run(["open", "-b", BUNDLE], capture_output=True, timeout=10)
    _osa(
        f'tell application id "{BUNDLE}" to activate',
        f'tell application "System Events" to tell {PROC} to set frontmost to true',
        "delay 0.5",
    )


def _confirm_reset_dialog() -> bool:
    confirmed = False
    for _ in range(4):
        info = _osa(
            f'tell application "System Events" to tell {PROC}',
            'if (count of windows) is 0 then return ""',
            'set w to window 1',
            'set sr to subrole of w',
            'if sr is in {"AXDialog", "AXSystemDialog"} then',
            '  set AppleScript\'s text item delimiters to ","',
            '  return "WIN||" & ((name of every button of w) as text)',
            'end if',
            'if (count of sheets of w) > 0 then',
            '  set AppleScript\'s text item delimiters to ","',
            '  return "SHEET||" & ((name of every button of sheet 1 of w) as text)',
            'end if',
            'return ""',
            'end tell',
        )
        if "||" not in info:
            break
        kind, btns_raw = info.split("||", 1)
        btns = [b.strip() for b in btns_raw.split(",") if b.strip()]
        print(f"Found {kind} dialog buttons: {btns}")
        hit = next((b for b in ("重置选项板", "重置", "确定", "是", "Reset Palettes", "Reset", "OK", "Yes") if b in btns), None)
        if not hit:
            break
        target_expr = "window 1" if kind == "WIN" else "sheet 1 of window 1"
        _osa(f'tell application "System Events" to tell {PROC} to click button "{hit}" of {target_expr}')
        print(f"Confirmed {kind} dialog with button: {hit}")
        confirmed = True
        time.sleep(1.5)
    return confirmed


def _capture_autocad_window() -> None:
    _bring_front()
    time.sleep(0.8)
    SHOT.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["screencapture", "-x", str(SHOT)], check=True, timeout=15)
    print(f"Captured screen -> {SHOT}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture-only", action="store_true")
    args = ap.parse_args()

    if not args.capture_only:
        _bring_front()
        time.sleep(1.0)
        if not _confirm_reset_dialog():
            clicked = False
            for menu_name, targets in (
                ("窗口", ("重置选项板", "重置选项板...", "重置选项板…")),
                ("Window", ("Reset Palettes", "Reset Palettes...", "Reset Palettes…")),
            ):
                try:
                    items_raw = _osa(
                        f'tell application "System Events" to tell {PROC} to get name of every menu item of menu "{menu_name}" of menu bar 1'
                    )
                    items = [x.strip() for x in items_raw.split(",") if x.strip()]
                    hit = next((it for it in items if any(t in it for t in targets)), None)
                    if hit:
                        print(f"Clicking menu: {menu_name} -> {hit}")
                        _osa(
                            f'tell application "System Events" to tell {PROC} to click menu item "{hit}" of menu "{menu_name}" of menu bar 1'
                        )
                        clicked = True
                        break
                except Exception as e:
                    print(f"Menu probe {menu_name} skipped:", e)
            if not clicked:
                raise RuntimeError("Could not find '重置选项板' / 'Reset Palettes' (ensure a DWG is open)")
            time.sleep(1.2)
            _confirm_reset_dialog()
        time.sleep(1.5)

    _capture_autocad_window()


if __name__ == "__main__":
    main()

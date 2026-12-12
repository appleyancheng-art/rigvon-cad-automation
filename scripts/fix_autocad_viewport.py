"""Fix AutoCAD 2026 for Mac right-side grey/black viewport gap on macOS Tahoe / 27+.

Root cause (verified via macOS Accessibility tree):
On macOS 26/27 (Tahoe+), AutoCAD 2026 (25.1.60.211) fails to update the inner
horizontal AXSplitter divider position inside the main document window whenever
the window launches, is dragged wider, or enters/exits Native Fullscreen.
The drawing viewport stays stuck at its previous width (e.g. 540px or 1167px),
leaving a large empty slate-grey (#3a4453) dead zone on the right side.

This tool calculates the exact available canvas width between the left edge of
the inner AXSplitGroup and the right inspector pane (whether expanded at ~236px
or collapsed at ~24px) and snaps AXSplitter.value to match, restoring 100%
Retina viewport width with zero ViewCube clipping and without stealing focus.

Usage:
  python3 scripts/fix_autocad_viewport.py                  # Fix once right now
  python3 scripts/fix_autocad_viewport.py --watch          # Auto-fix live on resize/fullscreen
  python3 scripts/fix_autocad_viewport.py --install-agent  # Install & start macOS LaunchAgent
  python3 scripts/fix_autocad_viewport.py --status         # Check LaunchAgent status & recent log
  python3 scripts/fix_autocad_viewport.py --uninstall-agent
"""
from __future__ import annotations

import argparse
import json
import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path

BUNDLE = "com.autodesk.AutoCAD2026"
AGENT_LABEL = "com.rigvon.autocad-viewport-guard"
AGENT_PLIST = Path.home() / "Library" / "LaunchAgents" / f"{AGENT_LABEL}.plist"
AGENT_LOG = Path.home() / "Library" / "Logs" / "rigvon-autocad-viewport-guard.log"
AGENT_SCRIPT = Path.home() / "Library" / "Application Support" / "Rigvon" / "autocad_viewport_guard.py"

JXA_FIX = r"""
(() => {
  const se = Application("System Events");
  const procs = se.processes.whose({ bundleIdentifier: "com.autodesk.AutoCAD2026" });
  if (procs.length === 0) return JSON.stringify({ status: "not_running" });
  const p = procs[0];
  const wins = p.windows();
  if (wins.length === 0) return JSON.stringify({ status: "no_window" });

  const results = [];
  for (let wi = 0; wi < wins.length; wi++) {
    const w = wins[wi];
    try {
      const sg0 = w.splitterGroups[0];
      const sg1 = sg0.splitterGroups[0];
      const sg2 = sg1.splitterGroups[0];
      const splitters = sg2.splitters();
      if (splitters.length === 0) continue;

      const sp = splitters[0];
      const sgPos = sg2.position();
      const sgSize = sg2.size();
      const kids = sg2.uiElements();
      // Last child of inner AXSplitGroup is the right inspector pane (expanded ~236px or collapsed ~24px)
      const rightPane = kids[kids.length - 1];
      let target = sgSize[0];
      if (rightPane && rightPane.role() === "AXView") {
        const rpPos = rightPane.position();
        const rpSize = rightPane.size();
        // Only subtract if rightPane is anchored on the right edge of sg2
        if (rpPos[0] > sgPos[0] + 200 && rpSize[0] > 0 && rpSize[0] < sgSize[0] / 2) {
          target = Math.round(rpPos[0] - sgPos[0]);
        }
      }
      const cur = Number(sp.value());
      const diff = Math.abs(cur - target);
      let changed = false;
      if (diff > 2 && target > 200) {
        sp.value = target;
        changed = true;
      }
      results.push({
        window: w.name(),
        win_size: w.size(),
        sg_width: sgSize[0],
        before: cur,
        target: target,
        after: Number(sp.value()),
        changed: changed,
      });
    } catch (e) {
      // Skip auxiliary/dialog windows that don't have the 3-level document AXSplitGroup
    }
  }
  return JSON.stringify({ status: "ok", windows: results });
})();
"""


def fix_once(timeout: float = 10.0) -> dict:
    try:
        res = subprocess.run(
            ["osascript", "-l", "JavaScript", "-e", JXA_FIX],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": f"osascript timed out after {timeout}s"}
    out = res.stdout.strip()
    if res.returncode != 0:
        err = res.stderr.strip()
        return {"status": "error", "error": err or out}
    try:
        return json.loads(out)
    except json.JSONDecodeError:
        return {"status": "raw", "output": out, "stderr": res.stderr.strip()}


def is_autocad_running() -> bool:
    res = subprocess.run(["pgrep", "-x", "AutoCAD"], capture_output=True)
    return res.returncode == 0


def is_autocad_frontmost() -> bool:
    try:
        front = subprocess.check_output(["lsappinfo", "front"], text=True, timeout=2).strip()
        if not front:
            return False
        info = subprocess.check_output(
            ["lsappinfo", "info", "-only", "bundleid", front], text=True, timeout=2
        )
        return BUNDLE in info
    except Exception:
        return True


def install_agent(interval: float) -> int:
    AGENT_PLIST.parent.mkdir(parents=True, exist_ok=True)
    AGENT_LOG.parent.mkdir(parents=True, exist_ok=True)
    AGENT_SCRIPT.parent.mkdir(parents=True, exist_ok=True)
    # Copy script out of ~/Desktop (which macOS TCC blocks for launchd agents)
    AGENT_SCRIPT.write_text(Path(__file__).resolve().read_text(encoding="utf-8"), encoding="utf-8")
    # Clear stale log so status reflects fresh run
    AGENT_LOG.write_text("", encoding="utf-8")
    python_bin = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
    plist_data = {
        "Label": AGENT_LABEL,
        "ProgramArguments": [python_bin, str(AGENT_SCRIPT), "--watch", "--interval", str(interval)],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ProcessType": "Background",
        "StandardOutPath": str(AGENT_LOG),
        "StandardErrorPath": str(AGENT_LOG),
    }
    with AGENT_PLIST.open("wb") as f:
        plistlib.dump(plist_data, f)

    uid = str(os.getuid())
    domain = f"gui/{uid}"
    subprocess.run(["launchctl", "bootout", f"{domain}/{AGENT_LABEL}"], capture_output=True)
    res = subprocess.run(["launchctl", "bootstrap", domain, str(AGENT_PLIST)], capture_output=True, text=True)
    if res.returncode != 0:
        print(f"Failed to bootstrap LaunchAgent: {res.stderr.strip() or res.stdout.strip()}", file=sys.stderr)
        return 1
    subprocess.run(["launchctl", "kickstart", "-k", f"{domain}/{AGENT_LABEL}"], capture_output=True)
    print(f"Installed & started LaunchAgent: {AGENT_PLIST}")
    print(f"Installed script copy: {AGENT_SCRIPT}")
    print(f"Log file: {AGENT_LOG}")
    return 0


def uninstall_agent() -> int:
    uid = str(os.getuid())
    subprocess.run(["launchctl", "bootout", f"gui/{uid}/{AGENT_LABEL}"], capture_output=True)
    if AGENT_PLIST.exists():
        AGENT_PLIST.unlink()
        print(f"Removed LaunchAgent: {AGENT_PLIST}")
    else:
        print("LaunchAgent was not installed.")
    if AGENT_SCRIPT.exists():
        AGENT_SCRIPT.unlink()
    return 0


def agent_status() -> int:
    uid = str(os.getuid())
    res = subprocess.run(["launchctl", "print", f"gui/{uid}/{AGENT_LABEL}"], capture_output=True, text=True)
    print(f"Plist exists: {AGENT_PLIST.exists()} ({AGENT_PLIST})")
    if res.returncode == 0:
        for line in res.stdout.splitlines():
            if any(k in line for k in ("state =", "pid =", "last exit code", "runs =")):
                print(" ", line.strip())
    else:
        print("LaunchAgent not loaded.")
    if AGENT_LOG.exists():
        lines = AGENT_LOG.read_text(errors="replace").splitlines()[-12:]
        print("--- Recent log ---")
        print("\n".join(lines))
    return 0


def watch_loop(interval: float) -> int:
    print(
        f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] AutoCAD viewport guard started "
        f"(active={interval:.2f}s, bg=3.0s, idle=4.0s)",
        flush=True,
    )
    last_err = ""
    was_running = False
    try:
        while True:
            running = is_autocad_running()
            if not running:
                was_running = False
                time.sleep(4.0)
                continue

            front = is_autocad_frontmost()
            r = fix_once()
            status = r.get("status")
            if status == "ok":
                last_err = ""
                if not was_running:
                    print(f"[{time.strftime('%H:%M:%S')}] Attached to AutoCAD 2026 ({len(r.get('windows', []))} doc window(s))", flush=True)
                    was_running = True
                for w in r.get("windows", []):
                    if w.get("changed"):
                        print(
                            f"[{time.strftime('%H:%M:%S')}] Fixed {w['window']} "
                            f"(win={w['win_size'][0]}x{w['win_size'][1]}): "
                            f"splitter {w['before']} -> {w['after']}",
                            flush=True,
                        )
            elif status == "error":
                err = str(r.get("error", ""))
                if err != last_err:
                    print(f"[{time.strftime('%H:%M:%S')}] Error: {err}", file=sys.stderr, flush=True)
                    last_err = err
                time.sleep(5.0)
                continue

            time.sleep(interval if front else 3.0)
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
        return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Fix AutoCAD 2026 Mac right-side grey viewport gap.")
    ap.add_argument("--watch", action="store_true", help="Continuously watch and auto-fix on resize/fullscreen")
    ap.add_argument("--interval", type=float, default=0.7, help="Active poll interval in seconds (default 0.7)")
    ap.add_argument("--install-agent", action="store_true", help="Install & start macOS user LaunchAgent")
    ap.add_argument("--uninstall-agent", action="store_true", help="Stop & remove macOS user LaunchAgent")
    ap.add_argument("--status", action="store_true", help="Show LaunchAgent status & recent log")
    args = ap.parse_args()

    if args.install_agent:
        return install_agent(args.interval)
    if args.uninstall_agent:
        return uninstall_agent()
    if args.status:
        return agent_status()
    if args.watch:
        return watch_loop(args.interval)

    r = fix_once()
    print(json.dumps(r, ensure_ascii=False, indent=2))
    return 0 if r.get("status") in ("ok", "not_running", "no_window") else 1


if __name__ == "__main__":
    raise SystemExit(main())

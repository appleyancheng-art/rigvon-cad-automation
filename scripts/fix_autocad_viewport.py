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
Retina viewport width with zero ViewCube clipping.

Usage:
  python3 scripts/fix_autocad_viewport.py          # Fix once right now
  python3 scripts/fix_autocad_viewport.py --watch  # Keep auto-fixing on resize/fullscreen
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

BUNDLE = "com.autodesk.AutoCAD2026"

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
    res = subprocess.run(
        ["osascript", "-l", "JavaScript", "-e", JXA_FIX],
        capture_output=True,
        text=True,
        timeout=timeout,
    )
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


def main() -> int:
    ap = argparse.ArgumentParser(description="Fix AutoCAD 2026 Mac right-side grey viewport gap.")
    ap.add_argument("--watch", action="store_true", help="Continuously watch and auto-fix on resize/fullscreen")
    ap.add_argument("--interval", type=float, default=0.6, help="Poll interval in seconds for --watch (default 0.6)")
    args = ap.parse_args()

    if not args.watch:
        r = fix_once()
        print(json.dumps(r, ensure_ascii=False, indent=2))
        return 0 if r.get("status") in ("ok", "not_running", "no_window") else 1

    print(f"Watching AutoCAD 2026 viewport splitter every {args.interval:.2f}s (Ctrl+C to stop)...", flush=True)
    try:
        while True:
            if is_autocad_running():
                r = fix_once()
                if r.get("status") == "ok":
                    for w in r.get("windows", []):
                        if w.get("changed"):
                            print(
                                f"[{time.strftime('%H:%M:%S')}] Fixed {w['window']} "
                                f"(win={w['win_size'][0]}x{w['win_size'][1]}): "
                                f"splitter {w['before']} -> {w['after']}",
                                flush=True,
                            )
                elif r.get("status") == "error":
                    print(f"[{time.strftime('%H:%M:%S')}] Error: {r.get('error')}", file=sys.stderr, flush=True)
                    time.sleep(2.0)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nStopped.", flush=True)
        return 0


if __name__ == "__main__":
    raise SystemExit(main())

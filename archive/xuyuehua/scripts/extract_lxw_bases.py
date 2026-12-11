"""Extract clean greyscale plan & ceiling base blocks from longxiwan_orig.dwg via WBLOCK."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

ORIG_DWG = ROOT / "samples" / "longxiwan_orig.dwg"
PLAN_BLK = ROOT / "analysis" / "lxw_plan_base.dwg"
CEIL_BLK = ROOT / "analysis" / "lxw_ceiling_base.dwg"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main() -> None:
    PLAN_BLK.unlink(missing_ok=True)
    CEIL_BLK.unlink(missing_ok=True)

    print("1. Ensuring longxiwan_orig.dwg is active...")
    server.autocad_target(str(ORIG_DWG))

    # Helper to select window, dim entities to color 250, and WBLOCK with center basepoint
    lisp = f"""
    (setvar "SECURELOAD" 0)
    (defun _make_grey_wblock (_x1 _y1 _x2 _y2 _bx _by _lay _out / _ss _i _en _ed)
      (command "_.ZOOM" "_W" (list (- _x1 500.0) (- _y1 500.0)) (list (+ _x2 500.0) (+ _y2 500.0)))
      (if (not (tblsearch "LAYER" _lay))
        (entmake (list (cons 0 "LAYER") (cons 100 "AcDbSymbolTableRecord") (cons 100 "AcDbLayerTableRecord")
                       (cons 2 _lay) (cons 70 0) (cons 62 250))))
      (setq _ss (ssget "_W" (list _x1 _y1) (list _x2 _y2)))
      (setq _i 0)
      (if _ss (while (< _i (sslength _ss))
        (setq _en (ssname _ss _i) _ed (entget _en))
        (setq _ed (subst (cons 8 _lay) (assoc 8 _ed) _ed))
        (if (assoc 62 _ed)
          (setq _ed (subst (cons 62 250) (assoc 62 _ed) _ed))
          (setq _ed (append _ed (list (cons 62 250)))))
        (entmod _ed)
        (setq _i (1+ _i))))
      (command "_.-WBLOCK" _out "" (list _bx _by 0.0) _ss "")
      (if _ss (sslength _ss) 0))

    (setq _n1 (_make_grey_wblock 1160500.0 -779800.0 1180500.0 -761200.0 1170500.0 -770500.0 "RIGVON-底图-平面（250）" {_lsp_str(str(PLAN_BLK))}))
    (setq _n2 (_make_grey_wblock 1130362.0 -779800.0 1150362.0 -761200.0 1140362.0 -770500.0 "RIGVON-底图-顶面（250）" {_lsp_str(str(CEIL_BLK))}))
    (list _n1 _n2)
    """
    res = server.run_lisp(lisp, timeout=180)
    print("Exported greyscale WBLOCK entity counts (plan, ceiling):", res)
    print("Closing longxiwan_orig.dwg...")
    print(server.autocad_file("close"))


if __name__ == "__main__":
    main()

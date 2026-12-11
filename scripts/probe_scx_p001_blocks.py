"""Quick probe of P001 module labels, P001 cabinet bbox, P000 cover geometry,
and exact world bounding boxes of every authentic SCX block we will normalize.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

SRC_DWG = ROOT / "samples" / "jinjiangfu_scx.dwg"
OUT_RAW = Path("/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref/probe_raw.txt")
OUT_UTF8 = Path("/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref/probe_utf8.txt")


def main() -> None:
    server.autocad_target(str(SRC_DWG))
    raw_s = str(OUT_RAW).replace("\\", "/")
    lisp = f"""
    (setvar "CMDECHO" 0)
    (setq _f (open "{raw_s}" "w"))
    (defun _w (_s) (princ (strcat _s "\\n") _f))

    (_w "=== 1. P001 RED TEXT FULL DXF ===")
    (setq _ss (ssget "X" '((0 . "TEXT") (410 . "Model"))))
    (setq _i 0)
    (while (and _ss (< _i (sslength _ss)))
      (setq _ed (entget (ssname _ss _i)) _p (cdr (assoc 10 _ed)))
      (if (and (>= (car _p) 1935000.0) (<= (car _p) 1962500.0))
        (_w (vl-princ-to-string _ed)))
      (setq _i (1+ _i)))

    (_w "\\n=== 2. P000 COVER ALL ENTITIES ===")
    (command "_.ZOOM" "_E")
    (setq _ss0 (ssget "C" (list 1898500.0 18200.0) (list 1926000.0 37800.0)))
    (setq _i 0)
    (while (and _ss0 (< _i (sslength _ss0)))
      (setq _ed (entget (ssname _ss0 _i)))
      (_w (strcat "  " (cdr (assoc 0 _ed)) " lay=" (cdr (assoc 8 _ed))
                  " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                  " tc=" (itoa (if (assoc 420 _ed) (cdr (assoc 420 _ed)) -1))
                  (if (assoc 2 _ed) (strcat " name=" (cdr (assoc 2 _ed))) "")
                  (if (assoc 10 _ed) (strcat " p10=" (vl-princ-to-string (cdr (assoc 10 _ed)))) "")
                  (if (assoc 41 _ed) (strcat " sx=" (rtos (cdr (assoc 41 _ed)) 2 4)) "")
                  (if (assoc 1 _ed) (strcat " txt=" (cdr (assoc 1 _ed))) "")))
      (setq _i (1+ _i)))

    (_w "\\n=== 3. P001 CABINET & MODULE INSERTS ===")
    (setq _ss1 (ssget "C" (list 1935100.0 18300.0) (list 1962400.0 37700.0)))
    (setq _cminx 1e99 _cminy 1e99 _cmaxx -1e99 _cmaxy -1e99)
    (setq _i 0)
    (while (and _ss1 (< _i (sslength _ss1)))
      (setq _ed (entget (ssname _ss1 _i)) _et (cdr (assoc 0 _ed)))
      (cond
        ((= _et "INSERT")
          (_w (strcat "  P1_INS " (cdr (assoc 2 _ed)) " pos=" (vl-princ-to-string (cdr (assoc 10 _ed)))
                      " sc=(" (rtos (cdr (assoc 41 _ed)) 2 4) "," (rtos (cdr (assoc 42 _ed)) 2 4) ")"
                      " rot=" (rtos (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0) 2 4))))
        ((= _et "LINE")
          (foreach _g (list (cdr (assoc 10 _ed)) (cdr (assoc 11 _ed)))
            (if (< (car _g) _cminx) (setq _cminx (car _g)))
            (if (< (cadr _g) _cminy) (setq _cminy (cadr _g)))
            (if (> (car _g) _cmaxx) (setq _cmaxx (car _g)))
            (if (> (cadr _g) _cmaxy) (setq _cmaxy (cadr _g)))))
      )
      (setq _i (1+ _i)))
    (_w (strcat "  P1_RAW_CABINET_BBOX: (" (rtos _cminx 2 1) "," (rtos _cminy 2 1) ")-(" (rtos _cmaxx 2 1) "," (rtos _cmaxy 2 1) ")"
                " w=" (rtos (- _cmaxx _cminx) 2 1) " h=" (rtos (- _cmaxy _cminy) 2 1)))

    (_w "\\n=== 4. P002 ALL INSERTS ===")
    (setq _ss2 (ssget "C" (list 1969400.0 18300.0) (list 1996700.0 37700.0)))
    (setq _i 0)
    (while (and _ss2 (< _i (sslength _ss2)))
      (setq _ed (entget (ssname _ss2 _i)))
      (if (= (cdr (assoc 0 _ed)) "INSERT")
        (_w (strcat "  P2_INS " (cdr (assoc 2 _ed)) " pos=" (vl-princ-to-string (cdr (assoc 10 _ed)))
                    " sc=(" (rtos (cdr (assoc 41 _ed)) 2 4) "," (rtos (cdr (assoc 42 _ed)) 2 4) ")"
                    " rot=" (rtos (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0) 2 4))))
      (setq _i (1+ _i)))

    (close _f)
    "probe_ok"
    """
    print("Probe:", server._run_lisp(lisp, timeout=60))
    raw = OUT_RAW.read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")
    OUT_UTF8.write_text(txt, encoding="utf-8")
    print(txt)


if __name__ == "__main__":
    main()

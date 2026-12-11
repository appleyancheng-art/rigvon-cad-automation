"""Deep per-sheet entity & block forensic audit for 《锦江府KNX智能施工图.dwg》 (沈晨笑版).
Inspects exact colors (62 & 420 truecolor), linetypes, ltscales, polyline widths,
and every INSERT block on each of the 10 sheets (P000-P009).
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
OUT_DIR = Path(
    "/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref"
)
RAW_TXT = OUT_DIR / "scx_details_raw.txt"
UTF8_TXT = OUT_DIR / "scx_details_utf8.txt"

SHEETS = [
    ("P000", 1898699.3, 18412.5, 1925830.9, 37598.4),
    ("P001", 1935190.9, 18412.5, 1962372.8, 37634.0),
    ("P002", 1969476.9, 18412.5, 1996658.8, 37634.0),
    ("P003", 2003397.0, 18412.5, 2030578.9, 37634.0),
    ("P004", 2036973.9, 18583.1, 2064155.8, 37804.6),
    ("P005", 2071105.9, 18583.1, 2098287.8, 37804.6),
    ("P006", 2105866.8, 18583.1, 2133048.7, 37804.6),
    ("P007", 2140515.0, 18583.1, 2167696.9, 37804.6),
    ("P008", 2180333.2, 18583.1, 2207515.1, 37804.6),
    ("P009", 2216244.1, 18583.1, 2243426.0, 37804.6),
]


def main() -> None:
    print("1. Ensuring jinjiangfu_scx.dwg active:", server.autocad_target(str(SRC_DWG)))
    raw_s = str(RAW_TXT).replace("\\", "/")

    sheet_lisp = " ".join(
        f'(list "{n}" {x1:.2f} {y1:.2f} {x2:.2f} {y2:.2f})' for n, x1, y1, x2, y2 in SHEETS
    )

    lisp = f"""
    (setvar "CMDECHO" 0)
    (command "_.ZOOM" "_E")
    (setq _f (open "{raw_s}" "w"))
    (defun _w (_s) (princ (strcat _s "\\n") _f))

    ; 1. Check P001 red TEXT entities specifically (why didn't they show in P001.png?)
    (_w "=== 1. P001 TEXT/MTEXT CHECK (ALL MODELSPACE IN X=1935000..1962500) ===")
    (setq _ss_t (ssget "X" '((0 . "TEXT,MTEXT") (410 . "Model"))))
    (setq _i 0)
    (while (and _ss_t (< _i (sslength _ss_t)))
      (setq _ed (entget (ssname _ss_t _i)) _p (cdr (assoc 10 _ed)))
      (if (and (>= (car _p) 1935000.0) (<= (car _p) 1962500.0))
        (_w (strcat "  " (cdr (assoc 0 _ed)) " lay=" (cdr (assoc 8 _ed))
                    " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                    " tc=" (itoa (if (assoc 420 _ed) (cdr (assoc 420 _ed)) -1))
                    " vis=" (itoa (if (assoc 60 _ed) (cdr (assoc 60 _ed)) 0))
                    " h=" (rtos (cdr (assoc 40 _ed)) 2 2)
                    " pos=(" (rtos (car _p) 2 1) "," (rtos (cadr _p) 2 1) ")"
                    " txt=" (cdr (assoc 1 _ed)))))
      (setq _i (1+ _i)))

    ; 2. Check ALL layers' exact flags (off=negative col, frozen=bit1, locked=bit4, noplot=290)
    (_w "\\n=== 2. LAYER OFF/FROZEN/NOPLOT CHECK ===")
    (setq _tb (tblnext "LAYER" T))
    (while _tb
      (setq _ln (cdr (assoc 2 _tb)))
      (setq _le (entget (tblobjname "LAYER" _ln)))
      (setq _c (cdr (assoc 62 _le)) _fl (cdr (assoc 70 _le))
            _plt (if (assoc 290 _le) (cdr (assoc 290 _le)) 1)
            _lw (if (assoc 370 _le) (cdr (assoc 370 _le)) -3))
      (if (or (< _c 0) (> _fl 0) (= _plt 0) (> _lw 0))
        (_w (strcat "  LAY: " _ln " | col=" (itoa _c) " | flag=" (itoa _fl) " | plot=" (itoa _plt) " | lw=" (itoa _lw))))
      (setq _tb (tblnext "LAYER")))

    ; 3. Per-sheet wire style breakdown (LINE & LWPOLYLINE on wiring / 0 / special colors) + ALL INSERTS
    (setq _sheets (list {sheet_lisp}))
    (foreach _sh _sheets
      (setq _sn (nth 0 _sh) _x1 (nth 1 _sh) _y1 (nth 2 _sh) _x2 (nth 3 _sh) _y2 (nth 4 _sh))
      (_w (strcat "\\n=== SHEET " _sn " WIRE STYLES & INSERTS ==="))
      (setq _ssw (ssget "C" (list _x1 _y1) (list _x2 _y2)))
      (setq _wstyles '() _inslist '())
      (if _ssw
        (progn
          (setq _j 0)
          (while (< _j (sslength _ssw))
            (setq _ed (entget (ssname _ssw _j)) _et (cdr (assoc 0 _ed)) _la (cdr (assoc 8 _ed)))
            (cond
              ((or (= _et "LINE") (= _et "LWPOLYLINE"))
                (setq _col (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                (setq _tc (if (assoc 420 _ed) (cdr (assoc 420 _ed)) -1))
                (setq _lt (if (assoc 6 _ed) (cdr (assoc 6 _ed)) "ByLayer"))
                (setq _lts (if (assoc 48 _ed) (rtos (cdr (assoc 48 _ed)) 2 2) "1"))
                (setq _cw (if (assoc 43 _ed) (rtos (cdr (assoc 43 _ed)) 2 1) "0"))
                (setq _lw (if (assoc 370 _ed) (itoa (cdr (assoc 370 _ed))) "-1"))
                ; Only log non-grey / layer 0 / wiring / light layers
                (if (or (= _la "0") (= _la "电线线路") (= _la "RC-LIGHT-天花灯具") (= _la "RC-FIN-天花轮廓线")
                        (= _la "WALL-LIGHT-非天花灯具") (= _la "YJ24地坪（地台）")
                        (not (or (= _col 8) (= _col 252) (= _col 253) (= _col 250) (= _col 256))))
                  (progn
                    (setq _key (strcat _et "|lay=" _la "|col=" (itoa _col) "|tc=" (itoa _tc) "|lt=" _lt "|lts=" _lts "|cw=" _cw "|lw=" _lw))
                    (setq _a (assoc _key _wstyles))
                    (setq _wstyles (if _a (subst (cons _key (1+ (cdr _a))) _a _wstyles) (cons (cons _key 1) _wstyles))))))
              ((= _et "INSERT")
                (setq _bn (cdr (assoc 2 _ed)))
                (setq _ip (cdr (assoc 10 _ed)))
                (setq _sx (cdr (assoc 41 _ed)) _sy (cdr (assoc 42 _ed)))
                (setq _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0))
                (setq _a (assoc _bn _inslist))
                (setq _inslist (if _a (subst (cons _bn (1+ (cdr _a))) _a _inslist) (cons (cons _bn 1) _inslist))))
            )
            (setq _j (1+ _j)))))
      (_w "  -- WIRE/NON-GREY LINE & POLYLINE STYLES --")
      (foreach _kv _wstyles
        (_w (strcat "    " (car _kv) " x " (itoa (cdr _kv)))))
      (_w "  -- BLOCK INSERTS --")
      (foreach _kv _inslist
        (_w (strcat "    BLK " (car _kv) " x " (itoa (cdr _kv)))))
    )

    ; 4. Check P003 left legend entities specifically (X in 2004000..2009500, Y in 19500..34500)
    (_w "\\n=== 4. P003 LEFT LEGEND ENTITIES ===")
    (setq _ss_leg (ssget "C" (list 2004000.0 19500.0) (list 2009500.0 34500.0)))
    (if _ss_leg
      (progn
        (setq _i 0)
        (while (< _i (sslength _ss_leg))
          (setq _ed (entget (ssname _ss_leg _i)) _et (cdr (assoc 0 _ed)))
          (setq _p (if (assoc 10 _ed) (cdr (assoc 10 _ed)) '(0 0 0)))
          (_w (strcat "  LEG " _et " lay=" (cdr (assoc 8 _ed))
                      " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                      " lt=" (if (assoc 6 _ed) (cdr (assoc 6 _ed)) "ByLayer")
                      " lts=" (if (assoc 48 _ed) (rtos (cdr (assoc 48 _ed)) 2 2) "1")
                      " cw=" (if (assoc 43 _ed) (rtos (cdr (assoc 43 _ed)) 2 1) "0")
                      " pos=(" (rtos (car _p) 2 1) "," (rtos (cadr _p) 2 1) ")"
                      (if (= _et "INSERT") (strcat " blk=" (cdr (assoc 2 _ed)) " sc=" (rtos (cdr (assoc 41 _ed)) 2 3)) "")
                      (if (or (= _et "TEXT") (= _et "MTEXT")) (strcat " txt=" (cdr (assoc 1 _ed))) "")))
          (setq _i (1+ _i)))))

    (close _f)
    "details_done"
    """
    print("2. Running detail audit:", server._run_lisp(lisp, timeout=120))
    raw = RAW_TXT.read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")
    UTF8_TXT.write_text(txt, encoding="utf-8")
    print(f"3. Saved {UTF8_TXT} ({len(txt)} chars)")


if __name__ == "__main__":
    main()

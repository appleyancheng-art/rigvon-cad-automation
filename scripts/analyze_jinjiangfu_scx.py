"""Deep forensic analyzer for 《锦江府KNX智能施工图.dwg》 (沈晨笑版 / Shen Chenxiao Edition).
Inspects Modelspace & Layouts, layers, linetypes, text styles, dimstyles, blocks (including bbox/offsets),
titleblock frames, sheet list, and all top-level text/MTEXT labels so we can analyze & 1:1 replicate it!
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

try:
    subprocess.Popen(["caffeinate", "-d", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except Exception:
    pass

SRC_DWG = ROOT / "samples" / "jinjiangfu_scx.dwg"
OUT_DIR = Path("/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref")
OUT_DIR.mkdir(parents=True, exist_ok=True)
REPORT = OUT_DIR / "scx_forensic.txt"


def main() -> None:
    print("1. Opening Jinjiangfu DWG (沈晨笑版):", server.autocad_target(str(SRC_DWG)))
    dlg = server.autocad_dialog()
    if dlg and "no dialog" not in dlg.lower():
        print("   Dialog seen:", dlg)
        for btn in ("确定", "是", "继续", "打开", "忽略", "OK", "Yes"):
            if btn in dlg:
                print("   Pressing:", btn, server.autocad_dialog(btn))
                break

    rep_s = str(REPORT).replace("\\", "/")
    lisp = f"""
    (setvar "SECURELOAD" 0)
    (setvar "CMDECHO" 0)
    (setq _f (open "{rep_s}" "w"))
    (defun _w (_s) (princ (strcat _s "\\n") _f))

    (_w "=== 1. SYSVARS & LAYOUTS ===")
    (_w (strcat "DWGNAME=" (getvar "DWGNAME")))
    (_w (strcat "LTSCALE=" (rtos (getvar "LTSCALE") 2 4) " CELTSCALE=" (rtos (getvar "CELTSCALE") 2 4)
                " DIMSTYLE=" (getvar "DIMSTYLE") " INSUNITS=" (itoa (getvar "INSUNITS"))))
    (_w (strcat "EXTMIN=" (vl-princ-to-string (getvar "EXTMIN")) " EXTMAX=" (vl-princ-to-string (getvar "EXTMAX"))))
    (_w (strcat "LAYOUTS=" (vl-princ-to-string (layoutlist))))

    (_w "\\n=== 2. LAYERS ===")
    (setq _tb (tblnext "LAYER" T))
    (while _tb
      (_w (strcat "  LAY: " (cdr (assoc 2 _tb))
                  " | col=" (itoa (cdr (assoc 62 _tb)))
                  " | lt=" (cdr (assoc 6 _tb))
                  " | flag=" (itoa (cdr (assoc 70 _tb)))))
      (setq _tb (tblnext "LAYER")))

    (_w "\\n=== 3. LINETYPES ===")
    (setq _tb (tblnext "LTYPE" T))
    (while _tb
      (_w (strcat "  LT: " (cdr (assoc 2 _tb)) " | len=" (rtos (cdr (assoc 40 _tb)) 2 2) " | desc=" (cdr (assoc 3 _tb))))
      (setq _tb (tblnext "LTYPE")))

    (_w "\\n=== 4. TEXT STYLES ===")
    (setq _tb (tblnext "STYLE" T))
    (while _tb
      (_w (strcat "  STYLE: " (cdr (assoc 2 _tb)) " | font=" (cdr (assoc 3 _tb)) " | big=" (if (assoc 4 _tb) (cdr (assoc 4 _tb)) "")))
      (setq _tb (tblnext "STYLE")))

    (_w "\\n=== 5. DIMSTYLES ===")
    (setq _tb (tblnext "DIMSTYLE" T))
    (while _tb
      (_w (strcat "  DIMSTYLE: " (cdr (assoc 2 _tb))
                  " | TXT=" (if (assoc 140 _tb) (rtos (cdr (assoc 140 _tb)) 2 2) "-")
                  " | ASZ=" (if (assoc 41 _tb) (rtos (cdr (assoc 41 _tb)) 2 2) "-")
                  " | SC=" (if (assoc 40 _tb) (rtos (cdr (assoc 40 _tb)) 2 2) "-")
                  " | CLRD=" (if (assoc 176 _tb) (itoa (cdr (assoc 176 _tb))) "-")
                  " | CLRE=" (if (assoc 177 _tb) (itoa (cdr (assoc 177 _tb))) "-")
                  " | CLRT=" (if (assoc 178 _tb) (itoa (cdr (assoc 178 _tb))) "-")))
      (setq _tb (tblnext "DIMSTYLE")))

    (_w "\\n=== 6. MODELSPACE ENTITY BREAKDOWN ===")
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _types nil _lays nil _ins_cnt nil _n (if _ss (sslength _ss) 0) _i 0)
    (_w (strcat "Modelspace total entities: " (itoa _n)))
    (while (< _i _n)
      (setq _ed (entget (ssname _ss _i)) _t (cdr (assoc 0 _ed)) _l (cdr (assoc 8 _ed)))
      (setq _types (if (assoc _t _types) (subst (cons _t (1+ (cdr (assoc _t _types)))) (assoc _t _types) _types) (cons (cons _t 1) _types)))
      (setq _lays (if (assoc _l _lays) (subst (cons _l (1+ (cdr (assoc _l _lays)))) (assoc _l _lays) _lays) (cons (cons _l 1) _lays)))
      (if (= _t "INSERT")
        (progn
          (setq _bn (cdr (assoc 2 _ed)))
          (setq _ins_cnt (if (assoc _bn _ins_cnt) (subst (cons _bn (1+ (cdr (assoc _bn _ins_cnt)))) (assoc _bn _ins_cnt) _ins_cnt) (cons (cons _bn 1) _ins_cnt)))))
      (setq _i (1+ _i)))
    (_w (strcat "  BY TYPE: " (vl-princ-to-string _types)))
    (_w "  BY LAYER (non-zero):")
    (foreach _kv _lays (_w (strcat "    " (car _kv) " : " (itoa (cdr _kv)))))

    (_w "\\n=== 7. MODELSPACE INSERT SUMMARY ===")
    (foreach _kv _ins_cnt (_w (strcat "  INS " (car _kv) " x " (itoa (cdr _kv)))))

    (_w "\\n=== 8. BLOCK DEFINITIONS (NON-ANON) ===")
    (setq _tb (tblnext "BLOCK" T))
    (while _tb
      (setq _bn (cdr (assoc 2 _tb)))
      (if (/= (substr _bn 1 1) "*")
        (progn
          (setq _be (cdr (assoc -2 _tb)) _cnt 0 _bt nil _x0 1e20 _x1 -1e20 _y0 1e20 _y1 -1e20)
          (while _be
            (setq _bed (entget _be) _t (cdr (assoc 0 _bed)) _cnt (1+ _cnt))
            (setq _bt (if (assoc _t _bt) (subst (cons _t (1+ (cdr (assoc _t _bt)))) (assoc _t _bt) _bt) (cons (cons _t 1) _bt)))
            (if (assoc 10 _bed)
              (progn
                (setq _p (cdr (assoc 10 _bed)))
                (if (and (listp _p) (numberp (car _p)) (numberp (cadr _p)))
                  (progn
                    (if (< (car _p) _x0) (setq _x0 (car _p)))
                    (if (> (car _p) _x1) (setq _x1 (car _p)))
                    (if (< (cadr _p) _y0) (setq _y0 (cadr _p)))
                    (if (> (cadr _p) _y1) (setq _y1 (cadr _p)))))))
            (setq _be (entnext _be)))
          (_w (strcat "  BLK " _bn " | n=" (itoa _cnt)
                      " | x=[" (if (< _x0 1e19) (rtos _x0 2 1) "-") "," (if (> _x1 -1e19) (rtos _x1 2 1) "-") "]"
                      " y=[" (if (< _y0 1e19) (rtos _y0 2 1) "-") "," (if (> _y1 -1e19) (rtos _y1 2 1) "-") "]"
                      " | " (vl-princ-to-string _bt)))))
      (setq _tb (tblnext "BLOCK")))

    (_w "\\n=== 9. LARGE POLYLINES / TITLEBLOCK INSERTS & ALL TEXT/MTEXT SAMPLES ===")
    (setq _i 0)
    (while (< _i _n)
      (setq _ed (entget (ssname _ss _i)) _t (cdr (assoc 0 _ed)))
      (cond
        ((= _t "INSERT")
          (setq _bn (cdr (assoc 2 _ed)) _p (cdr (assoc 10 _ed))
                _sx (if (assoc 41 _ed) (cdr (assoc 41 _ed)) 1.0)
                _sy (if (assoc 42 _ed) (cdr (assoc 42 _ed)) 1.0))
          (if (or (wcmatch _bn "*图框*,*框*,*FRAME*,*A3*,*TITLE*,*表*,*目录*,*封面*,*说明*,*图例*,*平面*,*顶面*,*系统*")
                  (> (abs _sx) 5.0) (= (cdr (assoc _bn _ins_cnt)) 1) (<= (cdr (assoc _bn _ins_cnt)) 20))
            (_w (strcat "  INST: " _bn " lay=" (cdr (assoc 8 _ed)) " pos=(" (rtos (car _p) 2 1) "," (rtos (cadr _p) 2 1) ") sc=(" (rtos _sx 2 3) "," (rtos _sy 2 3) ")"))))
        ((or (= _t "TEXT") (= _t "MTEXT"))
          (setq _p (cdr (assoc 10 _ed)) _h (cdr (assoc 40 _ed)) _txt (cdr (assoc 1 _ed)))
          (if (and _txt (> (strlen _txt) 0) (>= _h 140.0))
            (_w (strcat "  " _t " lay=" (cdr (assoc 8 _ed)) " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                        " h=" (rtos _h 2 1) " pos=(" (rtos (car _p) 2 1) "," (rtos (cadr _p) 2 1) ") txt=" (substr _txt 1 90))))))
      (setq _i (1+ _i)))

    ; Check Paper Space Layouts counts too!
    (_w "\\n=== 10. PAPER SPACE LAYOUT ENTITIES ===")
    (foreach _lo (layoutlist)
      (setq _ssl (ssget "_X" (list (cons 410 _lo))))
      (_w (strcat "  LAYOUT " _lo ": entities=" (itoa (if _ssl (sslength _ssl) 0)))))

    (close _f)
    "audit_done"
    """
    print("2. Running forensic LISP scan:", server.run_lisp(lisp, timeout=180))
    txt = REPORT.read_bytes().decode("gb18030", errors="replace")
    (OUT_DIR / "scx_forensic_utf8.txt").write_text(txt, encoding="utf-8")
    print(f"3. Saved UTF-8 forensic report ({len(txt)} chars):", OUT_DIR / "scx_forensic_utf8.txt")


if __name__ == "__main__":
    main()

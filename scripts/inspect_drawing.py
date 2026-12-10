"""Inspect a DWG sample drawing in AutoCAD 2026 via AutoLISP and export structured specs."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

SAMPLE_DWG = str(ROOT / "samples" / "江山云著3-1101（KNX智能家居施工图）.dwg")
OUT_DIR = ROOT / "analysis"
OUT_DIR.mkdir(exist_ok=True)


def run_and_save(name: str, lisp_code: str, timeout: float = 120) -> str:
    res = server.autocad_lisp(lisp_code, timeout=timeout)
    (OUT_DIR / f"{name}.txt").write_text(res, encoding="utf-8")
    return res


def main() -> None:
    print("Opening sample drawing...")
    print("target:", server.autocad_target(SAMPLE_DWG))

    # 1. General info, system vars, layouts, plot configs
    info_lisp = """
    (defun _json_esc (_s)
      (if (not _s) "" (vl-string-translate "\\\\""/" _s)))
    (setq _layouts (layoutlist))
    (setq _ms_ss (ssget "_X" '((410 . "Model"))))
    (setq _ms_cnt (if _ms_ss (sslength _ms_ss) 0))
    (list
      (cons "dwgname" (getvar "DWGNAME"))
      (cons "insunits" (getvar "INSUNITS"))
      (cons "lunits" (getvar "LUNITS"))
      (cons "dimscale" (getvar "DIMSCALE"))
      (cons "ltscale" (getvar "LTSCALE"))
      (cons "celtscale" (getvar "CELTSCALE"))
      (cons "textstyle" (getvar "TEXTSTYLE"))
      (cons "dimstyle" (getvar "DIMSTYLE"))
      (cons "ctab" (getvar "CTAB"))
      (cons "extmin" (getvar "EXTMIN"))
      (cons "extmax" (getvar "EXTMAX"))
      (cons "ms_entities" _ms_cnt)
      (cons "layouts" _layouts)
    )
    """
    print("1. Basic info:", run_and_save("01_basic_info", info_lisp))

    # 2. Layers + entity counts per layer (across entire drawing)
    layers_lisp = f"""
    (setq _f (open "{str(OUT_DIR / '02_layers.tsv').replace(chr(92), '/')}" "w"))
    (setq _t (tblnext "LAYER" T))
    (while _t
      (setq _name (cdr (assoc 2 _t))
            _col (cdr (assoc 62 _t))
            _lt (cdr (assoc 6 _t))
            _lw (cdr (assoc 370 _t))
            _flag (cdr (assoc 70 _t)))
      (setq _ss (ssget "_X" (list (cons 8 _name))))
      (setq _cnt (if _ss (sslength _ss) 0))
      (princ (strcat _name "\\t" (itoa (if _col _col 7)) "\\t" (if _lt _lt "Continuous") "\\t" (itoa (if _lw _lw -3)) "\\t" (itoa (if _flag _flag 0)) "\\t" (itoa _cnt) "\\n") _f)
      (setq _t (tblnext "LAYER")))
    (close _f)
    "ok"
    """
    print("2. Layers:", server.autocad_lisp(layers_lisp, timeout=120))

    # 3. Text styles & Dimstyles
    styles_lisp = f"""
    (setq _f (open "{str(OUT_DIR / '03_styles.tsv').replace(chr(92), '/')}" "w"))
    (setq _t (tblnext "STYLE" T))
    (while _t
      (princ (strcat "STYLE\\t" (cdr (assoc 2 _t)) "\\t" (if (assoc 3 _t) (cdr (assoc 3 _t)) "") "\\t" (if (assoc 4 _t) (cdr (assoc 4 _t)) "") "\\t" (rtos (cdr (assoc 40 _t)) 2 2) "\\t" (rtos (cdr (assoc 41 _t)) 2 2) "\\n") _f)
      (setq _t (tblnext "STYLE")))
    (setq _d (tblnext "DIMSTYLE" T))
    (while _d
      (princ (strcat "DIMSTYLE\\t" (cdr (assoc 2 _d)) "\\tDIMSCALE=" (rtos (if (assoc 40 _d) (cdr (assoc 40 _d)) 1.0) 2 2) "\\tDIMTXT=" (rtos (if (assoc 140 _d) (cdr (assoc 140 _d)) 0.0) 2 2) "\\tDIMASZ=" (rtos (if (assoc 41 _d) (cdr (assoc 41 _d)) 0.0) 2 2) "\\n") _f)
      (setq _d (tblnext "DIMSTYLE")))
    (close _f)
    "ok"
    """
    print("3. Styles:", server.autocad_lisp(styles_lisp, timeout=120))

    # 4. Block definitions + insert counts + attdefs
    blocks_lisp = f"""
    (setq _f (open "{str(OUT_DIR / '04_blocks.tsv').replace(chr(92), '/')}" "w"))
    (setq _b (tblnext "BLOCK" T))
    (while _b
      (setq _bname (cdr (assoc 2 _b)))
      (if (/= (substr _bname 1 1) "*")
        (progn
          (setq _ss (ssget "_X" (list (cons 0 "INSERT") (cons 2 _bname))))
          (setq _cnt (if _ss (sslength _ss) 0))
          (setq _en (cdr (assoc -2 _b)) _ecnt 0 _atts "")
          (while _en
            (setq _ed (entget _en) _et (cdr (assoc 0 _ed)))
            (setq _ecnt (1+ _ecnt))
            (if (= _et "ATTDEF")
              (setq _atts (strcat _atts (cdr (assoc 2 _ed)) ":" (if (assoc 1 _ed) (cdr (assoc 1 _ed)) "") ";")))
            (setq _en (entnext _en)))
          (princ (strcat _bname "\\t" (itoa _cnt) "\\t" (itoa _ecnt) "\\t" _atts "\\n") _f)))
      (setq _b (tblnext "BLOCK")))
    (close _f)
    "ok"
    """
    print("4. Blocks:", server.autocad_lisp(blocks_lisp, timeout=180))

    # 5. Entity type breakdown & sample texts / block attributes
    samples_lisp = f"""
    (setq _f (open "{str(OUT_DIR / '05_texts_and_layouts.tsv').replace(chr(92), '/')}" "w"))
    (setq _ss (ssget "_X" '((0 . "TEXT,MTEXT"))))
    (setq _i 0 _max (if _ss (min (sslength _ss) 300) 0))
    (while (< _i _max)
      (setq _ed (entget (ssname _ss _i)))
      (setq _txt (cdr (assoc 1 _ed)))
      (setq _txt (vl-string-subst " " "\\n" (vl-string-subst " " "\\r" (if _txt _txt ""))))
      (princ (strcat (cdr (assoc 410 _ed)) "\\t" (cdr (assoc 8 _ed)) "\\t" (cdr (assoc 0 _ed)) "\\t" (rtos (if (assoc 40 _ed) (cdr (assoc 40 _ed)) 0.0) 2 1) "\\t" _txt "\\n") _f)
      (setq _i (1+ _i)))
    (close _f)
    (if _ss (sslength _ss) 0)
    """
    print("5. Texts count:", server.autocad_lisp(samples_lisp, timeout=180))

    # 6. Plot / Page setup info from ACAD_LAYOUT dictionary (via DXF group codes on layout objects)
    plot_lisp = f"""
    (setq _f (open "{str(OUT_DIR / '06_plot_settings.tsv').replace(chr(92), '/')}" "w"))
    (setq _dict (dictsearch (namedobjdict) "ACAD_LAYOUT"))
    (foreach _item _dict
      (if (= (car _item) 350)
        (progn
          (setq _ed (entget (cdr _item)))
          (setq _lname (if (assoc 1 _ed) (cdr (assoc 1 _ed)) ""))
          (setq _cfg (if (assoc 2 _ed) (cdr (assoc 2 _ed)) ""))
          (setq _media (if (assoc 4 _ed) (cdr (assoc 4 _ed)) ""))
          (setq _ctb (if (assoc 7 _ed) (cdr (assoc 7 _ed)) ""))
          (princ (strcat _lname "\\tplotter=" _cfg "\\tpaper=" _media "\\tctb=" _ctb "\\n") _f))))
    (close _f)
    "ok"
    """
    print("6. Plot settings:", server.autocad_lisp(plot_lisp, timeout=60))


if __name__ == "__main__":
    main()

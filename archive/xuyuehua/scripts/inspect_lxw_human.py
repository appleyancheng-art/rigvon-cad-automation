"""Inspect the human-drawn Longxiwan final construction DWG for 1:1 gap analysis."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

HUMAN_DWG = ROOT / "samples" / "lxw_human_final.dwg"
OUT_DIR = ROOT / "analysis" / "lxw_human"
OUT_DIR.mkdir(parents=True, exist_ok=True)


def main() -> None:
    try:
        server.autocad_file("close")
    except Exception:
        pass
    # Check if save dialog popped on lxw_work.dwg
    d = server.autocad_dialog()
    if "保存" in d:
        server.autocad_dialog("不保存")

    print("1. Opening human-drawn DWG:", server.autocad_target(str(HUMAN_DWG)))
    print("2. Drawing info:", server.autocad_drawing_info())

    # Export page titles, layers, blocks, entity types
    lisp = f"""
    (setvar "SECURELOAD" 0)
    (setq _f_lay (open "{str(OUT_DIR / 'layers.tsv')}" "w"))
    (setq _t (tblnext "LAYER" T))
    (while _t
      (setq _nm (cdr (assoc 2 _t)) _col (cdr (assoc 62 _t)) _lt (cdr (assoc 6 _t)))
      (setq _ss (ssget "_X" (list (cons 8 _nm) (cons 410 "Model"))))
      (princ (strcat _nm "\\t" (itoa (if _col _col 7)) "\\t" (if _lt _lt "Continuous") "\\t" (itoa (if _ss (sslength _ss) 0)) "\\n") _f_lay)
      (setq _t (tblnext "LAYER")))
    (close _f_lay)

    (setq _f_blk (open "{str(OUT_DIR / 'blocks.tsv')}" "w"))
    (setq _b (tblnext "BLOCK" T))
    (while _b
      (setq _bn (cdr (assoc 2 _b)))
      (if (/= (substr _bn 1 1) "*")
        (progn
          (setq _ss (ssget "_X" (list (cons 0 "INSERT") (cons 2 _bn) (cons 410 "Model"))))
          (if (and _ss (> (sslength _ss) 0))
            (progn
              (setq _ed (entget (ssname _ss 0)) _p (cdr (assoc 10 _ed)))
              (princ (strcat _bn "\\t" (itoa (sslength _ss)) "\\t" (cdr (assoc 8 _ed)) "\\t"
                (rtos (car _p) 2 1) "," (rtos (cadr _p) 2 1) "\\t"
                (rtos (cdr (assoc 41 _ed)) 2 3) "\\n") _f_blk)))))
      (setq _b (tblnext "BLOCK")))
    (close _f_blk)

    (setq _f_txt (open "{str(OUT_DIR / 'frame_texts.tsv')}" "w"))
    (setq _ss (ssget "_X" (list (cons 0 "TEXT,MTEXT") (cons 410 "Model"))))
    (setq _i 0 _n (if _ss (sslength _ss) 0))
    (while (< _i _n)
      (setq _ed (entget (ssname _ss _i)))
      (setq _p (cdr (assoc 10 _ed)) _ht (cdr (assoc 40 _ed)) _lay (cdr (assoc 8 _ed)) _txt (cdr (assoc 1 _ed)))
      (setq _txt (vl-string-subst " " "\\n" (vl-string-subst " " "\\r" (if _txt _txt ""))))
      (if (or (wcmatch _lay "*图框*") (wcmatch _txt "*P0*") (wcmatch _txt "*系统图*") (wcmatch _txt "*规划图*") (wcmatch _txt "*布置图*") (> _ht 160.0))
        (princ (strcat _lay "\\t" (rtos _ht 2 1) "\\t" (rtos (car _p) 2 1) "," (rtos (cadr _p) 2 1) "\\t" _txt "\\n") _f_txt))
      (setq _i (1+ _i)))
    (close _f_txt)
    "exported_ok"
    """
    print("3. Export:", server.run_lisp(lisp, timeout=120))

    for p in OUT_DIR.glob("*.tsv"):
        raw = p.read_bytes()
        try:
            txt = raw.decode("utf-8")
        except UnicodeDecodeError:
            txt = raw.decode("gb18030", errors="replace")
        p.write_text(txt, encoding="utf-8")
    print("4. Normalized TSVs to UTF-8.")


if __name__ == "__main__":
    main()

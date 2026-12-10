"""Export all modelspace entities from the currently open original_ro.dwg."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

OUT_TSV = ROOT / "analysis" / "full_original_entities.tsv"


def main() -> None:
    stats = server.run_lisp("""
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _i 0 _counts nil)
    (while (< _i (sslength _ss))
      (setq _t (cdr (assoc 0 (entget (ssname _ss _i)))))
      (setq _cur (assoc _t _counts))
      (if _cur
        (setq _counts (subst (cons _t (1+ (cdr _cur))) _cur _counts))
        (setq _counts (cons (cons _t 1) _counts)))
      (setq _i (1+ _i)))
    (list (cons "total" (sslength _ss)) (cons "types" _counts))
    """, timeout=120)
    print("Full original stats:", stats)

    # Export all LINE, LWPOLYLINE, POLYLINE, CIRCLE, ARC, ELLIPSE, SPLINE, TEXT, MTEXT, INSERT, DIMENSION, HATCH, SOLID, POINT
    export_lisp = f"""
    (setq _f (open "{str(OUT_TSV)}" "w"))
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _i 0 _n (if _ss (sslength _ss) 0))
    (while (< _i _n)
      (setq _ed (entget (ssname _ss _i)))
      (setq _t (cdr (assoc 0 _ed)) _lay (cdr (assoc 8 _ed)))
      (setq _col (if (assoc 62 _ed) (itoa (cdr (assoc 62 _ed))) ""))
      (setq _lw (if (assoc 370 _ed) (itoa (cdr (assoc 370 _ed))) ""))
      (setq _lt (if (assoc 6 _ed) (cdr (assoc 6 _ed)) ""))
      (cond
        ((= _t "INSERT")
          (setq _p (cdr (assoc 10 _ed)))
          (princ (strcat "INSERT\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t" (cdr (assoc 2 _ed)) "\\t"
            (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t"
            (rtos (cdr (assoc 41 _ed)) 2 6) "\\t"
            (rtos (cdr (assoc 42 _ed)) 2 6) "\\t"
            (rtos (cdr (assoc 50 _ed)) 2 6) "\\n") _f))
        ((= _t "LINE")
          (setq _p1 (cdr (assoc 10 _ed)) _p2 (cdr (assoc 11 _ed)))
          (princ (strcat "LINE\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t"
            (rtos (car _p1) 2 4) "," (rtos (cadr _p1) 2 4) "\\t"
            (rtos (car _p2) 2 4) "," (rtos (cadr _p2) 2 4) "\\n") _f))
        ((= _t "LWPOLYLINE")
          (setq _pts "" _closed (if (= (logand (cdr (assoc 70 _ed)) 1) 1) "1" "0"))
          (foreach _g _ed (if (= (car _g) 10)
            (setq _pts (strcat _pts (if (= _pts "") "" ";") (rtos (cadr _g) 2 4) "," (rtos (caddr _g) 2 4)))))
          (princ (strcat "LWPOLYLINE\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t" _closed "\\t" _pts "\\n") _f))
        ((= _t "CIRCLE")
          (setq _p (cdr (assoc 10 _ed)) _r (cdr (assoc 40 _ed)))
          (princ (strcat "CIRCLE\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t"
            (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t" (rtos _r 2 4) "\\n") _f))
        ((= _t "ARC")
          (setq _p (cdr (assoc 10 _ed)) _r (cdr (assoc 40 _ed)) _a1 (cdr (assoc 50 _ed)) _a2 (cdr (assoc 51 _ed)))
          (princ (strcat "ARC\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t"
            (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t" (rtos _r 2 4) "\\t"
            (rtos _a1 2 6) "\\t" (rtos _a2 2 6) "\\n") _f))
        ((or (= _t "TEXT") (= _t "MTEXT"))
          (setq _p (cdr (assoc 10 _ed))
                _ht (if (assoc 40 _ed) (cdr (assoc 40 _ed)) 100.0)
                _w (if (assoc 41 _ed) (cdr (assoc 41 _ed)) 0.0)
                _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0)
                _att (if (assoc 71 _ed) (cdr (assoc 71 _ed)) 1)
                _sty (if (assoc 7 _ed) (cdr (assoc 7 _ed)) "Standard")
                _txt (if (assoc 1 _ed) (cdr (assoc 1 _ed)) ""))
          (setq _txt (vl-string-subst " " "\\n" (vl-string-subst " " "\\r" _txt)))
          (princ (strcat _t "\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t"
            (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t"
            (rtos _ht 2 4) "\\t" (rtos _w 2 4) "\\t" (rtos _rot 2 6) "\\t"
            (itoa _att) "\\t" _sty "\\t" _txt "\\n") _f))
        (T
          (princ (strcat _t "\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\tOTHER\\n") _f))
      )
      (setq _i (1+ _i)))
    (close _f)
    _n
    """
    cnt = server.run_lisp(export_lisp, timeout=180)
    print("Exported count:", cnt)
    raw = OUT_TSV.read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")
    OUT_TSV.write_text(txt, encoding="utf-8")
    print("Saved UTF-8 TSV:", OUT_TSV)


if __name__ == "__main__":
    main()

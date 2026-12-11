"""Export furniture-free, pure-250-grey plan & ceiling bases WITH full outer dimensions (14810x12170)."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

ORIG_DWG = ROOT / "samples" / "longxiwan_orig.dwg"
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)

DROP_LAYERS = [
    "家具", "P-活动家具", "P-Furniture(活动家具)", "0000SC-P-活动家具", "0000SC-P-平面用电设备",
    "DS-活动家具", "DS-洁具", "P-洁具及配件（地坪图不显示）", "DS-绿化陈设", "DS-电器",
    "F-地坪填充", "FC-铺贴填充", "F-地坪分割线", "P-平面高差", "家具活动", "FC-硬装线条", "FC-硬装造型",
    "DS-定制五金",
]


def main() -> None:
    print("1. Ensuring longxiwan_orig.dwg is active...")
    server.autocad_target(str(ORIG_DWG))
    drop_lisp = " ".join(f'"{l}"' for l in DROP_LAYERS)
    plan_lsp = str(STAGES / "lxw_clean_plan_v3.lsp").replace("\\", "/")
    ceil_lsp = str(STAGES / "lxw_clean_ceil_v3.lsp").replace("\\", "/")

    # Note: widened window (1158000..-781000 to 1181000..-759500) captures ALL 57 SH-尺寸标注 outer dimensions!
    # Also exclude LEGEND_* blocks in modelspace (loose beds/sofas/sanitary blocks placed on layer 0).
    lisp = f"""
    (setvar "SECURELOAD" 0)
    (setq _drop (list {drop_lisp}))
    (defun _clean_ed (_ed _is_dim _is_hatch / _out)
      (setq _out nil)
      (foreach _g _ed
        (cond
          ((member (car _g) (quote (-1 5 330 360))))
          ((and _is_dim (= (car _g) 2)))
          ((and _is_hatch (= (car _g) 97)) (setq _out (cons (cons 97 0) _out)))
          ((= (type (cdr _g)) (quote ENAME)))
          (T (setq _out (cons _g _out)))))
      (reverse _out))

    (defun _export_clean_area (_x1 _y1 _x2 _y2 _out_path _target_lay _drop_legend / _ss _i _en _ed _lay _t _bn _ced _f _n _b _be _bed)
      (command "_.ZOOM" "_W" (list (- _x1 500.0) (- _y1 500.0)) (list (+ _x2 500.0) (+ _y2 500.0)))
      (setq _f (open _out_path "w"))
      (setq _b (tblnext "BLOCK" T))
      (while _b
        (setq _bn (cdr (assoc 2 _b)))
        (if (and (/= (substr _bn 1 1) "*") (not (and _drop_legend (wcmatch _bn "LEGEND_*"))))
          (progn
            (princ "(if (not (tblsearch \\"BLOCK\\" " _f) (prin1 _bn _f) (princ ")) (progn\\n" _f)
            (princ "(entmake (list (cons 0 \\"BLOCK\\") (cons 2 " _f) (prin1 _bn _f)
                   (princ ") (cons 70 0) (cons 10 (quote (0.0 0.0 0.0)))))\\n" _f)
            (setq _be (cdr (assoc -2 _b)))
            (while _be
              (setq _bed (entget _be) _t (cdr (assoc 0 _bed)))
              (setq _ced (_clean_ed _bed (= _t "DIMENSION") (= _t "HATCH")))
              (setq _ced (vl-remove-if (function (lambda (_g) (= (car _g) 410))) _ced))
              (setq _ced (subst (cons 8 "0") (assoc 8 _ced) _ced))
              (if (assoc 62 _ced) (setq _ced (subst (cons 62 250) (assoc 62 _ced) _ced))
                                  (setq _ced (append _ced (list (cons 62 250)))))
              (princ "(entmake (quote " _f) (prin1 _ced _f) (princ "))\\n" _f)
              (setq _be (entnext _be)))
            (princ "(entmake (quote ((0 . \\"ENDBLK\\"))))\\n))\\n" _f)))
        (setq _b (tblnext "BLOCK")))

      (setq _ss (ssget "_W" (list _x1 _y1) (list _x2 _y2)))
      (setq _i 0 _n 0)
      (if _ss (while (< _i (sslength _ss))
        (setq _en (ssname _ss _i) _ed (entget _en) _lay (cdr (assoc 8 _ed)) _t (cdr (assoc 0 _ed)))
        (setq _skip (or (member _lay _drop) (= _t "HATCH")
                        (and (= _t "INSERT") _drop_legend (wcmatch (cdr (assoc 2 _ed)) "LEGEND_*"))))
        (if (not _skip)
          (progn
            (setq _ced (_clean_ed _ed (= _t "DIMENSION") nil))
            (setq _ced (subst (cons 8 _target_lay) (assoc 8 _ced) _ced))
            (if (assoc 62 _ced) (setq _ced (subst (cons 62 250) (assoc 62 _ced) _ced))
                                (setq _ced (append _ced (list (cons 62 250)))))
            (princ "(if (entmake (quote " _f) (prin1 _ced _f) (princ ")) (ssadd (entlast) _base_ss))\\n" _f)
            (setq _n (1+ _n))))
        (setq _i (1+ _i))))
      (close _f)
      _n)

    (setq _np (_export_clean_area 1158500.0 -780500.0 1180500.0 -760000.0 "{plan_lsp}" "RIGVON-底图-平面+顶面（250）" T))
    (setq _nc (_export_clean_area 1128362.0 -780500.0 1150362.0 -760000.0 "{ceil_lsp}" "RIGVON-底图-平面+顶面（250）" T))
    (list _np _nc)
    """
    res = server.run_lisp(lisp, timeout=180)
    print("Clean v3 base counts (plan, ceil):", res)
    print("Close:", server.autocad_file("close"))


if __name__ == "__main__":
    main()

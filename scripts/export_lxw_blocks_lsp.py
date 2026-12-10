"""Export lxw_plan_base.dwg and lxw_ceiling_base.dwg into lossless AutoLISP block-definition loaders."""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

PLAN_DWG = ROOT / "analysis" / "lxw_plan_base.dwg"
CEIL_DWG = ROOT / "analysis" / "lxw_ceiling_base.dwg"
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)


def export_dwg_as_block(dwg_path: Path, blk_name: str, out_lsp: Path, target_layer: str, base_pt: tuple[float, float]) -> None:
    print(f"Opening {dwg_path.name}:", server.autocad_target(str(dwg_path)))
    out_posix = str(out_lsp).replace("\\", "/")
    bx, by = base_pt
    lisp = f"""
    (defun _clean_ed (_ed _is_dim _is_hatch / _out)
      (setq _out nil)
      (foreach _g _ed
        (cond
          ((member (car _g) (quote (-1 5 330 360 410))))
          ((and _is_dim (= (car _g) 2)))
          ((and _is_hatch (= (car _g) 97)) (setq _out (cons (cons 97 0) _out)))
          ((= (type (cdr _g)) (quote ENAME)))
          (T (setq _out (cons _g _out)))))
      (reverse _out))

    (setq _f (open "{out_posix}" "w"))
    ; 1. Export all non-anonymous sub-blocks needed by INSERTs
    (setq _b (tblnext "BLOCK" T))
    (while _b
      (setq _bn (cdr (assoc 2 _b)))
      (if (and (/= (substr _bn 1 1) "*") (not (tblsearch "BLOCK" _bn))) nil)
      (if (/= (substr _bn 1 1) "*")
        (progn
          (princ "(if (not (tblsearch \\"BLOCK\\" " _f) (prin1 _bn _f) (princ ")) (progn\\n" _f)
          (princ "(entmake (list (cons 0 \\"BLOCK\\") (cons 2 " _f) (prin1 _bn _f)
                 (princ ") (cons 70 0) (cons 10 (quote (0.0 0.0 0.0)))))\\n" _f)
          (setq _en (cdr (assoc -2 _b)))
          (while _en
            (setq _ed (entget _en) _t (cdr (assoc 0 _ed)))
            (setq _ced (_clean_ed _ed (= _t "DIMENSION") (= _t "HATCH")))
            (princ "(entmake (quote " _f) (prin1 _ced _f) (princ "))\\n" _f)
            (setq _en (entnext _en)))
          (princ "(entmake (quote ((0 . \\"ENDBLK\\"))))\\n))\\n" _f)))
      (setq _b (tblnext "BLOCK")))

    ; 2. Define outer block {blk_name} containing all modelspace entities with basepoint ({bx}, {by})
    (princ "(entmake (list (cons 0 \\"BLOCK\\") (cons 2 \\"{blk_name}\\") (cons 70 0) (cons 10 (quote ({bx} {by} 0.0)))))\\n" _f)
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _i 0 _n (if _ss (sslength _ss) 0))
    (while (< _i _n)
      (setq _ed (entget (ssname _ss _i)) _t (cdr (assoc 0 _ed)))
      (setq _ced (_clean_ed _ed (= _t "DIMENSION") (= _t "HATCH")))
      (setq _ced (subst (cons 8 "{target_layer}") (assoc 8 _ced) _ced))
      (if (assoc 62 _ced)
        (setq _ced (subst (cons 62 250) (assoc 62 _ced) _ced))
        (setq _ced (append _ced (list (cons 62 250)))))
      (princ "(entmake (quote " _f) (prin1 _ced _f) (princ "))\\n" _f)
      (setq _i (1+ _i)))
    (princ "(entmake (quote ((0 . \\"ENDBLK\\"))))\\n" _f)
    (close _f)
    _n
    """
    cnt = server.run_lisp(lisp, timeout=180)
    print(f"   Exported {cnt} entities into {out_lsp.name}")
    print("   Close:", server.autocad_file("close"))


def main() -> None:
    # Close current lxw_work.dwg if open
    try:
        server.autocad_file("close")
    except Exception:
        pass
    export_dwg_as_block(PLAN_DWG, "LXW_PLAN", STAGES / "lxw_plan_def.lsp", "RIGVON-底图-平面（250）", (1170500.0, -770500.0))
    export_dwg_as_block(CEIL_DWG, "LXW_CEIL", STAGES / "lxw_ceil_def.lsp", "RIGVON-底图-顶面（250）", (1140362.0, -770500.0))


if __name__ == "__main__":
    main()

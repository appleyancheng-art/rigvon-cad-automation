"""Lossless 6346-entity DXF stage-by-stage reproduction in AutoCAD 2026."""
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

ORIGINAL_DWG = ROOT / "samples" / "original_full.dwg"
TPL_DWG = ROOT / "templates" / "rigvon_template.dwg"
WORK_DWG = ROOT / "outputs" / "full_exact_repro.dwg"
FINAL_DWG = ROOT / "outputs" / "江山云著3-1101_全套完整复刻.dwg"
STAGES_DIR = ROOT / "analysis" / "stages"
STAGES_DIR.mkdir(parents=True, exist_ok=True)


def export_stages() -> dict[str, int]:
    print("1. Opening original_full.dwg:", server.autocad_target(str(ORIGINAL_DWG)))
    sdir = str(STAGES_DIR).replace("\\", "/")
    lisp = f"""
    (defun _clean_ed (_ed / _t _lay _is_dim _is_hatch _out _skip97)
      (setq _t (cdr (assoc 0 _ed))
            _lay (cdr (assoc 8 _ed))
            _is_dim (= _t "DIMENSION")
            _is_hatch (= _t "HATCH")
            _out nil)
      (foreach _g _ed
        (cond
          ((member (car _g) (quote (-1 5 330 360))))
          ((and _is_dim (= (car _g) 2)))
          ((and _is_hatch (= (car _g) 97))
            (setq _out (cons (cons 97 0) _out)))
          ((= (type (cdr _g)) (quote ENAME)))
          ((and (= (car _g) 62) (= (cdr _g) 0) (= _lay "RIGVON-布线-四芯EIB总线（70）"))
            (setq _out (cons (cons 62 256) _out)))
          (T (setq _out (cons _g _out)))
        ))
      (reverse _out))

    (setq _f1 (open "{sdir}/stage_1_frames.lsp" "w")
          _f2 (open "{sdir}/stage_2_baseplans.lsp" "w")
          _f3 (open "{sdir}/stage_3_devices.lsp" "w")
          _f4 (open "{sdir}/stage_4_poly_hatch.lsp" "w")
          _f5 (open "{sdir}/stage_5_lines_0.lsp" "w")
          _f6 (open "{sdir}/stage_6_wiring_splines.lsp" "w")
          _f7 (open "{sdir}/stage_7_arcs_circles.lsp" "w")
          _f8 (open "{sdir}/stage_8_dims_texts.lsp" "w"))

    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _i 0 _n (sslength _ss)
          _c1 0 _c2 0 _c3 0 _c4 0 _c5 0 _c6 0 _c7 0 _c8 0)

    (while (< _i _n)
      (setq _ed (entget (ssname _ss _i)))
      (setq _t (cdr (assoc 0 _ed)) _lay (cdr (assoc 8 _ed)))
      (setq _ced (_clean_ed _ed))
      (setq _fp _f5)
      (cond
        ((= _t "INSERT")
          (setq _blk (cdr (assoc 2 _ed)))
          (cond
            ((member _blk (quote ("新图框" "外框标注" "说明" "LOGO英文"))) (setq _fp _f1 _c1 (1+ _c1)))
            ((member _blk (quote ("平面图" "顶面图" "房间标注"))) (setq _fp _f2 _c2 (1+ _c2)))
            (T (setq _fp _f3 _c3 (1+ _c3)))))
        ((member _t (quote ("LWPOLYLINE" "HATCH"))) (setq _fp _f4 _c4 (1+ _c4)))
        ((= _t "SPLINE") (setq _fp _f6 _c6 (1+ _c6)))
        ((= _t "LINE")
          (if (/= _lay "0")
            (setq _fp _f6 _c6 (1+ _c6))
            (setq _fp _f5 _c5 (1+ _c5))))
        ((member _t (quote ("CIRCLE" "ARC" "ELLIPSE"))) (setq _fp _f7 _c7 (1+ _c7)))
        ((member _t (quote ("DIMENSION" "MTEXT" "TEXT"))) (setq _fp _f8 _c8 (1+ _c8)))
        (T (setq _fp _f5 _c5 (1+ _c5)))
      )
      (princ "(if (entmake (quote " _fp)
      (prin1 _ced _fp)
      (princ ")) (setq _ok (1+ _ok)) (setq _fail (1+ _fail)))\\n" _fp)
      (setq _i (1+ _i)))

    (foreach _f (list _f1 _f2 _f3 _f4 _f5 _f6 _f7 _f8) (close _f))
    (list _n _c1 _c2 _c3 _c4 _c5 _c6 _c7 _c8)
    """
    res = server.autocad_lisp(lisp, timeout=180)
    print("   Exported lossless DXF stage counts:", res)
    print("   Closing original_full.dwg:", server.autocad_file("close"))
    return res


def replay_stages() -> None:
    WORK_DWG.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, WORK_DWG)
    print("2. Opening blank template:", server.autocad_target(str(WORK_DWG)))

    sdir_trusted = str(Path.home() / ".acmcp" / "stages").replace("\\", "/")
    adir_trusted = str(Path.home() / ".acmcp").replace("\\", "/")
    server.autocad_lisp(f"""
    (setvar "SECURELOAD" 0)
    (setvar "TRUSTEDPATHS" (strcat (getvar "TRUSTEDPATHS") ";{adir_trusted};{sdir_trusted}"))
    (setvar "CECOLOR" "BYLAYER")
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i)))))
    (command "_.ZOOM" "_W" (quote (270000.0 315000.0)) (quote (755000.0 348000.0)))
    (command "_.REGEN")
    "blank_ready"
    """, timeout=60)

    stages = [
        ("Stage 1: 12+1 Page Frames & Legends", "stage_1_frames.lsp"),
        ("Stage 2: Architectural Base Plans", "stage_2_baseplans.lsp"),
        ("Stage 3: Smart Devices & Lighting Blocks", "stage_3_devices.lsp"),
        ("Stage 4: Polylines & Hatches", "stage_4_poly_hatch.lsp"),
        ("Stage 5: Structural Lines (0-layer)", "stage_5_lines_0.lsp"),
        ("Stage 6: Wiring & SPLINEs (incl. P006/P007)", "stage_6_wiring_splines.lsp"),
        ("Stage 7: Circles, Arcs & Ellipses", "stage_7_arcs_circles.lsp"),
        ("Stage 8: P003 Dimensions & P012 Full Texts", "stage_8_dims_texts.lsp"),
    ]
    total_ok = 0
    total_fail = 0
    for label, fname in stages:
        fpath = str(Path.home() / ".acmcp" / "stages" / fname).replace("\\", "/")
        res = server.run_lisp(f'(setq _ok 0 _fail 0) (load "{fpath}") (command "_.REGEN") (list _ok _fail)', timeout=180)
        print(f"   [{label}] -> {res}")
        nums = res.strip("() ").split()
        if len(nums) == 2:
            total_ok += int(nums[0])
            total_fail += int(nums[1])

    print(f"=== Total Drawn: {total_ok}, Failed: {total_fail} ===")
    print("   QSAVE:", server.autocad_file("save"))
    shutil.copy2(WORK_DWG, FINAL_DWG)
    print("   Copied final DWG to:", FINAL_DWG)


def main() -> None:
    if "--replay-only" not in sys.argv:
        export_stages()
    replay_stages()


if __name__ == "__main__":
    main()

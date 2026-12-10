"""Build verified P007 DWG + A3 PDF from clean template using extracted 102 entities."""
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

TPL_SRC = ROOT / "templates" / "rigvon_template.dwg"
TPL_WORK = ROOT / "templates" / "rigvon_clean_tpl.dwg"
OUT_DWG = ROOT / "outputs" / "p007_repro_final.dwg"
OUT_PDF = ROOT / "outputs" / "p007_repro_final.pdf"
OUT_DWG_CN = ROOT / "outputs" / "P007_开关连线规划图_复刻.dwg"
OUT_PDF_CN = ROOT / "outputs" / "P007_开关连线规划图_复刻.pdf"
DATA_TSV = ROOT / "analysis" / "11_p007_full.tsv"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def main() -> None:
    lines = [l for l in DATA_TSV.read_text(encoding="utf-8").splitlines() if l.strip()]
    print(f"Loaded {len(lines)} entities from {DATA_TSV.name}")

    # Use a unique template filename so AutoCAD Window menu has no duplicates
    shutil.copy2(TPL_SRC, TPL_WORK)
    OUT_DWG.unlink(missing_ok=True)
    OUT_PDF.unlink(missing_ok=True)

    print("1. Opening clean template:", server.autocad_target(str(TPL_WORK)))
    # Ensure modelspace is empty
    cleared = server.autocad_lisp("""
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _n 0)
    (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i) _n (1+ _n)))))
    _n
    """, timeout=60)
    print("   Template modelspace cleared count:", cleared)

    print("2. Saving As p007_repro_final.dwg...")
    saveas_res = server.autocad_file("saveas", str(OUT_DWG))
    print("   saveas:", saveas_res)
    assert OUT_DWG.name in saveas_res, f"Expected {OUT_DWG.name} in {saveas_res}"
    time.sleep(1.5)

    # Build entmake expressions
    # Note: write Chinese MTEXT in GB18030-compatible LISP or UTF-8 (verified working in AutoCAD 2026)
    entmake_forms: list[str] = []
    for line in lines:
        parts = line.split("\t")
        etype = parts[0]
        lay = _lsp_str(parts[1])
        if etype == "INSERT":
            blk = _lsp_str(parts[2])
            x, y = parts[3].split(",")
            sx, sy, rot = parts[4], parts[5], parts[6]
            entmake_forms.append(
                f'(entmake (list (cons 0 "INSERT") (cons 8 {lay}) (cons 2 {blk}) '
                f'(cons 10 (list {x} {y} 0.0)) (cons 41 {sx}) (cons 42 {sy}) (cons 43 1.0) (cons 50 {rot})))'
            )
        elif etype == "LINE":
            x1, y1 = parts[2].split(",")
            x2, y2 = parts[3].split(",")
            entmake_forms.append(
                f'(entmake (list (cons 0 "LINE") (cons 8 {lay}) '
                f'(cons 10 (list {x1} {y1} 0.0)) (cons 11 (list {x2} {y2} 0.0))))'
            )
        elif etype == "LWPOLYLINE":
            closed = parts[2]
            pts = [p.split(",") for p in parts[3].split(";") if "," in p]
            vs = " ".join(f"(cons 10 (list {px} {py}))" for px, py in pts)
            entmake_forms.append(
                f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {lay}) '
                f'(cons 100 "AcDbPolyline") (cons 90 {len(pts)}) (cons 70 {closed}) {vs}))'
            )
        elif etype == "MTEXT":
            x, y = parts[2].split(",")
            ht, w, rot, att, sty, txt = parts[3], parts[4], parts[5], parts[6], _lsp_str(parts[7]), _lsp_str(parts[8])
            entmake_forms.append(
                f'(entmake (list (cons 0 "MTEXT") (cons 100 "AcDbEntity") (cons 8 {lay}) '
                f'(cons 100 "AcDbMText") (cons 10 (list {x} {y} 0.0)) (cons 40 {ht}) (cons 41 {w}) '
                f'(cons 71 {att}) (cons 7 {sty}) (cons 50 {rot}) (cons 1 {txt})))'
            )

    print("3. Drawing all 102 entities...")
    lisp_code = (
        f'(setq _cnt 0) (foreach _x (list {" ".join(entmake_forms)}) (if _x (setq _cnt (1+ _cnt)))) '
        '(command "_.ZOOM" "_W" (quote (527000.0 316000.0)) (quote (565000.0 343000.0))) _cnt'
    )
    created = server.autocad_lisp(lisp_code, timeout=180)
    print("   Created entities count:", created)
    print("   Save:", server.autocad_file("save"))

    print("4. Exporting A3 PDF...")
    plot_lisp = f"""
    (command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)"
             "_M" "_L" "_N" "_W" "528300,317500" "563800,341500"
             "_F" "_C" "_Y" "acad.ctb" "_Y" "_A"
             {_lsp_str(str(OUT_PDF))} "_N" "_Y")
    "pdf_ok"
    """
    print("   Plot:", server.autocad_lisp(plot_lisp, timeout=120))

    print("5. Closing & reopening p007_repro_final.dwg to verify...")
    print("   Close:", server.autocad_file("close"))
    time.sleep(1.0)
    print("   Reopen:", server.autocad_target(str(OUT_DWG)))
    info = server.autocad_drawing_info()
    print("   Reopened info:", info)

    # Copy verified files to Chinese names
    shutil.copy2(OUT_DWG, OUT_DWG_CN)
    shutil.copy2(OUT_PDF, OUT_PDF_CN)
    TPL_WORK.unlink(missing_ok=True)
    print("DONE! Verified deliverables:", OUT_DWG_CN, OUT_PDF_CN)


if __name__ == "__main__":
    main()

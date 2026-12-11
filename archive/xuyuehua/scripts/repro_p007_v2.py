"""Clean single-tab P007 reproduction preserving exact colors (DXF 62), lineweights (370), and linetypes (6)."""
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

SAMPLE_DWG = ROOT / "samples" / "江山云著3-1101（KNX智能家居施工图）.dwg"
TPL_DWG = ROOT / "templates" / "rigvon_template.dwg"
WORK_DWG = ROOT / "outputs" / "p007_v2_work.dwg"
OUT_PDF = ROOT / "outputs" / "p007_v2.pdf"
FINAL_DWG = ROOT / "outputs" / "P007_开关连线规划图_复刻.dwg"
FINAL_PDF = ROOT / "outputs" / "P007_开关连线规划图_复刻.pdf"
DATA_TSV = ROOT / "analysis" / "12_p007_with_style.tsv"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def extract_with_colors() -> list[str]:
    print("1. Opening sample drawing:", server.autocad_target(str(SAMPLE_DWG)))
    eib_info = server.autocad_lisp("""
    (setq _lay (tblsearch "LAYER" "RIGVON-布线-四芯EIB总线（70）"))
    (setq _ss (ssget "_X" (list (cons 0 "LINE") (cons 8 "RIGVON-布线-四芯EIB总线（70）"))))
    (setq _ed (if _ss (entget (ssname _ss 0)) nil))
    (list (cons "layer_col" (cdr (assoc 62 _lay))) (cons "ent_62" (cdr (assoc 62 _ed))) (cons "ent_370" (cdr (assoc 370 _ed))))
    """, timeout=60)
    print("   EIB original color info:", eib_info)

    lisp = f"""
    (command "_.ZOOM" "_W" (quote (526000.0 315000.0)) (quote (566000.0 345000.0)))
    (setq _ss (ssget "_C" (quote (528000.0 317000.0)) (quote (563500.0 341000.0))))
    (setq _f (open {_lsp_str(str(DATA_TSV))} "w") _i 0)
    (if _ss (while (< _i (sslength _ss))
      (setq _ed (entget (ssname _ss _i)))
      (setq _h (cdr (assoc 5 _ed)) _t (cdr (assoc 0 _ed)) _lay (cdr (assoc 8 _ed)))
      (setq _col (if (assoc 62 _ed) (itoa (cdr (assoc 62 _ed))) ""))
      (setq _lw (if (assoc 370 _ed) (itoa (cdr (assoc 370 _ed))) ""))
      (setq _lt (if (assoc 6 _ed) (cdr (assoc 6 _ed)) ""))
      (if (/= _h "1F56D")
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
          ((= _t "MTEXT")
            (setq _p (cdr (assoc 10 _ed))
                  _ht (cdr (assoc 40 _ed))
                  _w (if (assoc 41 _ed) (cdr (assoc 41 _ed)) 0.0)
                  _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0)
                  _att (if (assoc 71 _ed) (cdr (assoc 71 _ed)) 1)
                  _sty (if (assoc 7 _ed) (cdr (assoc 7 _ed)) "Standard")
                  _txt (cdr (assoc 1 _ed)))
            (princ (strcat "MTEXT\\t" _lay "\\t" _col "\\t" _lw "\\t" _lt "\\t"
              (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t"
              (rtos _ht 2 4) "\\t" (rtos _w 2 4) "\\t" (rtos _rot 2 6) "\\t"
              (itoa _att) "\\t" _sty "\\t" _txt "\\n") _f))
        ))
      (setq _i (1+ _i))))
    (close _f)
    "ok"
    """
    server.autocad_lisp(lisp, timeout=90)
    raw = DATA_TSV.read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")
    DATA_TSV.write_text(txt, encoding="utf-8")
    lines = [l for l in txt.splitlines() if l.strip()]
    print(f"   Extracted {len(lines)} entities with color/style.")
    # Close sample drawing cleanly
    print("   Closing sample:", server.autocad_file("close"))
    return lines


def build_from_template(lines: list[str]) -> None:
    WORK_DWG.unlink(missing_ok=True)
    OUT_PDF.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, WORK_DWG)

    print("2. Opening template copy:", server.autocad_target(str(WORK_DWG)))
    cleared = server.autocad_lisp("""
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _n 0)
    (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i) _n (1+ _n)))))
    _n
    """, timeout=60)
    print("   Cleared template modelspace:", cleared)

    entmake_forms: list[str] = []
    for line in lines:
        parts = line.split("\t")
        etype, lay, col, lw, lt = parts[0], _lsp_str(parts[1]), parts[2], parts[3], parts[4]
        extra = f" (cons 62 {col})" if col and col not in ("0", "256") else " (cons 62 256)"
        if lw:
            extra += f" (cons 370 {lw})"
        if lt:
            extra += f" (cons 6 {_lsp_str(lt)})"

        if etype == "INSERT":
            blk = _lsp_str(parts[5])
            x, y = parts[6].split(",")
            sx, sy, rot = parts[7], parts[8], parts[9]
            entmake_forms.append(
                f'(entmake (list (cons 0 "INSERT") (cons 8 {lay}){extra} (cons 2 {blk}) '
                f'(cons 10 (list {x} {y} 0.0)) (cons 41 {sx}) (cons 42 {sy}) (cons 43 1.0) (cons 50 {rot})))'
            )
        elif etype == "LINE":
            x1, y1 = parts[5].split(",")
            x2, y2 = parts[6].split(",")
            entmake_forms.append(
                f'(entmake (list (cons 0 "LINE") (cons 8 {lay}){extra} '
                f'(cons 10 (list {x1} {y1} 0.0)) (cons 11 (list {x2} {y2} 0.0))))'
            )
        elif etype == "LWPOLYLINE":
            closed = parts[5]
            pts = [p.split(",") for p in parts[6].split(";") if "," in p]
            vs = " ".join(f"(cons 10 (list {px} {py}))" for px, py in pts)
            entmake_forms.append(
                f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {lay}){extra} '
                f'(cons 100 "AcDbPolyline") (cons 90 {len(pts)}) (cons 70 {closed}) {vs}))'
            )
        elif etype == "MTEXT":
            x, y = parts[5].split(",")
            ht, w, rot, att, sty, txt = parts[6], parts[7], parts[8], parts[9], _lsp_str(parts[10]), _lsp_str(parts[11])
            entmake_forms.append(
                f'(entmake (list (cons 0 "MTEXT") (cons 100 "AcDbEntity") (cons 8 {lay}){extra} '
                f'(cons 100 "AcDbMText") (cons 10 (list {x} {y} 0.0)) (cons 40 {ht}) (cons 41 {w}) '
                f'(cons 71 {att}) (cons 7 {sty}) (cons 50 {rot}) (cons 1 {txt})))'
            )

    print("3. Drawing 102 entities with exact colors & styles...")
    lisp_code = (
        f'(setq _cnt 0) (foreach _x (list {" ".join(entmake_forms)}) (if _x (setq _cnt (1+ _cnt)))) '
        '(command "_.ZOOM" "_W" (quote (527000.0 316000.0)) (quote (565000.0 343000.0))) _cnt'
    )
    created = server.autocad_lisp(lisp_code, timeout=180)
    print("   Created entities count:", created)
    print("   QSAVE:", server.autocad_file("save"))

    print("4. Exporting A3 PDF...")
    plot_lisp = f"""
    (command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)"
             "_M" "_L" "_N" "_W" "528300,317500" "563800,341500"
             "_F" "_C" "_Y" "acad.ctb" "_Y" "_A"
             {_lsp_str(str(OUT_PDF))} "_N" "_Y")
    "pdf_ok"
    """
    print("   Plot:", server.autocad_lisp(plot_lisp, timeout=120))

    print("5. Closing & reopening to verify...")
    print("   Close:", server.autocad_file("close"))
    time.sleep(1.0)
    print("   Reopen:", server.autocad_target(str(WORK_DWG)))
    print("   Reopened info:", server.autocad_drawing_info())

    shutil.copy2(WORK_DWG, FINAL_DWG)
    shutil.copy2(OUT_PDF, FINAL_PDF)
    print("ALL DONE:", FINAL_DWG, FINAL_PDF)


def main() -> None:
    if "--from-tsv" in sys.argv:
        lines = [l for l in DATA_TSV.read_text(encoding="utf-8").splitlines() if l.strip()]
    else:
        lines = extract_with_colors()
    build_from_template(lines)


if __name__ == "__main__":
    main()

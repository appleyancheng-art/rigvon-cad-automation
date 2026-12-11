"""Extract P007 entities, build clean template, reproduce P007 DWG + A3 PDF, and verify."""
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

SAMPLE_DWG = str(ROOT / "samples" / "江山云著3-1101（KNX智能家居施工图）.dwg")
TEMPLATE_DWG = str(ROOT / "templates" / "rigvon_template.dwg")
OUT_DWG_ASCII = str(ROOT / "outputs" / "p007_repro.dwg")
OUT_PDF_ASCII = str(ROOT / "outputs" / "p007_repro.pdf")
OUT_DWG_CN = str(ROOT / "outputs" / "P007_开关连线规划图_复刻.dwg")
OUT_PDF_CN = str(ROOT / "outputs" / "P007_开关连线规划图_复刻.pdf")
DATA_TSV = str(ROOT / "analysis" / "11_p007_full.tsv")

(ROOT / "templates").mkdir(exist_ok=True)
(ROOT / "outputs").mkdir(exist_ok=True)


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def extract_p007_full() -> list[str]:
    print("1. Ensuring sample drawing is active...")
    server.autocad_target(SAMPLE_DWG)

    lisp = f"""
    (command "_.ZOOM" "_W" (quote (526000.0 315000.0)) (quote (566000.0 345000.0)))
    (setq _ss (ssget "_C" (quote (528000.0 317000.0)) (quote (563500.0 341000.0))))
    (setq _f (open {_lsp_str(DATA_TSV)} "w") _i 0)
    (if _ss (while (< _i (sslength _ss))
      (setq _ed (entget (ssname _ss _i)))
      (setq _h (cdr (assoc 5 _ed)) _t (cdr (assoc 0 _ed)) _lay (cdr (assoc 8 _ed)))
      (if (/= _h "1F56D")
        (cond
          ((= _t "INSERT")
            (setq _p (cdr (assoc 10 _ed)))
            (princ (strcat "INSERT\\t" _lay "\\t" (cdr (assoc 2 _ed)) "\\t"
              (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t"
              (rtos (cdr (assoc 41 _ed)) 2 6) "\\t"
              (rtos (cdr (assoc 42 _ed)) 2 6) "\\t"
              (rtos (cdr (assoc 50 _ed)) 2 6) "\\n") _f))
          ((= _t "LINE")
            (setq _p1 (cdr (assoc 10 _ed)) _p2 (cdr (assoc 11 _ed)))
            (princ (strcat "LINE\\t" _lay "\\t"
              (rtos (car _p1) 2 4) "," (rtos (cadr _p1) 2 4) "\\t"
              (rtos (car _p2) 2 4) "," (rtos (cadr _p2) 2 4) "\\n") _f))
          ((= _t "LWPOLYLINE")
            (setq _pts "" _closed (if (= (logand (cdr (assoc 70 _ed)) 1) 1) "1" "0"))
            (foreach _g _ed (if (= (car _g) 10)
              (setq _pts (strcat _pts (if (= _pts "") "" ";") (rtos (cadr _g) 2 4) "," (rtos (caddr _g) 2 4)))))
            (princ (strcat "LWPOLYLINE\\t" _lay "\\t" _closed "\\t" _pts "\\n") _f))
          ((= _t "MTEXT")
            (setq _p (cdr (assoc 10 _ed))
                  _ht (cdr (assoc 40 _ed))
                  _w (if (assoc 41 _ed) (cdr (assoc 41 _ed)) 0.0)
                  _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0)
                  _att (if (assoc 71 _ed) (cdr (assoc 71 _ed)) 1)
                  _sty (if (assoc 7 _ed) (cdr (assoc 7 _ed)) "Standard")
                  _txt (cdr (assoc 1 _ed)))
            (princ (strcat "MTEXT\\t" _lay "\\t"
              (rtos (car _p) 2 4) "," (rtos (cadr _p) 2 4) "\\t"
              (rtos _ht 2 4) "\\t" (rtos _w 2 4) "\\t" (rtos _rot 2 6) "\\t"
              (itoa _att) "\\t" _sty "\\t" _txt "\\n") _f))
        ))
      (setq _i (1+ _i))))
    (close _f)
    "ok"
    """
    server.autocad_lisp(lisp, timeout=90)
    raw = Path(DATA_TSV).read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")
    Path(DATA_TSV).write_text(txt, encoding="utf-8")
    lines = [l for l in txt.splitlines() if l.strip()]
    print(f"   Extracted {len(lines)} entities from P007.")
    return lines


def create_clean_template() -> None:
    print("2. Creating clean rigvon_template.dwg...")
    Path(TEMPLATE_DWG).unlink(missing_ok=True)
    res = server.autocad_file("saveas", TEMPLATE_DWG)
    print("   saveas:", res)
    dwg = server.autocad_lisp('(getvar "DWGNAME")').strip('"')
    assert dwg == "rigvon_template.dwg", f"Expected rigvon_template.dwg, got {dwg}"

    cleared = server.autocad_lisp("""
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (setq _n 0)
    (if _ss (progn
      (setq _i 0)
      (while (< _i (sslength _ss))
        (entdel (ssname _ss _i))
        (setq _i (1+ _i) _n (1+ _n)))))
    _n
    """, timeout=120)
    print(f"   Cleared {cleared} entities from template modelspace.")
    print("   save:", server.autocad_file("save"))


def build_p007_from_template(lines: list[str]) -> None:
    print("3. Reproducing P007 from clean template into p007_repro.dwg...")
    Path(OUT_DWG_ASCII).unlink(missing_ok=True)
    Path(OUT_PDF_ASCII).unlink(missing_ok=True)
    res = server.autocad_file("saveas", OUT_DWG_ASCII)
    print("   saveas:", res)
    dwg = server.autocad_lisp('(getvar "DWGNAME")').strip('"')
    assert dwg == "p007_repro.dwg", f"Expected p007_repro.dwg, got {dwg}"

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

    lisp_code = (
        f'(setq _cnt 0) (foreach _x (list {" ".join(entmake_forms)}) (if _x (setq _cnt (1+ _cnt)))) '
        '(command "_.ZOOM" "_W" (quote (527000.0 316000.0)) (quote (565000.0 343000.0))) _cnt'
    )
    created = server.autocad_lisp(lisp_code, timeout=180)
    print(f"   Created {created} entities in p007_repro.dwg.")
    print("   Save:", server.autocad_file("save"))

    print("4. Exporting A3 PDF via DWG To PDF.pc3...")
    plot_lisp = f"""
    (command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)"
             "_M" "_L" "_N" "_W" "528300,317500" "563800,341500"
             "_F" "_C" "_Y" "acad.ctb" "_Y" "_A"
             {_lsp_str(OUT_PDF_ASCII)} "_N" "_Y")
    "pdf_ok"
    """
    print("   Plot:", server.autocad_lisp(plot_lisp, timeout=120))

    print("5. Closing & reopening p007_repro.dwg to verify editability...")
    print("   Close:", server.autocad_file("close"))
    time.sleep(1.0)
    print("   Reopen:", server.autocad_target(OUT_DWG_ASCII))
    info = server.autocad_drawing_info()
    print("   Reopened info:", info)

    shutil.copy2(OUT_DWG_ASCII, OUT_DWG_CN)
    shutil.copy2(OUT_PDF_ASCII, OUT_PDF_CN)
    print(f"   Deliverables copied to:\n   - {OUT_DWG_CN}\n   - {OUT_PDF_CN}")


def main() -> None:
    lines = extract_p007_full()
    create_clean_template()
    build_p007_from_template(lines)


if __name__ == "__main__":
    main()

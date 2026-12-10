"""Live stage-by-stage visual reproduction of all 13 pages in AutoCAD 2026."""
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"  # Keep AutoCAD visible in front during live drawing
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

TPL_DWG = ROOT / "templates" / "rigvon_template.dwg"
WORK_DWG = ROOT / "outputs" / "full_live_repro.dwg"
FINAL_DWG = ROOT / "outputs" / "江山云著3-1101_全套复刻.dwg"
DATA_TSV = ROOT / "analysis" / "full_original_entities.tsv"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def to_entmake(line: str) -> str | None:
    parts = line.split("\t")
    etype = parts[0]
    if etype in ("SPLINE", "ELLIPSE", "DIMENSION", "HATCH"):
        return None
    lay = _lsp_str(parts[1])
    col, lw, lt = parts[2], parts[3], parts[4]
    extra = f" (cons 62 {col})" if col and col not in ("0", "256") else " (cons 62 256)"
    if lw:
        extra += f" (cons 370 {lw})"
    if lt:
        extra += f" (cons 6 {_lsp_str(lt)})"

    if etype == "INSERT":
        blk = _lsp_str(parts[5])
        x, y = parts[6].split(",")
        sx, sy, rot = parts[7], parts[8], parts[9]
        return (
            f'(entmake (list (cons 0 "INSERT") (cons 8 {lay}){extra} (cons 2 {blk}) '
            f'(cons 10 (list {x} {y} 0.0)) (cons 41 {sx}) (cons 42 {sy}) (cons 43 1.0) (cons 50 {rot})))'
        )
    if etype == "LINE":
        x1, y1 = parts[5].split(",")
        x2, y2 = parts[6].split(",")
        return (
            f'(entmake (list (cons 0 "LINE") (cons 8 {lay}){extra} '
            f'(cons 10 (list {x1} {y1} 0.0)) (cons 11 (list {x2} {y2} 0.0))))'
        )
    if etype == "LWPOLYLINE":
        closed = parts[5]
        pts = [p.split(",") for p in parts[6].split(";") if "," in p]
        if not pts:
            return None
        vs = " ".join(f"(cons 10 (list {px} {py}))" for px, py in pts)
        return (
            f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {lay}){extra} '
            f'(cons 100 "AcDbPolyline") (cons 90 {len(pts)}) (cons 70 {closed}) {vs}))'
        )
    if etype == "CIRCLE":
        x, y = parts[5].split(",")
        r = parts[6]
        return f'(entmake (list (cons 0 "CIRCLE") (cons 8 {lay}){extra} (cons 10 (list {x} {y} 0.0)) (cons 40 {r})))'
    if etype == "ARC":
        x, y = parts[5].split(",")
        r, a1, a2 = parts[6], parts[7], parts[8]
        return (
            f'(entmake (list (cons 0 "ARC") (cons 8 {lay}){extra} '
            f'(cons 10 (list {x} {y} 0.0)) (cons 40 {r}) (cons 50 {a1}) (cons 51 {a2})))'
        )
    if etype == "MTEXT":
        x, y = parts[5].split(",")
        ht, w, rot, att, sty, txt = parts[6], parts[7], parts[8], parts[9], _lsp_str(parts[10]), _lsp_str(parts[11])
        return (
            f'(entmake (list (cons 0 "MTEXT") (cons 100 "AcDbEntity") (cons 8 {lay}){extra} '
            f'(cons 100 "AcDbMText") (cons 10 (list {x} {y} 0.0)) (cons 40 {ht}) (cons 41 {w}) '
            f'(cons 71 {att}) (cons 7 {sty}) (cons 50 {rot}) (cons 1 {txt})))'
        )
    if etype == "TEXT":
        x, y = parts[5].split(",")
        ht, rot, sty, txt = parts[6], parts[8], _lsp_str(parts[10]), _lsp_str(parts[11])
        return (
            f'(entmake (list (cons 0 "TEXT") (cons 8 {lay}){extra} '
            f'(cons 10 (list {x} {y} 0.0)) (cons 40 {ht}) (cons 7 {sty}) (cons 50 {rot}) (cons 1 {txt})))'
        )
    return None


def send_batch(label: str, forms: list[str], regen: bool = True) -> int:
    if not forms:
        return 0
    chunk_size = 250
    total = 0
    for idx in range(0, len(forms), chunk_size):
        chunk = forms[idx:idx + chunk_size]
        regen_cmd = '(command "_.REGEN")' if regen else ''
        code = f'(setq _c 0) (foreach _x (list {" ".join(chunk)}) (if _x (setq _c (1+ _c)))) {regen_cmd} _c'
        res = server.run_lisp(code, timeout=120)
        try:
            total += int(res.strip())
        except ValueError:
            print(f"   [{label}] warning:", res)
    print(f"   [{label}] drawn: {total}/{len(forms)}")
    return total


def main() -> None:
    raw_lines = [l for l in DATA_TSV.read_text(encoding="utf-8").splitlines() if l.strip()]

    # Close original_ro.dwg if open, then open clean work copy
    try:
        server.autocad_file("close")
    except Exception:
        pass
    time.sleep(1.0)

    WORK_DWG.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, WORK_DWG)
    print("Opening blank canvas:", server.autocad_target(str(WORK_DWG)))

    # Clear template and zoom to full 13-page extent
    server.run_lisp("""
    (setvar "CECOLOR" "BYLAYER")
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i)))))
    (command "_.ZOOM" "_W" (quote (270000.0 315000.0)) (quote (755000.0 348000.0)))
    (command "_.REGEN")
    "canvas_ready"
    """, timeout=60)
    print("Blank canvas ready & zoomed to 13-page view!")

    # Categorize entities into visual stages
    frames, baseplans, devices, wires, polylines, lines_0, arcs_circles, texts = [], [], [], [], [], [], [], []
    for l in raw_lines:
        form = to_entmake(l)
        if not form:
            continue
        p = l.split("\t")
        et, lay = p[0], p[1]
        if et == "INSERT":
            blk = p[5]
            if blk in ("新图框", "外框标注", "说明", "LOGO英文"):
                frames.append(form)
            elif blk in ("平面图", "顶面图", "房间标注"):
                baseplans.append(form)
            else:
                devices.append(form)
        elif et == "LWPOLYLINE":
            polylines.append(form)
        elif et == "LINE":
            if "布线" in lay or "RIGVON-" in lay:
                wires.append(form)
            else:
                lines_0.append(form)
        elif et in ("CIRCLE", "ARC"):
            arcs_circles.append(form)
        elif et in ("MTEXT", "TEXT"):
            texts.append(form)

    print("=== Live Stage-by-Stage Drawing Started ===")
    send_batch("Stage 1: 12+1 Page Frames & Legends", frames)
    send_batch("Stage 2: Architectural Base Plans", baseplans)
    send_batch("Stage 3: Smart Devices & Lighting Blocks", devices)
    send_batch("Stage 4: Polylines & Distribution Boxes", polylines)
    send_batch("Stage 5: Structural & Detail Lines (0-layer)", lines_0)
    send_batch("Stage 6: EIB / DALI / Power / Network Wiring", wires)
    send_batch("Stage 7: Circles & Arcs", arcs_circles)
    send_batch("Stage 8: Chinese Labels, Circuits & Specs", texts)

    print("Saving full reproduced DWG...")
    print("QSAVE:", server.autocad_file("save"))
    shutil.copy2(WORK_DWG, FINAL_DWG)
    print("DONE! Saved to:", FINAL_DWG)


if __name__ == "__main__":
    main()

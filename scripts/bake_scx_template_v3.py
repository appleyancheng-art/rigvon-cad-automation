"""Prepare a 49-block, nine-linetype generation. Defaults to offline inspection.

Only --stage opens isolated scratch drawings. Review the resulting PDF, PNG
and measurements before a separate --promote. Never SAVEAS to the master.
"""
from __future__ import annotations

import argparse
import contextlib
from datetime import date
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "engine"), str(ROOT / "autocad-mac-mcp")]
from scx_custom_symbols import build_all_custom_blocks_lisp  # noqa: E402
from scx_delivery import confirm_plot_target  # noqa: E402
from scx_template import (  # noqa: E402
    ALL_49_BLOCKS, DWG, JOURNAL, LIN, LINES, LOGO, META, PNG, atomic_write,
    definitions, digest, dimensions, read_catalog, validate_catalog, temporary_lisp,
)

ARTIFACTS = (DWG, PNG, META)  # catalog is the generation marker and goes last
BOARD = "catalog.pdf"

# Recommended scales & exact visual trim body (xmin, ymin, xmax, ymax) overrides where tabs/collars protrude
BLOCK_HINTS = {
    "SCX_SMART_BOX":          {"plan_sx": 0.88, "legend_sx": 1.05, "trim_body": [-490.7, -215.0, 490.7, 200.0]},
    "SCX_POWER_BOX":          {"plan_sx": 0.95, "legend_sx": 1.65, "trim_body": [-300.0, -131.4, 300.0, 122.3]},
    "SCX_WEAK_BOX":           {"plan_sx": 0.88, "legend_sx": 1.65, "trim_body": [-300.0, -131.4, 300.0, 131.4]},
    # The visible 8 mm outline extends 4 mm past the installation face.
    "SCX_IPAD_WALL":          {"trim_body": [-160.0, -115.0, 160.0, 115.0]},
    "SCX_AC_HATCH":           {"plan_sx": 0.95, "legend_sx": 1.65, "trim_body": [-196.0, -196.0, 196.0, 196.0]},
    "SCX_KNX_PANEL":          {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_KNX_PANEL_1":        {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_KNX_PANEL_2":        {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_KNX_PANEL_3":        {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_KNX_PANEL_4":        {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_KNX_PANEL_6":        {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_KNX_PANEL_8":        {"plan_sx": 2.00, "legend_sx": 3.80, "trim_body": [-60.0, -60.0, 60.0, 60.0]},
    "SCX_PRESENCE_SENSOR":    {"plan_sx": 0.95, "legend_sx": 1.45, "trim_body": [-150.1, -150.1, 150.1, 150.1]},
    "SCX_OPEN_CURTAIN_MOTOR": {"plan_sx": 1.05, "legend_sx": 2.00, "trim_body": [-240.0, -24.0, 238.0, 24.0]},
    "SCX_ROLLER_MOTOR":       {"plan_sx": 1.05, "legend_sx": 2.00, "trim_body": [-245.0, -24.0, 232.0, 24.0]},
    "SCX_CURTAIN_MOTOR":      {"plan_sx": 1.05, "legend_sx": 2.00, "trim_body": [-246.8, -24.0, 246.8, 24.0]},
    "SCX_SPOT_75":            {"plan_sx": 1.00, "legend_sx": 2.40},
    "SCX_SPOT_55":            {"plan_sx": 1.00, "legend_sx": 2.60},
    "SCX_MAG_GRILLE":         {"plan_sx": 1.00, "legend_sx": 1.25},
    "SCX_CHANDELIER":         {"plan_sx": 1.00, "legend_sx": 1.05},
    "SCX_LED_START_DOT":      {"plan_sx": 1.00, "legend_sx": 1.00},
    "SCX_CABINET_3ROW":       {"p001_sx": 21.083916},
    "SCX_MOD_2P_VIGI":        {"p001_sx": 21.083916, "p002_sx": 20.4},
    "SCX_MOD_MEANWELL_24V":   {"p001_sx": 21.083916},
    "SCX_MOD_HDL_KNX_PSU":    {"p001_sx": 21.083916},
    "SCX_MOD_HDL_DALI":       {"p001_sx": 21.083916},
    "SCX_MOD_ABB_DALI":       {"p001_sx": 21.083916},
    "SCX_MOD_HDL_GWASC":      {"p001_sx": 21.083916},
    "SCX_MOD_ZHONGHONG_VRF":  {"p001_sx": 21.083916},
    "SCX_MOD_HUIFENG_K19":    {"p001_sx": 21.083916},
    "SCX_MOD_THINKA":         {"p001_sx": 21.083916},
    "SCX_MOD_YCZNWL_GW":      {"p001_sx": 21.083916},
    "SCX_MOD_DR_RELAY":       {"p001_sx": 21.083916, "p002_sx": 16.0},
    "SCX_MOD_BREAKER_MAIN":   {"p002_sx": 1.0},
}


def guarded_custom_blocks():
    """Do not let an existing block definition hide a failed replacement."""
    forms = build_all_custom_blocks_lisp(inherit_dot=True).splitlines()
    if not forms or any(not form.startswith("(entmake ") for form in forms):
        raise ValueError("G03 expected one entmake per custom block construction line")
    return "\n".join(f"(if (null {form}) (exit))" for form in forms) + '\n"blocks_loaded"\n'


def bake_code(lin_file, blocks_file):
    lin_s, cblk_s = map(lisp_path, (lin_file, blocks_file))
    names = " ".join(f'"{name}"' for name in LINES)
    return f"""
    (setvar "CMDECHO" 0)
    (setvar "OSMODE" 0)
    (setvar "EXPERT" 5)
    (setq _ss (ssget "_X" '((410 . "Model")))) (if _ss (command "_.ERASE" _ss ""))
    (foreach _st '("Standard" "cable_text" "CHN" "111" "_TEL_DIM" "思源黑体" "黑体" "宋体" "Arial")
      (if (tblsearch "STYLE" _st)
        (progn
          (setq _se (entget (tblobjname "STYLE" _st)))
          (setq _se (subst (cons 3 "Arial Unicode MS") (assoc 3 _se) _se))
          (if (assoc 4 _se) (setq _se (subst (cons 4 "") (assoc 4 _se) _se)))
          (entmod _se))))
    (foreach _lt '({names})
      (command "_.-LINETYPE" "_L" _lt "{lin_s}" ""))
    (setq _custom_ok (equal (load "{cblk_s}" nil) "blocks_loaded"))
    (foreach _ly '(("SCX-图框" 7 "Continuous")
                   ("SCX-图例与文字" 7 "Continuous")
                   ("SCX-设备-智能点位" 7 "Continuous")
                   ("SCX-布线-KNX通讯线" 100 "KNX_LINE")
                   ("SCX-布线-DALI通讯线" 170 "RVVSP2X1_5_LONG")
                   ("SCX-布线-两芯护套线" 7 "Continuous")
                   ("SCX-布线-窗帘控制线" 4 "Continuous")
                   ("SCX-布线-照明电源2.5" 30 "Continuous")
                   ("SCX-布线-照明电源1.5" 30 "BV2X1.5_LINE")
                   ("SCX-布线-灯带回路线" 140 "Continuous")
                   ("SCX-灯带-吊顶与木作" 1 "LED_LINE")
                   ("SCX-标注-灯具定位" 220 "Continuous")
                   ("SCX-底图-灰阶" 8 "Continuous"))
      (if (not (tblsearch "LAYER" (car _ly)))
        (command "_.-LAYER" "_M" (car _ly) "_C" (itoa (cadr _ly)) (car _ly) "_LT" (caddr _ly) (car _ly) "")))
    (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" "")
    (command "_.-LAYER" "_C" "220" "SCX-标注-灯具定位" "")
    (setvar "LWDEFAULT" 9)
    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    (if _custom_ok (strcat "bake_ok|TILEMODE=" (itoa (getvar "TILEMODE"))) "BLOCK_LOAD_FAILED")
    """


def board_forms(measured):
    cat_blocks = [b for b in ALL_49_BLOCKS if b not in ("SCX_FRAME_A3", "SCX_KNX_PANEL")]
    forms = [
        '(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "SCX-图框") \'(62 . 7) \'(100 . "AcDbPolyline") \'(90 . 4) \'(70 . 1) (list 10 0.0 0.0) (list 10 27181.9 0.0) (list 10 27181.9 19221.5) (list 10 0.0 19221.5)))',
        '(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") \'(62 . 7) \'(100 . "AcDbMText") (list 10 13590.0 18550.0 0.0) (cons 40 360.0) \'(41 . 0.0) \'(71 . 5) \'(72 . 5) \'(7 . "Standard") (cons 1 "{\\\\fArial Unicode MS|b1|i0|c134|p0;睿光智能 沈晨笑标准版 v3.3.4 — 49 标准图块（含方形面板与ABB/HDL/中虹/惠风K19/Thinka）与 9 种线型图鉴}") \'(50 . 0.0)))',
    ]
    cols, cell_w, cell_h = 10, 2560.0, 2520.0
    x0, y0 = 1750.0, 16500.0
    for idx, bn in enumerate(cat_blocks):
        r, c = divmod(idx, cols)
        cx = x0 + c * cell_w
        cy = y0 - r * cell_h
        info = measured[bn]
        bw, bh = info["width"], info["height"]
        sc = min(1620.0 / bw, 1180.0 / bh)
        forms.append(
            f'(entmake (list \'(0 . "INSERT") \'(100 . "AcDbEntity") \'(8 . "SCX-设备-智能点位") '
            f'(cons 62 {140 if bn == "SCX_LED_START_DOT" else 256}) (cons 2 "{bn}") (list 10 {cx:.2f} {cy:.2f} 0.0) (cons 41 {sc:.4f}) (cons 42 {sc:.4f}) (cons 43 {sc:.4f}) \'(50 . 0.0)))'
        )
        # At 135 mm the sensor and curtain motor IDs ran together in the A3
        # plot. Keep a common type size with clearance between adjacent cells.
        forms.append(
            f'(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") \'(62 . 7) '
            f'\'(100 . "AcDbMText") (list 10 {cx:.2f} {cy - 920.0:.2f} 0.0) (cons 40 115.0) \'(41 . 0.0) '
            f'\'(71 . 5) \'(72 . 5) \'(7 . "Standard") (cons 1 "{bn}") \'(50 . 0.0)))'
        )
    # Bottom strip: all 9 custom linetypes
    lt_specs = [
        ("KNX_LINE", 100, 1.0, "KNX_LINE (P003 KNX总线 lts=1.0)"),
        ("RVVSP2X1_5_LONG", 170, 0.20, "RVVSP2X1_5_LONG (P003=0.20)"),
        ("RVVP2X0_75_LONG", 170, 0.10, "RVVP2X0_75_LONG (P005=0.10)"),
        ("BV2X1.5_LINE", 30, 1.0, "BV2X1.5_LINE (P005 照明1.5 lts=1.0)"),
        ("BVR2X4_LINE", 1, 1.6, "BVR2X4_LINE (P004 主进线 lts=1.6)"),
        ("CAT6_LINE", 4, .85, "CAT6_LINE (P003 lts=0.85)"),
        ("CAT6_LINE", 150, 1.6, "CAT6_LINE (P009 lts=1.6)"),
        ("LED_LINE", 1, 1.2, "LED_LINE (P006/P007 灯带 lts=1.2)"),
        ("RVV2X1.5_LINE", 140, 1.2, "RVV2X1.5_LINE (RVV2*1.5)"),
        ("EIB", 100, 0.3, "EIB (传统文字EIB线型)"),
    ]
    for i_lt, (lt, col, lts, desc) in enumerate(lt_specs):
        col_i = i_lt // 5
        row_i = i_lt % 5
        lx1 = 1200.0 + col_i * 13200.0
        lx2 = lx1 + 5200.0
        ly = 3750.0 - row_i * 690.0
        cw = 0.0 if lt == "LED_LINE" else 28.0
        cw_s = f" (cons 43 {cw:.1f})" if cw > 0 else ""
        forms.append(
            f'(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") '
            f'(cons 6 "{lt}") (cons 62 {col}) (cons 48 {lts:.3f}) \'(100 . "AcDbPolyline") \'(90 . 2) \'(70 . 0){cw_s} '
            f'(list 10 {lx1:.1f} {ly:.1f}) (list 10 {lx2:.1f} {ly:.1f})))'
        )
        forms.append(
            f'(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") \'(62 . 7) '
            f'\'(100 . "AcDbMText") (list 10 {lx2 + 350.0:.1f} {ly:.1f} 0.0) (cons 40 190.0) \'(41 . 0.0) '
            f'\'(71 . 4) \'(72 . 5) \'(7 . "Standard") (cons 1 "{desc}") \'(50 . 0.0)))'
        )

    return forms


def lisp_path(path):
    s = str(path.resolve())
    if any(ch in s for ch in ('"', '\\', '\n', '\r')):
        raise ValueError("G03 unsupported character in staging path")
    return s


def verify_code():
    blocks = " ".join(f'"{name}"' for name in ALL_49_BLOCKS)
    lines = " ".join(f'"{name}"' for name in LINES)
    return f"""
    (if (and (= (getvar "TILEMODE") 1) (not (ssget "_X" '((410 . "Model"))))
             (not (member nil (mapcar '(lambda (n) (tblsearch "BLOCK" n)) '({blocks}))))
             (not (member nil (mapcar '(lambda (n) (tblsearch "LTYPE" n)) '({lines})))))
        "EMPTY_49_9" "INVALID_MASTER")
    """


def measurement_code(name):
    # Native extents include HATCH, arcs, text and nested inserts that a DXF
    # vertex walk misses. Mac 2026 raised an ARX exception when several
    # REGEN / ZOOM / entdel cycles ran in a single mapcar. Yield to CAD after
    # each block, keeping the same isolated drawing and session lease.
    if name not in ALL_49_BLOCKS:
        raise ValueError("G03 unknown measurement block")
    return f"""
    (setvar "OSMODE" 0) (setvar "DIMZIN" 0)
    (defun _measure (n / p e kind count hatch ok mn mx)
      (setq e (entnext (tblobjname "BLOCK" n)) count 0 hatch 0)
      (while (and e (/= (setq kind (cdr (assoc 0 (entget e)))) "ENDBLK"))
        (setq count (1+ count))
        (if (= kind "HATCH") (setq hatch (1+ hatch)))
        (setq e (entnext e)))
      (setq ok (and (> count 0)
                    (or (/= n "{LOGO}") (and (= count 6) (= hatch 6)))
                    (not (ssget "_X" '((410 . "Model"))))
                    (entmake (list '(0 . "INSERT") (cons 2 n) '(10 0.0 0.0 0.0)))))
      (if ok
        (progn
          (setq p (entlast))
          (command "_.REGEN") (command "_.ZOOM" "_E")
          (setq mn (getvar "EXTMIN") mx (getvar "EXTMAX"))
          (entdel p)
          (list n (rtos (car mn) 2 2) (rtos (cadr mn) 2 2)
                  (rtos (car mx) 2 2) (rtos (cadr mx) 2 2)))
        (list n "INVALID")))
    (list (_measure "{name}"))
    """


def measured_blocks(receipt, previous, *, expected=ALL_49_BLOCKS):
    # Anchor the full response. A truncated last row or an extra entry fails.
    row = re.compile(r'\("([A-Z0-9_]+)"\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)"\)')
    payload = receipt.strip()
    if not (payload.startswith("((") and payload.endswith("))")):
        raise ValueError("G03 incomplete block receipt")
    payload = payload[1:-1]
    matches = row.findall(payload)
    if row.sub("", payload).strip() or [m[0] for m in matches] != list(expected):
        raise ValueError("G03 incomplete, duplicate or unexpected block receipt")
    result = {}
    for name, *raw in matches:
        box = list(map(float, raw))
        width, height = dimensions(name, box)
        info = dict(BLOCK_HINTS.get(name, {}))
        info.update(anchor="bl" if name == "SCX_FRAME_A3" else "center",
                    local_bbox=box, width=width, height=height,
                    source_block=previous.get(name, {}).get("source_block", "custom_scx_v3"))
        if name != "SCX_FRAME_A3":
            info.setdefault("trim_body", box)
        result[name] = info
    return result


def measure_all(server, probe, previous):
    blocks = {}
    for index, name in enumerate(ALL_49_BLOCKS, 1):
        print(f"G03 measuring {index}/{len(ALL_49_BLOCKS)} {name}", flush=True)
        receipt = server.run_lisp(measurement_code(name), timeout=90, expected_path=probe)
        try:
            blocks.update(measured_blocks(receipt, previous, expected=[name]))
        except ValueError as exc:
            raise ValueError(f"G03 invalid measurement for {name}: {exc}") from exc
    return blocks


def checked(server, path, code, expected, timeout=180):
    value = server.run_lisp(code, timeout=timeout, expected_path=path)
    if value.strip().strip('"') != expected:
        raise RuntimeError(f"G03 expected {expected}, got {value[:120]!r}")


@contextlib.contextmanager
def opened(server, path):
    if server.is_doc_open(path):
        raise RuntimeError("G03 scratch drawing already open")
    previous = server.TARGET.read_bytes() if server.TARGET.exists() else None
    try:
        server.autocad_target(str(path))
        yield
        if not server.is_doc_open(path):
            raise RuntimeError("G03 lost track of scratch drawing")
        server.ensure(str(path))
        server.autocad_file("close", str(path))
        if server.is_doc_open(path):
            raise RuntimeError(f"G03 scratch drawing still open. Retained {path}")
    finally:
        # An exception in the body intentionally leaves the scratch tab open.
        if previous is None:
            server.TARGET.unlink(missing_ok=True)
        else:
            server.TARGET.write_bytes(previous)


def render_board(pdf, png=None):
    with pymupdf.open(pdf) as doc:
        if not doc.is_pdf or doc.is_repaired or doc.page_count != 1:
            raise ValueError("G03 invalid or repaired catalog PDF")
        page = doc[0]
        w, h = page.rect.width * 25.4 / 72, page.rect.height * 25.4 / 72
        if abs(w-420) > 2 or abs(h-297) > 2 or not page.get_contents():
            raise ValueError("G03 missing or non-landscape A3 catalog")
        pix = page.get_pixmap(dpi=200)
        if pix.is_unicolor:
            raise ValueError("G03 blank catalog PDF")
        if png is not None:
            pix.save(str(png))
        return pix.digest


def draw_catalog(server, work, measured, stage):
    forms = board_forms(measured)
    with temporary_lisp("board") as code:
        # Count successful entmake calls rather than trusting a trailing message.
        code.write_text("(setq _n 0)\n" + "\n".join(
            f"(if {form} (setq _n (1+ _n)))" for form in forms
        ) + '\n(command "_.REGEN")\n_n\n', encoding="utf-8")
        pdf = stage / BOARD
        checked(server, work, f'(load "{lisp_path(code)}") _n', str(len(forms)))
    checked(server, work,
            '(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" '
            '"ISO full bleed A3 (420.00 x 297.00 MM)" "_M" "_L" "_N" "_W" '
            '"0,0" "27181.9,19221.5" "_F" "_C" "_Y" "acad.ctb" "_Y" "_A" '
            f'"{lisp_path(pdf)}" "_N" "_Y") "plotted"', "plotted")
    render_board(pdf, stage / PNG)


def snapshot(root):
    return {p: digest(root / p) for p in (*ARTIFACTS, LIN)}


def stage_generation(root, stage, server):
    old = read_catalog(root)
    before = snapshot(root)
    definitions((root / LIN).read_text(encoding="utf-8"))
    stage.mkdir(parents=True, exist_ok=False)
    for item in ARTIFACTS:
        (stage / item).parent.mkdir(parents=True, exist_ok=True)
    # Keep failed scratch drawings for manual recovery. Never delete a live tab.
    stages = Path.home() / ".acmcp" / "stages"
    stages.mkdir(parents=True, exist_ok=True)
    scratch = Path(tempfile.mkdtemp(prefix="bake_", dir=stages))
    print(f"G03 isolated scratch directory {scratch}")
    master = scratch / "_clean.dwg"
    shutil.copyfile(root / DWG, master)
    shutil.copyfile(root / LIN, stage / LIN)
    shutil.copyfile(stage / LIN, scratch / "cable.lin")
    with temporary_lisp("blocks") as custom:
        custom.write_text(guarded_custom_blocks(), encoding="utf-8")
        with opened(server, master):
            checked(server, master, '(if (= (getvar "TILEMODE") 1) "MODEL" "PAPER")', "MODEL")
            checked(server, master, bake_code(scratch / "cable.lin", custom), "bake_ok|TILEMODE=1")
            checked(server, master, verify_code(), "EMPTY_49_9")
            server.verified_save(master)
    # Re-open from disk. Do not draw the catalog or probes on this file.
    with opened(server, master):
        checked(server, master, verify_code(), "EMPTY_49_9")
    shutil.copyfile(master, stage / DWG)
    probe, board = scratch / "_measure.dwg", scratch / "_board.dwg"
    for work in (probe, board):
        shutil.copyfile(master, work)
        with opened(server, work):
            checked(server, work, verify_code(), "EMPTY_49_9")
            if work == probe:
                blocks = measure_all(server, probe, old["blocks"])
                checked(server, probe, verify_code(), "EMPTY_49_9")
            else:
                draw_catalog(server, board, blocks, stage)
                confirm_plot_target(server, board)
            server.verified_save(work)
    if server.missing_references():
        raise RuntimeError("G03 unresolved references, candidate cannot be verified")
    meta = dict(old, edition="沈晨笑标准版 v3.3.4", updated=date.today().isoformat(),
                blocks=blocks, block_count=len(blocks), linetypes=list(LINES),
                sha256={p: digest(stage / p) for p in (DWG, PNG, LIN)})
    validate_catalog(meta)
    (stage / META).write_text(json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    stamp = dict(base=before, candidate=snapshot(stage), board=digest(stage / BOARD))
    (stage / "verified.json").write_text(json.dumps(stamp), encoding="utf-8")
    verify_stage(root, stage)
    for item in (master, probe, board, scratch / "cable.lin"):
        item.unlink(missing_ok=True)
    if not any(scratch.iterdir()):
        scratch.rmdir()


def verify_stage(root, stage):
    stamp = json.loads((stage / "verified.json").read_text())
    if (stamp.get("base") != snapshot(root) or stamp.get("candidate") != snapshot(stage)
            or stamp.get("board") != digest(stage / BOARD) or digest(stage / LIN) != digest(root / LIN)):
        raise ValueError("G03 stale or modified generation")
    catalog = read_catalog(stage)
    validate_catalog(catalog)
    if catalog["blocks"]["SCX_IPAD_WALL"].get("trim_body") != BLOCK_HINTS["SCX_IPAD_WALL"]["trim_body"]:
        raise ValueError("G03 stale SCX_IPAD_WALL installation face. Run --stage in a new directory.")
    if render_board(stage / BOARD) != pymupdf.Pixmap(str(stage / PNG)).digest:
        raise ValueError("G03 catalog PNG does not match the PDF")
    with (stage / DWG).open("rb") as f:
        if f.read(4) != b"AC10" or (stage / DWG).stat().st_size < 128:
            raise ValueError("G03 invalid staged DWG")
    return stamp


def recover(root, stage):
    """Restore the previous generation after a failed or interrupted promotion."""
    marker = root / JOURNAL
    stamp = json.loads(marker.read_text())
    previous = stage / "previous"
    for name in ARTIFACTS:
        if (digest(previous / name) != stamp["base"][name]
                or digest(root / name) not in (stamp["base"][name], stamp["candidate"][name])):
            raise ValueError("G03 unexpected local edits. Retain both generations for manual review.")
    for name in ARTIFACTS:
        if digest(root / name) != stamp["base"][name]:
            atomic_write(root / name, (previous / name).read_bytes())
    marker.unlink()


def promote(root, stage):
    """Single writer, fail-closed readers, atomic per-file replace and rollback."""
    read_catalog(root)
    stamp = verify_stage(root, stage)
    previous = stage / "previous"
    if previous.is_symlink():
        raise ValueError("G03 refusing linked backup directory")
    previous.mkdir(exist_ok=True)
    for name in ARTIFACTS:
        if (root / name).is_symlink() or (stage / name).is_symlink():
            raise ValueError("G03 refusing symlink in template generation")
        backup = previous / name
        if backup.is_symlink() or backup.resolve() != previous.resolve() / name:
            raise ValueError("G03 refusing linked backup path")
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.exists():
            atomic_write(backup, (root / name).read_bytes())
        if digest(previous / name) != stamp["base"][name]:
            raise ValueError("G03 baseline changed during backup")
    journal = root / JOURNAL
    atomic_write(journal, json.dumps(stamp).encode())
    try:
        for name in ARTIFACTS:
            if digest(root / name) != stamp["base"][name]:
                raise ValueError("G03 template changed during promotion")
            atomic_write(root / name, (stage / name).read_bytes())
        if snapshot(root) != stamp["candidate"]:
            raise ValueError("G03 generation digest mismatch")
    except BaseException:
        recover(root, stage)
        raise
    journal.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true")
    mode.add_argument("--stage", type=Path, help="Create a NEW candidate directory using isolated CAD copies")
    mode.add_argument("--promote", type=Path, help="Publish a previously reviewed stage")
    mode.add_argument("--recover", type=Path, help="Restore from the interrupted stage")
    args = parser.parse_args()
    target = args.stage or args.promote or args.recover
    if not target:
        current = read_catalog(ROOT)
        definitions((ROOT / LIN).read_text(encoding="utf-8"))
        print(f"Offline only. Current 49/{len(current['linetypes'])}, candidate 49/{len(LINES)}.")
        return
    import server
    with server.session_lease("scx_template", agent="bake_scx_template"):
        if server.is_doc_open(ROOT / DWG) or server.is_doc_open(target / DWG):
            raise RuntimeError("G03 close the master and candidate before continuing")
        if args.stage:
            with server.batch_focus():
                stage_generation(ROOT, target.resolve(), server)
        else:
            action = recover if args.recover else promote
            action(ROOT, target.resolve())


if __name__ == "__main__":
    main()

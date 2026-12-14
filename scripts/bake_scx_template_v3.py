"""Upgrade templates/rigvon_scx_standard.dwg to ALL-IN-ONE 39-Block Master Template (v3.0).

What this does:
  1. Opens a clean working copy of templates/rigvon_scx_standard.dwg in AutoCAD 2026.
  2. Bakes ALL 15 custom Shen-Chenxiao-style blocks (scripts/scx_custom_symbols.py) directly
     into the master DWG BLOCK table alongside the 24 original blocks -> 39 ready-to-use blocks!
  3. Ensures all 8 custom cable linetypes (templates/rigvon_scx.lin), all 13 SCX-* layers
     (with SCX-底图-灰阶 at 0.05mm LW), Arial Unicode MS fonts, LWDEFAULT=9, LTSCALE=10.
  4. Saves the 0-entity-Modelspace master template back to templates/rigvon_scx_standard.dwg.
  5. Queries AutoCAD for exact 0.01mm local bounding boxes of ALL 39 blocks and updates
     templates/scx_native_blocks.json with exact trim_body_bounds + recommended scales.
  6. Exports a clean anonymized 39-Block + 8-Linetype Visual Reference Board PNG to
     skill/rigvon-cad-drawing/references/scx_symbol_catalog.png for multi-agent visual grounding!
"""
from __future__ import annotations

import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from scx_custom_symbols import build_all_custom_blocks_lisp  # noqa: E402

TPL_DWG = ROOT / "templates" / "rigvon_scx_standard.dwg"
LIN_FILE = ROOT / "templates" / "rigvon_scx.lin"
META_JSON = ROOT / "templates" / "scx_native_blocks.json"
CATALOG_PNG = ROOT / "skill" / "rigvon-cad-drawing" / "references" / "scx_symbol_catalog.png"

STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)

ALL_49_BLOCKS = [
    # Brand & Frame (3)
    "SCX_FRAME_A3", "SCX_KNX_LOGO", "SCX_RIGVON_LOGO",
    # Floorplan Hubs & 1/2/3/4/6/8-Key Square Panels & Sensors & Curtains (19)
    "SCX_SMART_BOX", "SCX_POWER_BOX", "SCX_WEAK_BOX", "SCX_AC_HATCH",
    "SCX_KNX_PANEL_1", "SCX_KNX_PANEL_2", "SCX_KNX_PANEL_3",
    "SCX_KNX_PANEL_4", "SCX_KNX_PANEL_6", "SCX_KNX_PANEL_8", "SCX_KNX_PANEL",
    "SCX_PRESENCE_SENSOR",
    "SCX_OPEN_CURTAIN_MOTOR", "SCX_ROLLER_MOTOR", "SCX_CURTAIN_MOTOR",
    "SCX_IR_EMITTER", "SCX_SMOKE_SENSOR", "SCX_IPAD_WALL", "SCX_LED_START_DOT",
    # DIN-Rail Cabinet & Modules (19)
    "SCX_CABINET_3ROW", "SCX_MOD_2P_VIGI", "SCX_MOD_BREAKER_MAIN",
    "SCX_MOD_MEANWELL_24V", "SCX_MOD_AUX_24V",
    "SCX_MOD_HDL_KNX_PSU", "SCX_MOD_KNX_PSU",
    "SCX_MOD_HDL_DALI", "SCX_MOD_ABB_DALI", "SCX_MOD_DALI_2CH",
    "SCX_MOD_HDL_GWASC", "SCX_MOD_ZHONGHONG_VRF",
    "SCX_MOD_HUIFENG_K19", "SCX_MOD_THINKA",
    "SCX_MOD_YCZNWL_GW", "SCX_MOD_HOMEKIT",
    "SCX_MOD_DR_RELAY", "SCX_MOD_WAREMA", "SCX_MOD_ACTUATOR_12",
    # Luminaires & Sockets (8)
    "SCX_SPOT_75", "SCX_SPOT_55", "SCX_MAG_GRILLE", "SCX_CHANDELIER",
    "SCX_DOWNLIGHT_CROSS", "SCX_WALL_LIGHT_STRIP", "SCX_SOCKET_STD", "SCX_SOCKET_ALT",
]

# Recommended scales & exact visual trim body (xmin, ymin, xmax, ymax) overrides where tabs/collars protrude
BLOCK_HINTS = {
    "SCX_SMART_BOX":          {"plan_sx": 0.88, "legend_sx": 1.05, "trim_body": [-490.7, -215.0, 490.7, 200.0]},
    "SCX_POWER_BOX":          {"plan_sx": 0.95, "legend_sx": 1.65, "trim_body": [-300.0, -131.4, 300.0, 122.3]},
    "SCX_WEAK_BOX":           {"plan_sx": 0.88, "legend_sx": 1.65, "trim_body": [-300.0, -131.4, 300.0, 131.4]},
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


def main() -> None:
    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    import server  # noqa: E402

    work = STAGES / "_bake_scx_v3.dwg"
    work.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, work)
    os.chmod(work, 0o644)

    print("1. Opening working copy of master template:", server.autocad_target(str(work)))

    stage_lin = STAGES / "rigvon_scx.lin"
    shutil.copy2(LIN_FILE, stage_lin)
    lin_s = str(stage_lin).replace("\\", "/")

    cblk_lsp = STAGES / "bake_custom_15.lsp"
    cblk_lsp.write_text(
        '(setvar "CMDECHO" 0)\n'
        '(setvar "EXPERT" 5)\n'
        + build_all_custom_blocks_lisp()
        + '\n"baked_15_ok"\n',
        encoding="utf-8",
    )
    cblk_s = str(cblk_lsp).replace("\\", "/")

    bake_lsp = f"""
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
    (foreach _lt '("CAT6_LINE" "BVR2X4_LINE" "BV2X1.5_LINE" "RVV2X1.5_LINE" "KNX_LINE" "LED_LINE" "EIB" "RVVSP2X1_5_LONG")
      (command "_.-LINETYPE" "_L" _lt "{lin_s}" ""))
    (load "{cblk_s}")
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
                   ("SCX-标注-灯具定位" 44 "Continuous")
                   ("SCX-底图-灰阶" 8 "Continuous"))
      (if (not (tblsearch "LAYER" (car _ly)))
        (command "_.-LAYER" "_M" (car _ly) "_C" (itoa (cadr _ly)) (car _ly) "_LT" (caddr _ly) (car _ly) "")))
    (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" "")
    (setvar "LWDEFAULT" 9)
    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    (strcat "bake_ok|METALMODE=" (itoa (getvar "METALMODE")))
    """
    print("2. Baked 15 custom blocks + 8 linetypes + 13 layers:", server.run_lisp(bake_lsp, timeout=120))

    # Measure exact local geometry bounding boxes for ALL 49 blocks directly from AutoCAD
    blk_list_lsp = " ".join(f'"{b}"' for b in ALL_49_BLOCKS)
    bbox_lsp = f"""
    (defun _blk_bbox (bname / bdef e ed et x1 y1 x2 y2 p r)
      (setq bdef (tblobjname "BLOCK" bname))
      (if (not bdef) (list bname "MISSING")
        (progn
          (setq x1 1e9 y1 1e9 x2 -1e9 y2 -1e9 e (entnext bdef))
          (while e
            (setq ed (entget e) et (cdr (assoc 0 ed)))
            (cond
              ((= et "LINE")
               (foreach code '(10 11)
                 (setq p (cdr (assoc code ed)))
                 (setq x1 (min x1 (car p)) y1 (min y1 (cadr p)) x2 (max x2 (car p)) y2 (max y2 (cadr p)))))
              ((= et "LWPOLYLINE")
               (foreach pair ed
                 (if (= (car pair) 10)
                   (progn
                     (setq p (cdr pair))
                     (setq x1 (min x1 (car p)) y1 (min y1 (cadr p)) x2 (max x2 (car p)) y2 (max y2 (cadr p)))))))
              ((or (= et "CIRCLE") (= et "ARC"))
               (setq p (cdr (assoc 10 ed)) r (cdr (assoc 40 ed)))
               (setq x1 (min x1 (- (car p) r)) y1 (min y1 (- (cadr p) r)) x2 (max x2 (+ (car p) r)) y2 (max y2 (+ (cadr p) r))))
              ((= et "SOLID")
               (foreach code '(10 11 12 13)
                 (setq p (cdr (assoc code ed)))
                 (if p (setq x1 (min x1 (car p)) y1 (min y1 (cadr p)) x2 (max x2 (car p)) y2 (max y2 (cadr p))))))
              ((= et "POLYLINE")
               (setq e (entnext e))
               (while (and e (/= (cdr (assoc 0 (entget e))) "SEQEND"))
                 (setq p (cdr (assoc 10 (entget e))))
                 (if p (setq x1 (min x1 (car p)) y1 (min y1 (cadr p)) x2 (max x2 (car p)) y2 (max y2 (cadr p))))
                 (setq e (entnext e))))
            )
            (setq e (entnext e)))
          (list bname (rtos x1 2 2) (rtos y1 2 2) (rtos x2 2 2) (rtos y2 2 2)))))
    (mapcar '_blk_bbox '({blk_list_lsp}))
    """
    raw_bb = server.run_lisp(bbox_lsp, timeout=60)
    matches = re.findall(r'\("([^"]+)"\s+"([^"]+)"(?:\s+"([^"]+)"\s+"([^"]+)"\s+"([^"]+)")?\)', raw_bb)
    measured: dict[str, dict] = {}
    missing = []
    for m in matches:
        bn = m[0]
        if m[1] == "MISSING":
            missing.append(bn)
            continue
        x1, y1, x2, y2 = float(m[1]), float(m[2]), float(m[3]), float(m[4])
        entry = {
            "anchor": "bl" if bn == "SCX_FRAME_A3" else "center",
            "local_bbox": [x1, y1, x2, y2],
            "width": round(x2 - x1, 2),
            "height": round(y2 - y1, 2),
        }
        if bn in BLOCK_HINTS:
            entry.update(BLOCK_HINTS[bn])
        if "trim_body" not in entry and bn != "SCX_FRAME_A3":
            entry["trim_body"] = [x1, y1, x2, y2]
        measured[bn] = entry
    print(f"3. Measured {len(measured)}/{len(ALL_49_BLOCKS)} blocks cleanly (missing={missing})")
    if missing:
        raise RuntimeError(f"Missing blocks in template: {missing}")

    # Save clean 0-entity master template back to templates/rigvon_scx_standard.dwg!
    bak_tpl = TPL_DWG.with_suffix(".dwg.v2_bak")
    if not bak_tpl.exists():
        shutil.copy2(TPL_DWG, bak_tpl)
    out_s = str(TPL_DWG).replace("\\", "/")
    print("4. Saving 39-block zero-entity master template:", server.run_lisp(
        f'(setvar "EXPERT" 5) (command "_.SAVEAS" "" "{out_s}") "saved_39blk_tpl"', timeout=90
    ))
    bak_tpl.unlink(missing_ok=True)

    # Update templates/scx_native_blocks.json with ALL 39 blocks
    old_meta = json.loads(META_JSON.read_text(encoding="utf-8")) if META_JSON.exists() else {}
    old_blocks = old_meta.get("blocks", {})
    for bn, info in measured.items():
        if bn in old_blocks and "source_block" in old_blocks[bn]:
            info["source_block"] = old_blocks[bn]["source_block"]
        else:
            info["source_block"] = "custom_scx_v3"
    new_meta = {
        "edition": "沈晨笑标准版 (Shen Chenxiao Edition v3.3.2 — 49-Block All-in-One)",
        "updated": "2026-12-14",
        "template_file": "templates/rigvon_scx_standard.dwg",
        "sheet_a3_size": [27181.9, 19221.5],
        "block_count": len(measured),
        "linetypes": [
            "CAT6_LINE", "BVR2X4_LINE", "BV2X1.5_LINE", "RVV2X1.5_LINE",
            "KNX_LINE", "LED_LINE", "EIB", "RVVSP2X1_5_LONG",
        ],
        "blocks": measured,
    }
    META_JSON.write_text(json.dumps(new_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"5. Updated {META_JSON.name} with all {len(measured)} blocks!")

    # Now render a clean anonymized 49-Block + 8-Linetype Visual Reference Catalog on a scratch copy!
    cat_blocks = [b for b in ALL_49_BLOCKS if b not in ("SCX_FRAME_A3", "SCX_KNX_PANEL")]
    forms = [
        '(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "SCX-图框") \'(62 . 7) \'(100 . "AcDbPolyline") \'(90 . 4) \'(70 . 1) (list 10 0.0 0.0) (list 10 27181.9 0.0) (list 10 27181.9 19221.5) (list 10 0.0 19221.5)))',
        '(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") \'(62 . 7) \'(100 . "AcDbMText") (list 10 13590.0 18550.0 0.0) (cons 40 360.0) \'(41 . 0.0) \'(71 . 5) \'(72 . 5) \'(7 . "Standard") (cons 1 "{\\\\fArial Unicode MS|b1|i0|c134|p0;睿光智能 沈晨笑标准版 v3.3.2 — 49 标准图块（含方形面板与ABB/HDL/中虹/惠风K19/Thinka）与 8 种线型图鉴}") \'(50 . 0.0)))',
    ]
    cols, cell_w, cell_h = 10, 2560.0, 2520.0
    x0, y0 = 1750.0, 16500.0
    for idx, bn in enumerate(cat_blocks):
        r, c = divmod(idx, cols)
        cx = x0 + c * cell_w
        cy = y0 - r * cell_h
        info = measured[bn]
        bw, bh = max(1.0, info["width"]), max(1.0, info["height"])
        sc = min(1620.0 / bw, 1180.0 / bh)
        forms.append(
            f'(entmake (list \'(0 . "INSERT") \'(100 . "AcDbEntity") \'(8 . "SCX-设备-智能点位") '
            f'(cons 2 "{bn}") (list 10 {cx:.2f} {cy:.2f} 0.0) (cons 41 {sc:.4f}) (cons 42 {sc:.4f}) (cons 43 {sc:.4f}) \'(50 . 0.0)))'
        )
        forms.append(
            f'(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") \'(62 . 7) '
            f'\'(100 . "AcDbMText") (list 10 {cx:.2f} {cy - 920.0:.2f} 0.0) (cons 40 135.0) \'(41 . 0.0) '
            f'\'(71 . 5) \'(72 . 5) \'(7 . "Standard") (cons 1 "{bn}") \'(50 . 0.0)))'
        )
    # Bottom strip: all 8 custom linetypes
    lt_specs = [
        ("KNX_LINE", 100, 1.0, "KNX_LINE (P003 KNX总线 lts=1.0)"),
        ("RVVSP2X1_5_LONG", 170, 0.20, "RVVSP2X1_5_LONG (P003=0.20 / P005=0.10)"),
        ("BV2X1.5_LINE", 30, 1.0, "BV2X1.5_LINE (P005 照明1.5 lts=1.0)"),
        ("BVR2X4_LINE", 1, 1.6, "BVR2X4_LINE (P004 主进线 lts=1.6)"),
        ("CAT6_LINE", 150, 1.6, "CAT6_LINE (P003 网线 lts=1.6)"),
        ("LED_LINE", 1, 1.2, "LED_LINE (P006/P007 灯带 lts=1.2)"),
        ("RVV2X1.5_LINE", 140, 1.2, "RVV2X1.5_LINE (RVV2*1.5)"),
        ("EIB", 100, 0.3, "EIB (传统文字EIB线型)"),
    ]
    for i_lt, (lt, col, lts, desc) in enumerate(lt_specs):
        col_i = i_lt // 4
        row_i = i_lt % 4
        lx1 = 1200.0 + col_i * 13200.0
        lx2 = lx1 + 5200.0
        ly = 3300.0 - row_i * 750.0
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

    cat_lsp = STAGES / "draw_catalog_v3.lsp"
    cat_lsp.write_text("\n".join(forms) + '\n(command "_.REGEN") "catalog_drawn"\n', encoding="utf-8")
    cat_pdf = STAGES / "scx_symbol_catalog.pdf"
    cat_pdf.unlink(missing_ok=True)
    cat_pdf_s = str(cat_pdf).replace("\\", "/")
    print("6. Drawing & exporting 39-block + 8-linetype visual catalog:", server.run_lisp(
        f'(load "{str(cat_lsp).replace(chr(92), "/")}") '
        f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO full bleed A3 (420.00 x 297.00 MM)" "_M" "_L" "_N" "_W" "0,0" "27181.9,19221.5" "_F" "_C" "_Y" "acad.ctb" "_Y" "_A" "{cat_pdf_s}" "_N" "_Y") '
        f'(command "_.CLOSE" "_Y") "catalog_ok"',
        timeout=120,
    ))

    if cat_pdf.exists():
        CATALOG_PNG.parent.mkdir(parents=True, exist_ok=True)
        doc = pymupdf.open(cat_pdf)
        doc[0].get_pixmap(dpi=200).save(CATALOG_PNG)
        doc.close()
        print(f"7. Saved visual reference catalog PNG -> {CATALOG_PNG} ({CATALOG_PNG.stat().st_size:,} bytes)")
    work.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

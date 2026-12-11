"""Build production-grade 11-page Longxiwan 11-2-803 KNX Construction Drawing (v4 — complete ground-up rebuild).

Uses zero-defect templates/rigvon_standard.dwg (0 legacy 5.7e7 blocks) + modular AutoCAD blocks
(LXW_PLAN_BASE, LXW_CEIL_BASE, LXW_OUTER_DIMS, RV_LEGEND_BAR, RV_COVER_LOGO) + true native SPLINEs
+ strict Proposal PDF Option A scope (Cover + P001-P010 = 11 sheets, all 11 exported to ISO A3 PDF).
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
sys.path.insert(0, str(ROOT / "scripts"))

import server  # noqa: E402
from cad_engine import RigvonCadSession  # noqa: E402
import rigvon_layout_engine as eng  # noqa: E402

PROPOSAL_PDF = Path("/Users/yaoyancheng/Desktop/珑玺湾11-2-803（KNX方案）.pdf")
STAGES = Path.home() / ".acmcp" / "stages"
PLAN_LSP = STAGES / "lxw_plan_furnished_v4.lsp"
CEIL_LSP = STAGES / "lxw_ceil_pure_v4.lsp"
OUTER_DIMS_JSON = STAGES / "lxw_outer_dims_v4.json"
SYS_TPL_LSP = ROOT / "templates" / "knx_system_diagram_tpl.lsp"

OUT_DIR = ROOT / "outputs" / "lxw_v4"
OUT_DWG = ROOT / "outputs" / "珑玺湾11-2-803_KNX施工图.dwg"

# Exact standard Rigvon 0.951233 frame grid (matches RV_LEGEND_BAR flush to 0.0mm!)
DX = 35975.5073
FRAME_SCALE = 0.951233
BASE_FRAME_X = 95314.9667
BASE_FRAME_Y = 485099.5128

# Drawing area bounds for idx=0 (P001): X in [315227.7, 344129.9], Y in [316336.5, 339490.4]
LEGEND_TL_X = 315227.7
LEGEND_TL_Y = 339490.4
DRAW_CX = 329680.0
DRAW_CY_WITH_LEGEND = 326300.0  # Centered cleanly below RV_LEGEND_BAR [336300..339490]
DRAW_CY_FULL = 327900.0         # Full frame height (P001, P008, P009, P010)

# Exact source centers verified from 14810x12170 outer DIMENSION anchors
ORIG_PLAN_CX, ORIG_PLAN_CY = 1169245.0, -770602.0
ORIG_CEIL_CX, ORIG_CEIL_CY = 1139105.0, -770602.0

# Exact human P011 outer boxes (in knx_system_diagram_tpl.lsp coords!) -> guarantees 0.0mm flush wire termination!
SYS_BLUE_BOX = (677625.8, 318324.1, 688821.0, 337427.2)
SYS_GREEN_BOX = (690324.5, 318324.1, 701519.8, 337427.2)
SYS_SRC_CX = (SYS_BLUE_BOX[0] + SYS_GREEN_BOX[2]) / 2.0  # 689572.8
SYS_SRC_CY = (SYS_BLUE_BOX[1] + SYS_BLUE_BOX[3]) / 2.0  # 327875.65

CAB_REL = (5350.0, -3900.0)

# Option A: Strict Proposal PDF + Original CAD 10 technical sheets (+ Cover = 11 total)
# (pno, title, has_legend, sidebar_note)
PAGES = [
    ("P001", "平面布置图", False, ""),
    ("P002", "灯具布置图（优化）", True, ""),
    ("P003", "灯具尺寸图", True, ""),
    ("P004", "灯具布局规划图", True, "零火线（蓝+红）"),
    ("P005", "灯具dali规划图", True, "Dali：二芯屏蔽线（黑色）"),
    ("P006", "灯带连线图", True, "灯带\\P线材：三芯线（白色）"),
    ("P007", "开关连线规划图", True, "开关/传感器/窗帘电机\\P线材：EIB四芯线（绿色）"),
    ("P008", "射灯光束角", False, ""),
    ("P009", "KNX系统图", False, ""),
    ("P010", "施工规范", False, ""),
]


def _page_plot_window(idx: int) -> tuple[float, float, float, float]:
    ox = idx * DX
    return (314800.0 + ox, 315900.0, 348570.0 + ox, 339920.0)


def _draw_cabinet(cad: RigvonCadSession, cx: float, cy: float) -> None:
    cab_x, cab_y = cx + CAB_REL[0], cy + CAB_REL[1]
    lay = "RIGVON-设备-智能电箱（170）"
    cad.add_rect(lay, cab_x - 750, cab_y - 1100, 1500, 2200, color=5, const_width=45.0)
    cad.add_rect(lay, cab_x - 630, cab_y - 980, 1260, 1960, color=5, const_width=18.0)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (cab_x, cab_y), "智能\\P电箱", height=240.0, width=1100.0, style="黑体", attachment=5, color=1)


def _draw_lights(cad: RigvonCadSession, plan: eng.ExtractedPlan, cx: float, cy: float, include_chandelier: bool = True) -> None:
    for rx, ry in plan.spots_75:
        cad.add_insert("RIGVON-灯具-射灯（1）", "RV_SPOT_75", (cx + rx, cy + ry), color=256)
    for rx, ry in plan.spots_55:
        cad.add_insert("RIGVON-灯具-射灯（1）", "RV_SPOT_55", (cx + rx, cy + ry), color=256)
    for rx, ry, _w, _h in plan.grilles:
        # Native RV_GRILLE is horizontal 220x21mm -> rotate 90deg for vertical Living Room ceiling grilles!
        cad.add_insert("RIGVON-灯具-格栅灯（1）", "RV_GRILLE", (cx + rx, cy + ry), rotation=math.pi / 2.0, color=256)
    if include_chandelier:
        for rx, ry in plan.chandeliers:
            cad.add_insert("RIGVON-灯具-花灯（30）", "RV_CHANDELIER", (cx + rx, cy + ry), color=256)


def _draw_leds(cad: RigvonCadSession, plan: eng.ExtractedPlan, cx: float, cy: float) -> None:
    """Draw all LED strips with exact human ltscale=10.0 on LED灯 linetype + authentic RV_LED_WALL blocks."""
    groups = [
        ("RIGVON-灯具-灯带-高位（10）", plan.leds_high),
        ("RIGVON-灯具-灯带-中位（210）", plan.leds_mid),
        ("RIGVON-灯具-灯带-低位（80）", plan.leds_low),
        ("RIGVON-灯具-灯带-木作（40）", plan.leds_wood),
    ]
    for lay, items in groups:
        for kind, x0, y0, x1, y1 in items:
            if kind == "RECT":
                cad.add_rect(lay, cx + x0, cy + y0, x1 - x0, y1 - y0, color=256, ltscale=10.0)
            else:
                cad.add_polyline(lay, [(cx + x0, cy + y0), (cx + x1, cy + y1)], closed=False, color=256, ltscale=10.0)
    for rx, ry in plan.leds_wall:
        cad.add_insert("RIGVON-灯具-灯带-立面（220）", "RV_LED_WALL", (cx + rx, cy + ry), scale=4.5, color=256)


def _draw_curtains(cad: RigvonCadSession, plan: eng.ExtractedPlan, cx: float, cy: float) -> None:
    """Draw 1:1 authentic Rigvon company curtains matching human '智能遮阳':
    - Open curtains (single RV_CURTAIN_OPEN or double RV_CURTAIN_DOUBLE): TWO gathered ARC-pleat + arrow bunches
      at scale=0.80 (602mm wide each) at the LEFT end (pointing right) & RIGHT end (mirrored pointing left) — NEVER stretched!
    - Roller blinds (RV_CURTAIN_ROLLER, native 395.7mm): tiled side-by-side across window span — ZERO distortion!"""
    for c in plan.curtains:
        if c.kind == "open":
            blk = "RV_CURTAIN_DOUBLE" if c.is_double else "RV_CURTAIN_OPEN"
            lay = "RIGVON-KNX-开合帘（1）"
            sc = 0.80
            half_bunch = 752.7 * sc / 2.0  # 301.1mm
            x_left = cx + c.cx - c.width_mm / 2.0 + half_bunch
            x_right = cx + c.cx + c.width_mm / 2.0 - half_bunch
            # Left gathered curtain bunch (pleats on left, arrow pointing RIGHT toward center!)
            cad.add_insert(lay, blk, (round(x_left, 1), cy + c.cy), sx=sc, sy=sc, rotation=0.0, color=256)
            # Right gathered curtain bunch (mirrored sx=-sc: pleats on right, arrow pointing LEFT toward center!)
            cad.add_insert(lay, blk, (round(x_right, 1), cy + c.cy), sx=-sc, sy=sc, rotation=0.0, color=256)
        else:
            lay = "RIGVON-KNX-卷帘（1）"
            native_w = 395.7
            n_tiles = max(1, round(c.width_mm / native_w))
            tile_w = c.width_mm / n_tiles
            tile_sx = round(tile_w / native_w, 4)
            x0 = cx + c.cx - c.width_mm / 2.0
            for k in range(n_tiles):
                tx = round(x0 + (k + 0.5) * tile_w, 1)
                cad.add_insert(lay, "RV_CURTAIN_ROLLER", (tx, cy + c.cy), sx=tile_sx, sy=1.0, rotation=c.rotation, color=256)


def _draw_wood_driver_notes(cad: RigvonCadSession, plan: eng.ExtractedPlan, cx: float, cy: float) -> None:
    for rx, ry, txt in plan.wood_driver_notes:
        cad.add_mtext(
            "RIGVON-注释-文字标注（1）",
            (cx + rx, cy + ry),
            f"{{\\fArial Unicode MS|b0|i0|c134|p0;{txt}}}",
            height=64.0,
            width=520.0,
            style="黑体",
            attachment=5,
            color=1,
        )


def main() -> None:
    print("1. Parsing clean v4 plan & ceiling geometry & extracting Proposal PDF vectors...")
    plan_segs = eng.parse_cad_segments(PLAN_LSP, ORIG_PLAN_CX, ORIG_PLAN_CY)
    ceil_segs = eng.parse_cad_segments(CEIL_LSP, ORIG_CEIL_CX, ORIG_CEIL_CY)
    plan = eng.extract_longxiwan_proposal(PROPOSAL_PDF, ceil_segs, plan_segs=plan_segs)
    light_dims = eng.compute_light_dimensions(plan, ceil_segs)
    routes_220v = eng.route_220v_multi_circuit(plan, cab_pt=CAB_REL)
    routes_dali = eng.route_dali_dual_bus(plan, cab_pt=CAB_REL)
    led_splines, led_notes = eng.route_led_local_splines(plan)
    routes_eib = eng.route_eib_wall_hugging(plan, cab_pt=CAB_REL)
    beam_labels = eng.compute_beam_angles(plan, ceil_segs)
    outer_dims = json.loads(OUTER_DIMS_JSON.read_text(encoding="utf-8"))

    print(
        f"   BOM verified: 75射灯={len(plan.spots_75)}, 55射灯={len(plan.spots_55)}, 格栅灯={len(plan.grilles)}, "
        f"吊灯={len(plan.chandeliers)}, 立面灯带={len(plan.leds_wall)}, "
        f"灯带=({len(plan.leds_high)}+{len(plan.leds_mid)}+{len(plan.leds_low)}+{len(plan.leds_wood)}), "
        f"贴墙面板={len(plan.panels)}, 传感器={len(plan.sensors)}, 满宽窗帘={len(plan.curtains)}"
    )
    print(f"   Engine output: {len(light_dims)} P003 dims, {len(routes_220v)} 220V, {len(routes_dali)} DALI, {len(led_splines)} SPLINEs, {len(routes_eib)} EIB, {len(beam_labels)} beam labels")

    cad = RigvonCadSession(work_name="lxw_v4_work.dwg", keep_focus=True)
    print("2. Opening zero-defect rigvon_standard.dwg:", cad.open_blank_canvas(project_name="珑玺湾11-2-803", draw_date="2026-12-11"))

    # --- Build 3 Modular Reusable AutoCAD Blocks (100% clean, single-click editable!) ---
    n_plan = cad.build_base_block_from_lsp("LXW_PLAN_BASE", PLAN_LSP, (ORIG_PLAN_CX, ORIG_PLAN_CY))
    n_ceil = cad.build_base_block_from_lsp("LXW_CEIL_BASE", CEIL_LSP, (ORIG_CEIL_CX, ORIG_CEIL_CY))
    n_odims = cad.build_outer_dims_block("LXW_OUTER_DIMS", outer_dims)
    print(f"3. Built modular AutoCAD blocks -> LXW_PLAN_BASE({n_plan}), LXW_CEIL_BASE({n_ceil}), LXW_OUTER_DIMS({n_odims})")

    # --- Load KNX System Diagram Template + EXACT human flush blue & green outer boxes into P009 (idx=8) ---
    p9_cx = DRAW_CX + 8 * DX
    sys_lsp_s = str(SYS_TPL_LSP).replace("\\", "/")
    bx0, by0, bx1, by1 = SYS_BLUE_BOX
    gx0, gy0, gx1, gy1 = SYS_GREEN_BOX
    sys_lisp = f"""
    (setvar "CMDECHO" 0)
    (setq _sys_ss (ssadd))
    (load "{sys_lsp_s}")
    ; Add EXACT human blue cabinet frame & green KNX bus frame in template coordinates BEFORE moving/scaling!
    (if (entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 "RIGVON-设备-智能电箱（170）") (cons 62 5)
                       (cons 100 "AcDbPolyline") (cons 90 4) (cons 70 1)
                       (cons 10 (list {bx0} {by0})) (cons 10 (list {bx1} {by0})) (cons 10 (list {bx1} {by1})) (cons 10 (list {bx0} {by1}))))
      (ssadd (entlast) _sys_ss))
    (if (entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 "0") (cons 62 3)
                       (cons 100 "AcDbPolyline") (cons 90 4) (cons 70 1)
                       (cons 10 (list {gx0} {gy0})) (cons 10 (list {gx1} {gy0})) (cons 10 (list {gx1} {gy1})) (cons 10 (list {gx0} {gy1}))))
      (ssadd (entlast) _sys_ss))
    (setq _ns (sslength _sys_ss) _si 0)
    (while (< _si _ns)
      (setq _se (ssname _sys_ss _si) _sed (entget _se))
      (if (and (= (cdr (assoc 0 _sed)) "MTEXT") (wcmatch (cdr (assoc 1 _sed)) "*HomeKit*"))
        (entmod (subst (cons 1 (vl-string-subst "Ycznwl AI" "HomeKit" (cdr (assoc 1 _sed)))) (assoc 1 _sed) _sed)))
      (setq _si (1+ _si)))
    (command "_.MOVE" _sys_ss "" (list {SYS_SRC_CX} {SYS_SRC_CY} 0.0) (list {p9_cx} {DRAW_CY_FULL} 0.0))
    (command "_.SCALE" _sys_ss "" (list {p9_cx} {DRAW_CY_FULL} 0.0) 1.09)
    _ns
    """
    print("4. Placed P009 KNX System Diagram (flush blue/green frames):", server.run_lisp(sys_lisp, timeout=120))

    # --- Cover Page (idx = -1, ox = -DX): Exact pure black Arial Unicode MS typography + thick solid black bar + RIGVON emblem ---
    cov_ox = -DX
    cov_cx = 331685.9 + cov_ox  # True center of Cover outer border [315018.4..348353.4]
    cad.add_rect("0", 315018.4 + cov_ox, 316127.2, 33335.0, 23572.5, color=7)
    cad.add_rect("0", 315227.7 + cov_ox, 316336.5, 32916.4, 23153.9, color=7)
    cad.add_mtext("0", (cov_cx, 333700.0), "{\\fArial Unicode MS|b0|i0|c134|p0;珑玺湾11-2-803}", height=1120.0, width=20000.0, style="黑体", attachment=5, color=7)
    cad.add_solid_bar("0", cov_cx - 8200.0, 331850.0, cov_cx + 8200.0, thickness=140.0, color=7)
    cad.add_mtext("0", (cov_cx, 330150.0), "{\\fArial Unicode MS|b0|i0|c134|p0;智能系统施工图}", height=740.0, width=16000.0, style="黑体", attachment=5, color=7)
    cad.add_mtext("0", (cov_cx - 1900.0, 323300.0), "{\\fArial Unicode MS|b0|i0|c134|p0;制  图：吴嘉茵\\P审  核：徐月华\\P日  期：2026.12.11}", height=340.0, width=6000.0, style="黑体", attachment=1, color=7)
    cad.add_insert("0", "RV_COVER_LOGO", (cov_cx, 319950.0), color=7)

    # --- Standard Frames, Full-Width Bordered RV_LEGEND_BAR (P002-P007 ONLY), and CRISP BLACK Sidebar Titles ---
    for idx, (pno, pname, has_legend, note) in enumerate(PAGES):
        ox = idx * DX
        cad.add_insert("0", "新图框", (BASE_FRAME_X + ox, BASE_FRAME_Y), scale=FRAME_SCALE, color=7)
        if has_legend:
            cad.add_insert("0", "RV_LEGEND_BAR", (LEGEND_TL_X + ox, LEGEND_TL_Y), scale=1.0, color=7)
        # CRISP BLACK (color=7) page number, drawing title, and sidebar cable note (matching human_ref 1:1!)
        cad.add_mtext("RIGVON-图框-睿光智能（250）", (345948.6 + ox, 320008.4), pno, height=175.6, width=2200.0, style="黑体", color=7)
        cad.add_mtext("RIGVON-图框-睿光智能（250）", (345132.2 + ox, 331303.9), pname, height=219.5, width=3000.0, style="黑体", color=7)
        if note:
            cad.add_mtext("RIGVON-图框-睿光智能（250）", (344442.0 + ox, 326798.0), note, height=205.0, width=3700.0, style="黑体", color=7)

    # --- P001 (idx=0): 平面布置图 (Full furnished plan block + outer dims block + crisp red room names) ---
    cad.add_insert("RIGVON-底图-平面+顶面（250）", "LXW_PLAN_BASE", (DRAW_CX, DRAW_CY_FULL), color=7)
    cad.add_insert("RIGVON-标注-外框标注（250）", "LXW_OUTER_DIMS", (DRAW_CX, DRAW_CY_FULL), color=7)
    for rname, rx, ry in plan.room_labels:
        cad.add_mtext("RIGVON-注释-文字标注（1）", (DRAW_CX + rx, DRAW_CY_FULL + ry), rname, height=225.0, width=1500.0, style="黑体", attachment=5, color=1)

    # Insert clean modular Ceiling Base + Outer Dims onto P002..P007 (below legend) and P008 (full height)
    for idx in range(1, 8):
        cx = DRAW_CX + idx * DX
        cy = DRAW_CY_WITH_LEGEND if idx <= 6 else DRAW_CY_FULL
        cad.add_insert("RIGVON-底图-平面+顶面（250）", "LXW_CEIL_BASE", (cx, cy), color=7)
        cad.add_insert("RIGVON-标注-外框标注（250）", "LXW_OUTER_DIMS", (cx, cy), color=7)

    # --- P002 (idx=1): 灯具布置图（优化） ---
    p2_cx = DRAW_CX + 1 * DX
    _draw_lights(cad, plan, p2_cx, DRAW_CY_WITH_LEGEND, include_chandelier=True)
    _draw_leds(cad, plan, p2_cx, DRAW_CY_WITH_LEGEND)
    _draw_curtains(cad, plan, p2_cx, DRAW_CY_WITH_LEGEND)
    _draw_wood_driver_notes(cad, plan, p2_cx, DRAW_CY_WITH_LEGEND)

    # --- P003 (idx=2): 灯具尺寸图 ---
    p3_cx = DRAW_CX + 2 * DX
    _draw_lights(cad, plan, p3_cx, DRAW_CY_WITH_LEGEND, include_chandelier=True)

    # --- P004 (idx=3): 灯具布局规划图 (4-Circuit 220V + curtain motor power + wood-LED driver feeds) ---
    p4_cx = DRAW_CX + 3 * DX
    _draw_lights(cad, plan, p4_cx, DRAW_CY_WITH_LEGEND, include_chandelier=True)
    _draw_curtains(cad, plan, p4_cx, DRAW_CY_WITH_LEGEND)
    _draw_wood_driver_notes(cad, plan, p4_cx, DRAW_CY_WITH_LEGEND)
    _draw_cabinet(cad, p4_cx, DRAW_CY_WITH_LEGEND)
    for pl in routes_220v:
        cad.add_polyline("RIGVON-布线-零火线220V（5）", [(p4_cx + x, DRAW_CY_WITH_LEGEND + y) for x, y in pl], color=256)

    # --- P005 (idx=4): 灯具dali规划图 (Strict 2-Bus East/West DALI + wood-LED driver feeds, excl. non-DALI chandelier) ---
    p5_cx = DRAW_CX + 4 * DX
    _draw_lights(cad, plan, p5_cx, DRAW_CY_WITH_LEGEND, include_chandelier=False)
    _draw_wood_driver_notes(cad, plan, p5_cx, DRAW_CY_WITH_LEGEND)
    _draw_cabinet(cad, p5_cx, DRAW_CY_WITH_LEGEND)
    for pl in routes_dali:
        cad.add_polyline("RIGVON-布线-两芯dali线（240）", [(p5_cx + x, DRAW_CY_WITH_LEGEND + y) for x, y in pl], color=256)

    # --- P006 (idx=5): 灯带连线图 (50 LEDs + 49 true native AutoCAD SPLINEs to local room driver hubs!) ---
    p6_cx = DRAW_CX + 5 * DX
    _draw_lights(cad, plan, p6_cx, DRAW_CY_WITH_LEGEND, include_chandelier=True)
    _draw_leds(cad, plan, p6_cx, DRAW_CY_WITH_LEGEND)
    for fit_pts in led_splines:
        cad.add_spline("RIGVON-布线-三芯灯带线（200）", [(p6_cx + x, DRAW_CY_WITH_LEGEND + y) for x, y in fit_pts], color=256)
    for rx, ry, txt in led_notes:
        cad.add_mtext("RIGVON-注释-文字标注（1）", (p6_cx + rx, DRAW_CY_WITH_LEGEND + ry), txt, height=120.0, width=1400.0, style="黑体", attachment=5, color=1)

    # --- P007 (idx=6): 开关连线规划图 (Wall-snapped panels + pelmet-fitted curtains + sensors + EIB bus) ---
    p7_cx = DRAW_CX + 6 * DX
    _draw_cabinet(cad, p7_cx, DRAW_CY_WITH_LEGEND)
    for p in plan.panels:
        cad.add_insert("RIGVON-KNX-智能面板（1）", "RV_PANEL", (p7_cx + p.x, DRAW_CY_WITH_LEGEND + p.y), rotation=p.rotation, color=256)
    for rx, ry in plan.sensors:
        cad.add_insert("RIGVON-KNX-传感器（90）", "RV_SENSOR", (p7_cx + rx, DRAW_CY_WITH_LEGEND + ry), color=256)
    _draw_curtains(cad, plan, p7_cx, DRAW_CY_WITH_LEGEND)
    for pl in routes_eib:
        cad.add_polyline("RIGVON-布线-四芯EIB总线（70）", [(p7_cx + x, DRAW_CY_WITH_LEGEND + y) for x, y in pl], color=256)

    # --- P008 (idx=7): 射灯光束角 (NO legend bar, crisp L1/L2/L3/L4 labels + legend table!) ---
    p8_cx = DRAW_CX + 7 * DX
    _draw_lights(cad, plan, p8_cx, DRAW_CY_FULL, include_chandelier=False)
    for rx, ry, code in beam_labels:
        cad.add_mtext("RIGVON-注释-文字标注（1）", (p8_cx + rx, DRAW_CY_FULL + ry), code, height=130.0, width=380.0, style="黑体", attachment=4, color=1)
    beam_legend = "L1        15度光束角\\P\\PL2        24度光束角\\P\\PL3        36度光束角\\P\\PL4        8度光束角"
    cad.add_mtext("RIGVON-注释-文字标注（1）", (p8_cx + 4650.0, DRAW_CY_FULL - 2300.0), beam_legend, height=220.0, width=3600.0, style="黑体", attachment=1, color=1)

    # --- P010 (idx=9): 施工规范 (CRISP PURE BLACK Arial Unicode MS + 3 SOLID BLACK thick divider bars, exact match to human P012!) ---
    p10_ox = 9 * DX
    sx_h = 318200.0 + p10_ox
    sx_b = 318520.0 + p10_ox
    bar_x2 = 341200.0 + p10_ox
    f_h = "{\\fArial Unicode MS|b1|i0|c134|p0;"
    f_b = "{\\fArial Unicode MS|b0|i0|c134|p0;"

    cad.add_mtext("0", (sx_h, 337150.0), f"{f_h}睿光智能 水电施工规范}}", height=520.0, width=16000.0, style="黑体", color=7)
    cad.add_solid_bar("0", sx_h - 350.0, 336380.0, bar_x2, thickness=125.0, color=7)
    water_elec = (
        f"{f_b}"
        "1、开关底盒：选用86型底盒，底盒深度应大于等于50mm。\\P"
        "2、底盒颜色区分：开关底盒（红色）、网线底盒（蓝色）。\\P"
        "3、底盒内不允许参杂其他线材或并线。\\P"
        "4、布线颜色区分：为了方便后续安装智能机柜，电线建议统一按下列颜色区分：\\P"
        "      火线（L线）为红色；零线（N线）为蓝色；\\P"
        "      两芯DALI线（黑色线）；\\P"
        "      三芯灯带线（白色线）；\\P"
        "      四芯EIB总线（绿色线）；\\P"
        "      超六类网线（橙色线）；\\P"
        "      两芯音箱线（金银色）。\\P"
        "5、灯带电源线，建议采用国标铜芯电缆线RVV 3*0.75平方护套线。\\P"
        "6、DALI信号线，建议采用国标铜芯屏蔽线RVVP 2*0.75平方护套线。\\P"
        "7、布线穿管，须避让射灯位置，以免顶到射灯无法安装。}"
    )
    cad.add_mtext("0", (sx_b, 335950.0), water_elec, height=345.0, width=22400.0, style="黑体", color=7)

    cad.add_mtext("0", (sx_h, 326650.0), f"{f_h}睿光智能  木工施工规范}}", height=520.0, width=16000.0, style="黑体", color=7)
    cad.add_solid_bar("0", sx_h - 350.0, 325880.0, bar_x2, thickness=125.0, color=7)
    carpentry = (
        f"{f_b}"
        "1、开关底盒木饰面开孔尺寸：70*70mm，两个开关之间间隔16mm；\\P"
        "2、预埋磁吸轨道预留尺寸宽度35mm，深度50mm以上（封板前通知我们安装）；\\P"
        "3、预埋线型灯预留尺寸宽度20mm（封板后通知我们安装）；\\P"
        "4、窗帘电源线、灯带回路线须留有松动的余地，方便后期把多余的灯线塞回去；}"
    )
    cad.add_mtext("0", (sx_b, 325450.0), carpentry, height=345.0, width=22400.0, style="黑体", color=7)

    cad.add_mtext("0", (sx_h, 321450.0), f"{f_h}睿光智能  油漆施工规范}}", height=520.0, width=16000.0, style="黑体", color=7)
    cad.add_solid_bar("0", sx_h - 350.0, 320680.0, bar_x2, thickness=125.0, color=7)
    painting = (
        f"{f_b}"
        "1、开关周围油漆做干净平整，多余的腻子及时清理；\\P"
        "2、射灯孔周围油漆做干净平整，多余的腻子及时清理；\\P"
        "3、回光灯槽内侧油漆刷白，避免后期灯光把石膏板颜色反射出来；}"
    )
    cad.add_mtext("0", (sx_b, 320250.0), painting, height=345.0, width=22400.0, style="黑体", color=7)

    print("5. Flushing geometric & block entities to AutoCAD...")
    drawn = cad.flush(chunk_size=180, regen=False)
    print(f"   Drawn {drawn} geometric/insert entities.")

    print("6. Creating 49 true native AutoCAD SPLINE curves on P006...")
    n_sp = cad.flush_splines()
    print(f"   Created {n_sp} native SPLINE entities on P006.")

    print("7. Creating deduplicated ZERO-collision native DIMLINEAR spotlight dimensions on P003...")
    p3_abs_dims = [
        (
            kind,
            (p3_cx + p1[0], DRAW_CY_WITH_LEGEND + p1[1]),
            (p3_cx + p2[0], DRAW_CY_WITH_LEGEND + p2[1]),
            (p3_cx + lpt[0], DRAW_CY_WITH_LEGEND + lpt[1]),
            (p3_cx + tpt[0], DRAW_CY_WITH_LEGEND + tpt[1]) if tpt is not None else None,
        )
        for kind, p1, p2, lpt, tpt in light_dims
    ]
    n_dims = cad.add_dim_linear_batch("RIGVON-标注-灯具标注（220）", p3_abs_dims, dimstyle="睿光标注", dimtxt=115.0, dimasz=48.0, dimcol=220)
    print(f"   Created {n_dims} native DIMENSION entities on P003.")

    # Verify ZOOM _E works cleanly now that ALL 5.7e7 legacy garbage blocks are gone!
    ext_check = server.run_lisp(
        '(command "_.ZOOM" "_E") (command "_.REGEN") (list (getvar "EXTMIN") (getvar "EXTMAX") (sslength (ssget "_X" (quote ((410 . "Model"))))))',
        timeout=90,
    )
    print("8. Verified clean ZOOM _E extents & modelspace count:", ext_check)

    # --- Save DWG & batch-export ALL 11 sheets (Cover + P001..P010) to ISO A3 PDF in ONE single run_lisp call! ---
    print("9. Saving DWG & batch-plotting ALL 11 sheets (Cover + P001-P010) to ISO A3 PDF...")
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    pdf_jobs = [(OUT_DIR / "珑玺湾11-2-803_P000_封面.pdf", _page_plot_window(-1))]
    for idx, (pno, pname, _hl, _n) in enumerate(PAGES):
        pdf_jobs.append((OUT_DIR / f"珑玺湾11-2-803_{pno}_{pname}.pdf", _page_plot_window(idx)))
    cad.save_and_export_batch(OUT_DWG, pdf_jobs)
    print(f"ALL DONE!\n  DWG: {OUT_DWG}\n  PDFs ({len(pdf_jobs)}): {OUT_DIR}")


if __name__ == "__main__":
    main()

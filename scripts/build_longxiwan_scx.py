"""Full 沈晨笑标准版 (v2.0) Construction Drawing Generator for 《珑玺湾 11-2-803》.

Inputs (100% genuine client materials):
  - Proposal PDF: samples/珑玺湾11-2-803（KNX方案）.pdf (fallback: ~/Desktop/...)
  - Renovation Original CAD: samples/longxiwan_orig.dwg (Plan + Ceiling + Strong/Weak Elec)
  - Master Template: templates/rigvon_scx_standard.dwg (24 SCX_* blocks + 8 custom linetypes)
  - Custom SCX-Style Symbols: scripts/scx_custom_symbols.py (12 new 1:1 blocks for HDL/Ycznwl/LTECH/8-key/roller/iPad/weakbox/spots)

Outputs (9 authentic sheets — P000 Cover + P001..P008; omits P009 since orig CAD has no socket layout):
  - Editable DWG: outputs/珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版.dwg
  - Merged Bookmarked ISO A3 PDF: outputs/珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版_全9页.pdf
  - Individual A3 PDFs: outputs/longxiwan_scx/P000.pdf .. P008.pdf

Usage:
  uv run --with pymupdf --with pillow python3 scripts/build_longxiwan_scx.py --preview-only
  uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf python3 -u scripts/build_longxiwan_scx.py
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
sys.path.insert(0, str(ROOT / "archive" / "xuyuehua" / "scripts"))

import rigvon_layout_engine as eng  # noqa: E402
from scx_builder import SHEET_H, SHEET_PITCH_X, SHEET_W, ScxDrawingBuilder  # noqa: E402
from scx_custom_symbols import build_all_custom_blocks_lisp  # noqa: E402

_SAMPLE_PDF = ROOT / "samples" / "珑玺湾11-2-803（KNX方案）.pdf"
PROPOSAL_PDF = _SAMPLE_PDF if _SAMPLE_PDF.exists() else (Path.home() / "Desktop" / "珑玺湾11-2-803（KNX方案）.pdf")
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)
_STAGES_BAK = ROOT / "workspace_data" / "acmcp_stages_backup"


def _resolve_stage(name: str) -> Path:
    p = STAGES / name
    if not p.exists() and (_STAGES_BAK / name).exists():
        shutil.copy2(_STAGES_BAK / name, p)
    return p


PLAN_V4_LSP = _resolve_stage("lxw_plan_furnished_v4.lsp")
CEIL_V4_LSP = _resolve_stage("lxw_ceil_pure_v4.lsp")
OUTER_DIMS_JSON = _resolve_stage("lxw_outer_dims_v4.json")

PLAN_GREY_LSP = STAGES / "lxw_scx_plan_grey.lsp"
CEIL_GREY_LSP = STAGES / "lxw_scx_ceil_grey.lsp"
CEIL_COLOR_LSP = STAGES / "lxw_scx_ceil_color.lsp"

TPL_DWG = ROOT / "templates" / "rigvon_scx_standard.dwg"
LIN_FILE = ROOT / "templates" / "rigvon_scx.lin"

OUT_DWG = ROOT / "outputs" / "珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版.dwg"
OUT_MERGED_PDF = ROOT / "outputs" / "珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版_全9页.pdf"
OUT_PDF_DIR = ROOT / "outputs" / "longxiwan_scx"
OUT_PDF_DIR.mkdir(parents=True, exist_ok=True)

SCRATCH_DIR = ROOT / "workspace_data" / "lxw_scx_qa"
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)

PROJECT_NAME = "江苏邳州 · 珑玺湾 11-2-803"
DRAW_DATE = "2026-12-11"
COVER_DATE = "2026.12.11"
DESIGNER = "沈晨笑"
REVIEWER = "徐月华"
PHONE = "徐13600558520"

# Exact source centers of Longxiwan original architectural CAD (14810 x 12170 mm)
ORIG_PLAN_CX, ORIG_PLAN_CY = 1169245.0, -770602.0
ORIG_CEIL_CX, ORIG_CEIL_CY = 1139105.0, -770602.0

# Exact placement of Longxiwan floorplan inside SCX_FRAME_A3 (27181.9 x 19221.5):
# At scale=0.96, outer dims span X=[6546..23106] (600mm clear of left legend & 634mm clear of titleblock!)
PLAN_S = 0.96
PLAN_CX = 14850.0
PLAN_CY = 9650.0

SHEET_TITLES = [
    ("P000", "封面"),
    ("P001", "KNX模块排布图"),
    ("P002", "KNX设备系统图"),
    ("P003", "KNX设备布线图"),
    ("P004", "照明电源布线图"),
    ("P005", "灯具布线图"),
    ("P006", "吊顶灯带布线图"),
    ("P007", "木作灯带布线图"),
    ("P008", "灯具定位图"),
]

# Core real electrical & AC hubs in plan-relative mm (verified against longxiwan_orig.dwg!)
POWER_BOX = (6850.0, 650.0)     # Original Q (强电箱) on entrance east wall
SMART_BOX = (4680.0, 980.0)     # Matech Q-54+ inside entrance shoe cabinet
WEAK_BOX = (-580.0, 2650.0)     # Original R (弱电箱) on study/living partition wall
IPAD_PT = (2060.8, 162.8)       # Exact PDF P21 green iPad wall-mount icon

# 5 real Central AC indoor unit inspection hatches (aligned to orig_ceil.png AC vents!)
AC_HATCHES = {
    "K1": (-5550.0, 620.0),     # 主卧衣帽间 (主卧 + 衣帽间 + 主卫)
    "K2": (-5120.0, -2350.0),   # 北次卧西侧空调风口检修位 (避开床头枕位!)
    "K3": (-1950.0, -220.0),    # 书房过道 (书房 + 西阳台 + 客卫 + 西过道)
    "K4": (1650.0, -220.0),     # 客餐厅过道 (客厅 + 东阳台 + 餐厅 + 厨房/北阳台)
    "K5": (6600.0, 1680.0),     # 南次卧 (南次卧 + 玄关)
}

# Exact 7 curtain motor endpoints from Proposal P24/P21 (3 open + 4 roller, all KNX-controlled)
CURTAIN_MOTORS = [
    {"kind": "open", "pt": (-7137.6, 5181.9), "rot": 0.0, "label": "主卧纱帘"},
    {"kind": "open", "pt": (-7137.6, 4688.0), "rot": 0.0, "label": "主卧布帘"},
    {"kind": "open", "pt": (3715.9, 5980.0), "rot": 0.0, "label": "客厅开合帘"},
    {"kind": "roller", "pt": (6450.0, 5980.0), "rot": 0.0, "label": "南次卧卷帘"},
    {"kind": "roller", "pt": (-3200.0, -5260.0), "rot": 0.0, "label": "北次卧卷帘"},
    {"kind": "roller", "pt": (120.0, -5980.0), "rot": 0.0, "label": "北阳台左卷帘"},
    {"kind": "roller", "pt": (3150.0, -5980.0), "rot": 0.0, "label": "北阳台右卷帘"},
]

# 3 four-key KNX panels (remaining 10 are eight-key, verified from Proposal P22 & P35!)
FOUR_KEY_ROOMS = {"guest_bath", "master_bath", "entrance"}


def _pt(ox: float, rx: float, ry: float) -> tuple[float, float]:
    return (ox + PLAN_CX + rx * PLAN_S, PLAN_CY + ry * PLAN_S)


def _pts(ox: float, rel_pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
    # Deduplicate consecutive identical points & collinear redundant midpoints
    cleaned: list[tuple[float, float]] = []
    for rx, ry in rel_pts:
        p = _pt(ox, rx, ry)
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1.0:
            cleaned.append(p)
    return cleaned


def _ortho_l(p1: tuple[float, float], p2: tuple[float, float], horiz_first: bool = True) -> list[tuple[float, float]]:
    if abs(p1[0] - p2[0]) < 1.0 or abs(p1[1] - p2[1]) < 1.0:
        return [p1, p2]
    mid = (p2[0], p1[1]) if horiz_first else (p1[0], p2[1])
    return [p1, mid, p2]


def _ortho_via_y(p1: tuple[float, float], p2: tuple[float, float], via_y: float) -> list[tuple[float, float]]:
    return [p1, (p1[0], via_y), (p2[0], via_y), p2]


def _ortho_via_x(p1: tuple[float, float], p2: tuple[float, float], via_x: float) -> list[tuple[float, float]]:
    return [p1, (via_x, p1[1]), (via_x, p2[1]), p2]


def _offset_ortho_path(pts: list[tuple[float, float]], dx: float, dy: float) -> list[tuple[float, float]]:
    """Offset an orthogonal polyline cleanly by (dx, dy) for parallel dual-wire display (P005)."""
    return [(x + dx, y + dy) for x, y in pts]


def prepare_scx_base_lsps() -> None:
    """Convert raw original architectural CAD exports into crisp Shen Chenxiao greyscale (ACI 8) & colored bases."""
    def _convert(src: Path, dst: Path, layer_name: str, col_solid: int, col_dashed: int) -> None:
        raw = src.read_text(encoding="gb18030", errors="replace")
        out_lines = []
        for ln in raw.splitlines():
            s = ln.replace("RIGVON-底图-平面+顶面（250）", layer_name)
            # Re-color block internals & modelspace entities cleanly
            if '(62 . 250)' in s:
                s = s.replace('(62 . 250)', f'(62 . {col_dashed})')
            if '(62 . 0)' in s:
                s = s.replace('(62 . 0)', f'(62 . {col_solid})')
            out_lines.append(s)
        dst.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    # Greyscale plan & ceiling bases (ACI 8 solid walls/furniture, ACI 252 soft dashed coves)
    _convert(PLAN_V4_LSP, PLAN_GREY_LSP, "SCX-底图-灰阶", col_solid=8, col_dashed=252)
    _convert(CEIL_V4_LSP, CEIL_GREY_LSP, "SCX-底图-灰阶", col_solid=8, col_dashed=252)
    # P008 crisp dark-charcoal + warm-amber dashed ceiling base
    _convert(CEIL_V4_LSP, CEIL_COLOR_LSP, "SCX-底图-灰阶", col_solid=251, col_dashed=40)


def assign_fixture_zone(rx: float, ry: float) -> str:
    """Map every ceiling fixture cleanly to one of the 5 real Central AC inspection hatches K1..K5."""
    if rx < -3650 and ry >= -750:
        return "K1"  # Master Bed + Cloakroom
    if rx < -5150 and ry < -750:
        return "K1"  # Master Bath
    if -5150 <= rx < -2350 and ry < -750:
        return "K2"  # North Bed
    if rx >= 4250:
        return "K5"  # South Bed + Entrance
    if rx < -550:
        return "K3"  # Study + West Balcony + Guest Bath + West Corridor
    return "K4"      # Living + East Balcony + Dining + North Kitchen/Balcony


def build_p005_zone_chains(plan: eng.ExtractedPlan) -> dict[str, list[list[tuple[float, float]]]]:
    """Build ultra-clean orthogonal Manhattan wiring chains from K1..K5 to ALL 52 fixtures (zero diagonals!)."""
    all_fix: list[tuple[float, float, str]] = []
    for x, y in plan.spots_75:
        all_fix.append((x, y, "75"))
    for x, y in plan.spots_55:
        all_fix.append((x, y, "55"))
    for x, y, _, _ in plan.grilles:
        all_fix.append((x, y, "grille"))
    for x, y in plan.chandeliers:
        all_fix.append((x, y, "chandelier"))

    by_zone: dict[str, list[tuple[float, float]]] = {k: [] for k in AC_HATCHES}
    for x, y, _ in all_fix:
        by_zone[assign_fixture_zone(x, y)].append((x, y))

    def _nn_ortho_chain(start: tuple[float, float], pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        rem = list(pts)
        cur = start
        poly = [start]
        while rem:
            # Prefer nearest point along same axis (strong bonus for aligned rows/cols!)
            def _score(p: tuple[float, float]) -> float:
                dx, dy = abs(p[0] - cur[0]), abs(p[1] - cur[1])
                align_bonus = 0.65 if (dx < 160 or dy < 160) else 1.0
                return (dx + dy) * align_bonus
            nxt = min(rem, key=_score)
            rem.remove(nxt)
            horiz_first = abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1])
            seg = _ortho_l(cur, nxt, horiz_first=horiz_first)
            poly.extend(seg[1:])
            cur = nxt
        return poly

    # Split large zones into neat logical room branches from Ki so wires stay inside rooms & never spiderweb!
    zone_branches: dict[str, list[list[tuple[float, float]]]] = {k: [] for k in AC_HATCHES}

    # K1 (-5550, 620): Branch 1A = Master Bedroom + Cloakroom; Branch 1B = Master Bath
    k1 = AC_HATCHES["K1"]
    k1_bed = [p for p in by_zone["K1"] if p[1] >= -500]
    k1_bath = [p for p in by_zone["K1"] if p[1] < -500]
    if k1_bed:
        zone_branches["K1"].append(_nn_ortho_chain(k1, k1_bed))
    if k1_bath:
        zone_branches["K1"].append(_nn_ortho_chain(k1, sorted(k1_bath, key=lambda p: -p[1])))

    # K2 (-4900, -2300): North Bedroom
    k2 = AC_HATCHES["K2"]
    if by_zone["K2"]:
        zone_branches["K2"].append(_nn_ortho_chain(k2, by_zone["K2"]))

    # K3 (-1950, -220): Branch 3A = Study + West Balcony + West Corridor; Branch 3B = Guest Bath
    k3 = AC_HATCHES["K3"]
    k3_up = [p for p in by_zone["K3"] if p[1] >= -600]
    k3_bath = [p for p in by_zone["K3"] if p[1] < -600]
    if k3_up:
        zone_branches["K3"].append(_nn_ortho_chain(k3, k3_up))
    if k3_bath:
        zone_branches["K3"].append(_nn_ortho_chain(k3, sorted(k3_bath, key=lambda p: -p[1])))

    # K4 (1650, -220): Branch 4A = Living Room + Grilles + East Balcony; Branch 4B = Dining + North Balcony (zero self-crossing!)
    k4 = AC_HATCHES["K4"]
    k4_up = [p for p in by_zone["K4"] if p[1] >= -400]
    k4_dn = [p for p in by_zone["K4"] if p[1] < -400]
    if k4_up:
        # Order clockwise around Living Room & East Balcony: corridor-right -> center 55s -> east balcony -> grilles -> corridor-left
        zone_branches["K4"].append(_nn_ortho_chain(k4, k4_up))
    if k4_dn:
        # Order clockwise around Dining Room (zero loop crossing!): top-left -> top-right -> chandelier -> bottom-right -> north balcony R->M->L -> bottom-left
        def _din_key(p: tuple[float, float]) -> int:
            x, y = p
            if y > -1800 and x > 1800: return 1
            if -2900 <= y <= -1800: return 2      # chandelier
            if y > -1800 and x <= 1800: return 3
            if -4600 <= y < -2900 and x <= 1800: return 4
            if y < -4600 and x < 1000: return 5
            if y < -4600 and 1000 <= x <= 2200: return 6
            if y < -4600 and x > 2200: return 7
            return 8
        ordered_dn = sorted(k4_dn, key=_din_key)
        poly_dn = [k4]
        cur = k4
        for nxt in ordered_dn:
            horiz_first = abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1])
            poly_dn.extend(_ortho_l(cur, nxt, horiz_first=horiz_first)[1:])
            cur = nxt
        zone_branches["K4"].append(poly_dn)

    # K5 (6600, 1680): Branch 5A = South Bedroom; Branch 5B = Entrance
    k5 = AC_HATCHES["K5"]
    k5_bed = [p for p in by_zone["K5"] if p[1] >= 1200]
    k5_ent = [p for p in by_zone["K5"] if p[1] < 1200]
    if k5_bed:
        zone_branches["K5"].append(_nn_ortho_chain(k5, k5_bed))
    if k5_ent:
        zone_branches["K5"].append(_nn_ortho_chain(k5, sorted(k5_ent, key=lambda p: -p[0])))

    return zone_branches


def build_p003_routes(plan: eng.ExtractedPlan) -> dict[str, list[list[tuple[float, float]]]]:
    """Build crisp orthogonal P003 routes: CAT6 (R->SmartBox), DALI dual trunks (SmartBox->K1..K5), EIB bus (all 27 KNX devices)."""
    # 1. CAT6 from Weak Box R (-580, 2650) -> Smart Box (4680, 980) along dedicated corridor lane Y=340
    cat6_routes = [[WEAK_BOX, (-580.0, 340.0), (4680.0, 340.0), SMART_BOX]]

    # 2. DALI dual buses (RVVSP2X1_5_LONG) from Smart Box (4680, 980) -> K1..K5 on dedicated corridor lane Y=-220
    dali_routes = [
        # DALI Bus 2 (East): SmartBox -> K5 (South Bed)
        [SMART_BOX, (4680.0, 1460.0), (6600.0, 1460.0), AC_HATCHES["K5"]],
        # DALI Bus 1/2 main spine: SmartBox -> K4 -> K3 -> K1
        [SMART_BOX, (4680.0, -220.0), AC_HATCHES["K4"], AC_HATCHES["K3"], (-5550.0, -220.0), AC_HATCHES["K1"]],
        # Branch from K3 -> K2 (North Bed)
        [AC_HATCHES["K3"], (-3650.0, -220.0), (-3650.0, -2300.0), AC_HATCHES["K2"]],
    ]

    # 3. KNX EIB Bus (green) on dedicated corridor lane Y=110 (cleanly separated from DALI Y=-220 & CAT6 Y=340!)
    # Gather panels by exact room/position
    p_by_idx = [(p.x, p.y, p.room) for p in plan.panels]

    def _find_panel(room: str, cond=lambda x, y: True) -> tuple[float, float]:
        for x, y, rm in p_by_idx:
            if rm == room and cond(x, y):
                return (x, y)
        raise RuntimeError(f"Panel not found for {room}")

    p_ent = _find_panel("entrance")
    p_sbed_door = _find_panel("south_bed", lambda x, y: x > 5500)
    p_sbed_low = _find_panel("south_bed", lambda x, y: x < 5500 and y < 3500)
    p_sbed_hi = _find_panel("south_bed", lambda x, y: x < 5500 and y >= 3500)
    p_study = _find_panel("study")
    p_gbath = _find_panel("guest_bath")
    p_din = _find_panel("dining")
    p_nbed_door = _find_panel("north_bed", lambda x, y: x > -4200)
    p_nbed_bed = _find_panel("north_bed", lambda x, y: x <= -4200)
    p_mbed_door = _find_panel("master_bed", lambda x, y: x > -5000)
    p_mbed_low = _find_panel("master_bed", lambda x, y: x <= -5000 and y < 2500)
    p_mbed_hi = _find_panel("master_bed", lambda x, y: x <= -5000 and y >= 2500)
    p_mbath = _find_panel("master_bath")

    # Sensors (6)
    s_ent = (5996.2, 89.0)
    s_din = (1175.9, -3729.3)
    s_gbath_dry = (-1772.6, -1838.4)
    s_gbath_wet = (-1422.2, -3729.3)
    s_corridor = (-3120.2, -22.5)
    s_mbath = (-6191.8, -3291.5)

    # Curtain motors (7)
    m_mbed_1 = (-7137.6, 4688.0)
    m_mbed_2 = (-7137.6, 5181.9)
    m_liv = (3715.9, 5980.0)
    m_sbed = (6450.0, 5980.0)
    m_nbed = (-3200.0, -5260.0)
    m_din_l = (120.0, -5980.0)
    m_din_r = (3150.0, -5980.0)

    eib_routes = [
        # Spine + East Branch: SmartBox -> Entrance Sensor -> SouthBed Door 8K -> SouthBed Low/High 8K -> SouthBed Roller
        [SMART_BOX, (4680.0, 110.0), (s_ent[0], 110.0), s_ent, (s_ent[0], 110.0), (6403.0, 110.0), p_sbed_door, (4393.0, 1245.0), p_sbed_low, p_sbed_hi, (4393.0, 5980.0), m_sbed],
        # Branch from SouthBed high panel left to Living Balcony Open Curtain
        [(4393.0, 5980.0), m_liv],
        # Stub from corridor spine down to Entrance 4K panel
        [(4443.4, 110.0), p_ent],
        # Central Corridor Main EIB Spine (Y=110) from SmartBox -> iPad -> Study 8K -> Corridor Sensor -> Master Door 8K -> Master Bed Low/High 8K -> 2x Master Open Curtains
        [(4680.0, 110.0), (IPAD_PT[0], 110.0), IPAD_PT, (IPAD_PT[0], 110.0), (-565.0, 110.0), p_study, (-565.0, 110.0),
         (s_corridor[0], 110.0), s_corridor, (s_corridor[0], 110.0), (-3933.0, 110.0), p_mbed_door, (-7037.0, 781.0),
         p_mbed_low, p_mbed_hi, (-7037.0, 4688.0), m_mbed_1, m_mbed_2],
        # South-East Branch (Dining): Spine -> Dining Sensor -> Dining 8K -> North Balcony Left & Right Rollers
        [(1175.9, 110.0), s_din, (1175.9, -4708.5), p_din, (63.0, -5980.0), m_din_l, m_din_r],
        # Central-South Branch (Guest Bath): Spine -> Guest Bath 4K -> Dry Sensor -> Wet Sensor
        [(-1217.0, 110.0), p_gbath, (-1772.6, -988.0), s_gbath_dry, (-1772.6, -3729.3), s_gbath_wet],
        # South-West Branch 1 (North Bed): Spine -> NorthBed Door 8K -> Bedside 8K -> NorthBed Roller
        [(-3517.0, 110.0), p_nbed_door, (-3517.0, -3042.1), p_nbed_bed, (-5317.0, -5260.0), m_nbed],
        # South-West Branch 2 (Master Bath): Master Bed Low Panel -> Master Bath 4K -> Master Bath Sensor
        [(-6903.0, 781.0), p_mbath, (-6191.8, -1192.1), s_mbath],
    ]

    return {"cat6": cat6_routes, "dali": dali_routes, "eib": eib_routes}


def build_p004_power_routes() -> tuple[list[tuple[float, float]], list[list[tuple[float, float]]]]:
    """Build P004 lighting power trunk routes: BVR 2*4 (Q -> SmartBox) + 4 parallel orange BV 2*2.5 feeders -> K1..K5."""
    # Main 4mm^2 feed from Q (6850, 650) -> SmartBox (4680, 980)
    bvr4 = [POWER_BOX, (6850.0, 980.0), SMART_BOX]

    # 4 neatly spaced parallel orthogonal orange 2*2.5 feeders (140mm lane spacing along central corridor!)
    feeders = [
        # Feeder 1: SmartBox -> K5 (South Bedroom)
        [SMART_BOX, (4680.0, 1680.0), AC_HATCHES["K5"]],
        # Feeder 2: SmartBox -> K4 (Living/Dining)
        [SMART_BOX, (4540.0, 980.0), (4540.0, -90.0), (1650.0, -90.0), AC_HATCHES["K4"]],
        # Feeder 3: SmartBox -> K3 (Study/GuestBath)
        [SMART_BOX, (4400.0, 980.0), (4400.0, -230.0), AC_HATCHES["K3"]],
        # Feeder 4: SmartBox -> K1 (Master) & branch to K2 (NorthBed)
        [SMART_BOX, (4260.0, 980.0), (4260.0, -370.0), (-5550.0, -370.0), AC_HATCHES["K1"]],
        [(-3680.0, -370.0), (-3680.0, -2300.0), AC_HATCHES["K2"]],
    ]
    return bvr4, feeders


def build_p006_strip_loops(plan: eng.ExtractedPlan) -> list[list[tuple[float, float]]]:
    """Build clean orthogonal cyan loop wires (RVV 3*0.75) connecting every High/Mid/Low/Wall LED strip to K1..K5."""
    loops: list[list[tuple[float, float]]] = []
    zone_idx: dict[str, int] = {k: 0 for k in AC_HATCHES}

    def _tap_of(item: tuple[str, float, float, float, float]) -> tuple[float, float]:
        kind, x0, y0, x1, y1 = item
        if kind == "RECT":
            # Tap nearest corner/edge midpoint toward zone hatch
            cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            z = assign_fixture_zone(cx, cy)
            kx, ky = AC_HATCHES[z]
            cands = [(0.5*(x0+x1), y0), (0.5*(x0+x1), y1), (x0, 0.5*(y0+y1)), (x1, 0.5*(y0+y1))]
            return min(cands, key=lambda p: abs(p[0]-kx) + abs(p[1]-ky))
        else:
            cx, cy = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            z = assign_fixture_zone(cx, cy)
            kx, ky = AC_HATCHES[z]
            return min([(x0, y0), (x1, y1), (cx, cy)], key=lambda p: abs(p[0]-kx) + abs(p[1]-ky))

    all_taps: list[tuple[float, float]] = []
    for arr in (plan.leds_high, plan.leds_mid, plan.leds_low):
        for it in arr:
            all_taps.append(_tap_of(it))
    # Also connect the 3 living room wall LEDs as one clean vertical bus to K4
    if plan.leds_wall:
        wall_sorted = sorted(plan.leds_wall, key=lambda p: -p[1])
        k4 = AC_HATCHES["K4"]
        loops.append(wall_sorted + [(wall_sorted[-1][0], k4[1] + 90.0), (k4[0], k4[1] + 90.0), k4])

    for tx, ty in all_taps:
        # Special clean routing for top Balcony long horizontal LED strip (Y ~ 5853): route cleanly along Living/Study gap X=-100 -> K4!
        if ty > 5400.0 and tx < 4200.0:
            k4 = AC_HATCHES["K4"]
            loops.append([(tx, ty), (-100.0, ty), (-100.0, k4[1] + 220.0), (k4[0], k4[1] + 220.0), k4])
            continue
        z = assign_fixture_zone(tx, ty)
        kx, ky = AC_HATCHES[z]
        idx = zone_idx[z]
        zone_idx[z] += 1
        # Small lane stagger so parallel cyan loops entering Ki sit neatly side-by-side (matching Shen Chenxiao P006!)
        off = (idx - 1) * 75.0
        if abs(tx - kx) > abs(ty - ky):
            via_y = ky + off
            loops.append([(tx, ty), (tx, via_y), (kx, via_y), (kx, ky)])
        else:
            via_x = kx + off
            loops.append([(tx, ty), (via_x, ty), (via_x, ky), (kx, ky)])

    return loops


def draw_p002_system_diagram(b: ScxDrawingBuilder, ox: float) -> None:
    """Draw 100% custom Shen-Chenxiao-style KNX System Diagram (P002) strictly tailored to Longxiwan 11-2-803 BOM."""
    # Top-left: Strong Power Box -> BVR 2*4 -> 2P Leakage Breaker -> Main Switch (generous left margin >= 1800!)
    b.place_block("SCX_POWER_BOX", ox + 2950.0, 16650.0, sx=5.0, layer="SCX-设备-智能点位")
    b.place_block("SCX_MOD_2P_VIGI", ox + 2750.0, 11350.0, sx=20.4, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 1220.0, 11350.0, "照明\\P单片漏保", height=220.0, attach=5, color=7, bold=True)
    b.place_block("SCX_MOD_BREAKER_MAIN", ox + 5550.0, 13700.0, sx=1.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 6420.0, 13700.0, "照明总开", height=205.0, attach=4, color=7)

    # Strong Box -> 2P Breaker (BVR 2*4: Blue N + Red L)
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 15980.0), (ox + 2450.0, 12280.0)], color=5, const_width=24.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 15980.0), (ox + 3050.0, 12280.0)], color=1, const_width=24.0)
    b.add_mtext("SCX-图例与文字", ox + 2280.0, 14350.0, "BVR 1*4 零线", height=185.0, attach=6, color=5)
    b.add_mtext("SCX-图例与文字", ox + 3200.0, 14350.0, "BVR 1*4 火线", height=185.0, attach=4, color=1)

    # 2P Breaker -> Main Switch (2.5mm^2 N & L)
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 10420.0), (ox + 2450.0, 9150.0), (ox + 4450.0, 9150.0), (ox + 4450.0, 15600.0), (ox + 5350.0, 15600.0), (ox + 5350.0, 14630.0)], color=5, const_width=22.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 10420.0), (ox + 3050.0, 9600.0), (ox + 4850.0, 9600.0), (ox + 4850.0, 15250.0), (ox + 5750.0, 15250.0), (ox + 5750.0, 14630.0)], color=1, const_width=22.0)

    # Main Switch -> Top-Right Box 1 (DALI-2 Dimming Lights & Ceiling LED Strips via K1-K5)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 15600.0), (ox + 11500.0, 15600.0), (ox + 11500.0, 14100.0), (ox + 13150.0, 14100.0)], color=5, const_width=22.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 15250.0), (ox + 11100.0, 15250.0), (ox + 11100.0, 13750.0), (ox + 13150.0, 13750.0)], color=1, const_width=22.0)
    b.add_mtext("SCX-图例与文字", ox + 8450.0, 15920.0, "BV 1*2.5平方 零线", height=190.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 8450.0, 14920.0, "BV 1*2.5平方 火线", height=190.0, attach=5, color=1)

    # AC Hatch K1-K5 junction symbol
    b.place_block("SCX_AC_HATCH", ox + 13550.0, 13920.0, sx=1.85, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 13550.0, 12850.0, "空调检修口(K1-K5)", height=165.0, attach=2, color=1)

    # --- GREEN BOX 1: DALI-2 调光照明与吊顶灯带 (Top Right) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 12800.0), (ox + 22950.0, 12800.0), (ox + 22950.0, 16250.0), (ox + 15700.0, 16250.0)], closed=True, color=3, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 15980.0, "DALI-2 双色温调光（射灯48 / 格栅3 / 吊顶灯带20驱）", height=175.0, attach=1, color=3, bold=True)
    # 1*1.5 N/L from K -> Box 1
    b.add_lwpoly("SCX-图例与文字", [(ox + 13950.0, 14100.0), (ox + 22100.0, 14100.0)], color=5, const_width=18.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13950.0, 13750.0), (ox + 22100.0, 13750.0)], color=1, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 14420.0, "BV 1*1.5 零", height=160.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 13450.0, "BV 1*1.5 火", height=160.0, attach=5, color=1)
    # DALI BUS 1 (2 lines) entering Box 1 bottom
    b.add_lwpoly("SCX-图例与文字", [(ox + 9700.0, 6250.0), (ox + 9700.0, 13350.0), (ox + 22100.0, 13350.0)], color=170, const_width=18.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 9950.0, 6250.0), (ox + 9950.0, 13150.0), (ox + 22100.0, 13150.0)], color=7, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 9450.0, 11400.0, "DALI总线1\\PRVVP 2*0.75屏蔽线", height=180.0, attach=6, color=170)
    # 4 representative DALI fixtures inside Box 1
    for fx, lbl in [(16750.0, "75射灯\\P(37只)"), (18550.0, "55射灯\\P(11只)"), (20350.0, "格栅灯\\P(3只)"), (22100.0, "吊顶灯带\\P(20驱)")]:
        b.add_circle("SCX-图例与文字", ox + fx, 14880.0, 340.0, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, 14880.0, lbl, height=130.0, attach=5, color=1)
        b.add_line("SCX-图例与文字", ox + fx - 120.0, 14540.0, ox + fx - 120.0, 14100.0, color=5)
        b.add_line("SCX-图例与文字", ox + fx - 40.0, 14540.0, ox + fx - 40.0, 13750.0, color=1)
        b.add_line("SCX-图例与文字", ox + fx + 40.0, 14540.0, ox + fx + 40.0, 13350.0, color=170)
        b.add_line("SCX-图例与文字", ox + fx + 120.0, 14540.0, ox + fx + 120.0, 13150.0, color=7)

    # --- GREEN BOX 2: 木作灯带 + 雷特 DR 开闭控制 (Middle Right) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 8850.0), (ox + 22950.0, 8850.0), (ox + 22950.0, 12150.0), (ox + 15700.0, 12150.0)], closed=True, color=3, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 11880.0, "木作柜体调光灯带（驱动×21）& 雷特DR开闭模块（×2）", height=175.0, attach=1, color=3, bold=True)
    # DALI BUS 2 from Module 2 -> Box 2
    b.add_lwpoly("SCX-图例与文字", [(ox + 11650.0, 6250.0), (ox + 11650.0, 9550.0), (ox + 21900.0, 9550.0)], color=170, const_width=18.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11900.0, 6250.0), (ox + 11900.0, 9350.0), (ox + 21900.0, 9350.0)], color=7, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 12150.0, 10750.0, "DALI总线2\\PRVVP 2*0.75屏蔽线", height=175.0, attach=4, color=170)
    # 220V branch to Box 2
    b.add_lwpoly("SCX-图例与文字", [(ox + 11500.0, 14100.0), (ox + 11500.0, 10150.0), (ox + 21900.0, 10150.0)], color=5, const_width=18.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11100.0, 13750.0), (ox + 11100.0, 9850.0), (ox + 21900.0, 9850.0)], color=1, const_width=18.0)
    # Inside Box 2: Wood LED Drivers + 2x LTECH DR Relays + Chandelier
    for fx, lbl in [(17100.0, "木作灯带\\P(21只驱)"), (19400.0, "餐厅吊灯\\P(DR开闭)")]:
        b.add_circle("SCX-图例与文字", ox + fx, 10950.0, 340.0, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, 10950.0, lbl, height=130.0, attach=5, color=1)
        b.add_line("SCX-图例与文字", ox + fx - 90.0, 10610.0, ox + fx - 90.0, 10150.0, color=5)
        b.add_line("SCX-图例与文字", ox + fx - 30.0, 10610.0, ox + fx - 30.0, 9850.0, color=1)
        b.add_line("SCX-图例与文字", ox + fx + 30.0, 10610.0, ox + fx + 30.0, 9550.0, color=170)
        b.add_line("SCX-图例与文字", ox + fx + 90.0, 10610.0, ox + fx + 90.0, 9350.0, color=7)
    b.place_block("SCX_MOD_DR_RELAY", ox + 21750.0, 10850.0, sx=16.0, layer="SCX-设备-智能点位")
    b.add_line("SCX-图例与文字", ox + 21650.0, 10410.0, ox + 21650.0, 10150.0, color=5)
    b.add_line("SCX-图例与文字", ox + 21850.0, 10410.0, ox + 21850.0, 9550.0, color=170)

    # --- BOTTOM-LEFT GREEN BOX: 智能机柜核心模块排 (Matech Q-54+) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 4950.0, 4650.0), (ox + 14950.0, 4650.0), (ox + 14950.0, 6750.0), (ox + 4950.0, 6750.0)], closed=True, color=3, const_width=18.0)
    # Place title cleanly ABOVE the 220V power feeder lines so ZERO wires strike through it!
    b.add_mtext("SCX-图例与文字", ox + 5950.0, 7700.0, "智能机柜（Matech 米勒铂金 Q-54+）", height=195.0, attach=1, color=3, bold=True)
    mods = [
        (5950.0, "KNX电源\\PHDL M/P960.1"),
        (7850.0, "辅助电源24V\\PHDR-100-24N"),
        (9800.0, "DALI模块1\\PHDL M/DALI.1.03C"),
        (11750.0, "DALI模块2\\PHDL M/DALI.1.03C"),
        (13750.0, "KNX融合网关\\PYcznwl AI"),
    ]
    for mx, mlbl in mods:
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 780.0, 4920.0), (ox + mx + 780.0, 4920.0), (ox + mx + 780.0, 6250.0), (ox + mx - 780.0, 6250.0)], closed=True, color=3, const_width=14.0)
        b.add_mtext("SCX-图例与文字", ox + mx, 5600.0, mlbl, height=150.0, attach=5, color=7, bold=True)

    # 220V power from Main Switch -> Cabinet Modules (Blue N & Red L)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 12770.0), (ox + 5350.0, 7200.0), (ox + 13550.0, 7200.0)], color=5, const_width=20.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 12770.0), (ox + 5750.0, 6950.0), (ox + 13950.0, 6950.0)], color=1, const_width=20.0)
    for mx, _ in mods:
        b.add_line("SCX-图例与文字", ox + mx - 200.0, 7200.0, ox + mx - 200.0, 6250.0, color=5)
        b.add_line("SCX-图例与文字", ox + mx + 200.0, 6950.0, ox + mx + 200.0, 6250.0, color=1)
    # Weak box CAT6 -> Ycznwl AI Gateway (positioned cleanly ABOVE bottom 220V lines!)
    b.place_block("SCX_WEAK_BOX", ox + 13750.0, 2900.0, sx=2.9, layer="SCX-设备-智能点位")
    b.add_lwpoly("SCX-图例与文字", [(ox + 13750.0, 3300.0), (ox + 13750.0, 4920.0)], color=170, ltype="CAT6_LINE", ltscale=1.6, const_width=20.0)
    b.add_mtext("SCX-图例与文字", ox + 13950.0, 3650.0, "CAT6网线入机箱", height=160.0, attach=4, color=170)

    # KNX EIB Bus (Red + Black paired lines from KNX PSU across modules -> Box 3 & Box 4)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5850.0, 4920.0), (ox + 5850.0, 4150.0), (ox + 22150.0, 4150.0)], color=1, const_width=18.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 6050.0, 4920.0), (ox + 6050.0, 3950.0), (ox + 22350.0, 3950.0)], color=7, const_width=18.0)
    for mx in (9750.0, 11700.0, 13650.0):
        b.add_line("SCX-图例与文字", ox + mx - 80.0, 4920.0, ox + mx - 80.0, 4150.0, color=1)
        b.add_line("SCX-图例与文字", ox + mx + 80.0, 4920.0, ox + mx + 80.0, 3950.0, color=7)
    # 24V AUX Bus (Yellow from Aux PSU)
    b.add_lwpoly("SCX-图例与文字", [(ox + 7850.0, 4920.0), (ox + 7850.0, 3550.0), (ox + 13350.0, 3550.0), (ox + 13350.0, 4920.0)], color=2, const_width=16.0)
    b.add_mtext("SCX-图例与文字", ox + 9800.0, 3300.0, "24V辅助供电 + EIB四芯屏蔽总线", height=175.0, attach=2, color=100)

    # --- LOWER-RIGHT GREEN BOX 3: 开关面板 / 传感器 / iPad ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 4550.0), (ox + 22950.0, 4550.0), (ox + 22950.0, 8150.0), (ox + 15700.0, 8150.0)], closed=True, color=3, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 7850.0, "KNX 智能面板 / 人体存在传感器 / iPad 上墙交互", height=180.0, attach=1, color=3, bold=True)
    devs_box3 = [
        ("SCX_KNX_PANEL", 16650.0, 6150.0, 4.6, "4键面板×3"),
        ("SCX_KNX_PANEL_8", 18450.0, 6150.0, 4.2, "8键面板×10"),
        ("SCX_PRESENCE_SENSOR", 20300.0, 6150.0, 2.2, "人在传感器×6"),
        ("SCX_IPAD_WALL", 22050.0, 6150.0, 2.2, "iPad上墙×1"),
    ]
    for blk, dx, dy, sc, lbl in devs_box3:
        b.place_block(blk, ox + dx, dy, sx=sc, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox + dx, 7050.0, lbl, height=160.0, attach=2, color=7)
        b.add_line("SCX-图例与文字", ox + dx - 60.0, 5650.0, ox + dx - 60.0, 4150.0, color=1)
        b.add_line("SCX-图例与文字", ox + dx + 60.0, 5650.0, ox + dx + 60.0, 3950.0, color=7)

    # --- BOTTOM-RIGHT GREEN BOX 4: KNX 智能遮阳系统 (3 开合帘 + 4 卷帘) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 1150.0), (ox + 22950.0, 1150.0), (ox + 22950.0, 3550.0), (ox + 15700.0, 3550.0)], closed=True, color=3, const_width=18.0)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 3320.0, "KNX 智能窗帘电机（EIB总线直控 + 预留220V电源）", height=175.0, attach=1, color=3, bold=True)
    b.place_block("SCX_OPEN_CURTAIN_MOTOR", ox + 17750.0, 2280.0, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 17750.0, 1650.0, "HDL开合帘电机×3", height=160.0, attach=2, color=7)
    b.place_block("SCX_ROLLER_MOTOR", ox + 21050.0, 2280.0, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 21050.0, 1650.0, "HDL卷帘电机×4", height=160.0, attach=2, color=7)
    # 220V power from 2P Breaker bottom cleanly BELOW Weak Box -> Curtain Box 4!
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 9150.0), (ox + 2450.0, 1850.0), (ox + 16500.0, 1850.0), (ox + 16500.0, 2150.0), (ox + 21050.0, 2150.0)], color=5, const_width=18.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 9600.0), (ox + 3050.0, 2050.0), (ox + 16750.0, 2050.0), (ox + 16750.0, 2380.0), (ox + 21050.0, 2380.0)], color=1, const_width=18.0)
    # KNX Bus tap down cleanly from EIB bus into Curtain Box 4 motors (right of title!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 18350.0, 4150.0), (ox + 18350.0, 2400.0)], color=1, const_width=14.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 21650.0, 3950.0), (ox + 21650.0, 2400.0)], color=7, const_width=14.0)


def render_route_previews(plan: eng.ExtractedPlan, plan_segs, ceil_segs) -> None:
    """Fast 1-second PIL visual pre-check of P003..P007 orthogonal wiring before touching AutoCAD."""
    from PIL import Image, ImageDraw

    W, H = 1800, 1500
    S = 0.105
    OX, OY = W / 2, H / 2

    def tp(p: tuple[float, float]) -> tuple[float, float]:
        return (OX + p[0] * S, OY - p[1] * S)

    def _base(segs):
        im = Image.new("RGB", (W, H), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        for x1, y1, x2, y2 in segs:
            dr.line([tp((x1, y1)), tp((x2, y2))], fill=(185, 185, 185), width=1)
        return im, dr

    # P003 Preview
    im, dr = _base(plan_segs)
    r3 = build_p003_routes(plan)
    for path in r3["cat6"]:
        dr.line([tp(p) for p in path], fill=(0, 150, 220), width=3)
    for path in r3["dali"]:
        dr.line([tp(p) for p in path], fill=(30, 60, 220), width=3)
    for path in r3["eib"]:
        dr.line([tp(p) for p in path], fill=(0, 185, 60), width=3)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x-9, y-9, x+9, y+9], outline=(220, 0, 0), width=2)
    for p in plan.panels:
        x, y = tp((p.x, p.y))
        dr.rectangle([x-6, y-6, x+6, y+6], fill=(0, 200, 220))
    for s in plan.sensors:
        x, y = tp(s)
        dr.ellipse([x-6, y-6, x+6, y+6], fill=(220, 40, 40))
    for m in CURTAIN_MOTORS:
        x, y = tp(m["pt"])
        dr.rectangle([x-8, y-4, x+8, y+4], fill=(200, 50, 180))
    im.save(SCRATCH_DIR / "preview_P003.png")

    # P005 Preview
    im, dr = _base(ceil_segs)
    zchains = build_p005_zone_chains(plan)
    for k, branches in zchains.items():
        for br in branches:
            dr.line([tp(p) for p in br], fill=(245, 120, 0), width=3)
            dr.line([tp(p) for p in _offset_ortho_path(br, 95.0, 95.0)], fill=(30, 60, 220), width=2)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x-9, y-9, x+9, y+9], outline=(220, 0, 0), width=2)
    im.save(SCRATCH_DIR / "preview_P005.png")

    # P006 Preview
    im, dr = _base(ceil_segs)
    for arr in (plan.leds_high, plan.leds_mid, plan.leds_low):
        for kind, x0, y0, x1, y1 in arr:
            if kind == "RECT":
                p1, p2 = tp((x0, y0)), tp((x1, y1))
                dr.rectangle([min(p1[0],p2[0]), min(p1[1],p2[1]), max(p1[0],p2[0]), max(p1[1],p2[1])], outline=(230, 0, 0), width=2)
            else:
                dr.line([tp((x0, y0)), tp((x1, y1))], fill=(230, 0, 0), width=2)
    for loop in build_p006_strip_loops(plan):
        dr.line([tp(p) for p in loop], fill=(0, 190, 200), width=2)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x-9, y-9, x+9, y+9], outline=(220, 0, 0), width=2)
    im.save(SCRATCH_DIR / "preview_P006.png")
    print(f"Saved pre-flight route previews to {SCRATCH_DIR}/preview_P003/P005/P006.png")


def close_if_open(server_mod, name: str) -> None:
    try:
        docs = server_mod.autocad_drawings()
        if name in docs:
            server_mod.autocad_switch_drawing(name)
            server_mod.autocad_file("close")
            for _ in range(5):
                time.sleep(0.6)
                dlg = server_mod.autocad_dialog()
                if dlg and ("不保存" in dlg or "保存" in dlg):
                    server_mod.autocad_dialog("不保存")
                    time.sleep(0.6)
                    break
    except Exception:
        pass


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--preview-only", action="store_true")
    args = ap.parse_args()

    print("1. Preparing crisp Shen Chenxiao greyscale/colored bases & extracting Longxiwan Proposal PDF...")
    prepare_scx_base_lsps()
    plan_segs = eng.parse_cad_segments(PLAN_V4_LSP, ORIG_PLAN_CX, ORIG_PLAN_CY)
    ceil_segs = eng.parse_cad_segments(CEIL_V4_LSP, ORIG_CEIL_CX, ORIG_CEIL_CY)
    plan = eng.extract_longxiwan_proposal(PROPOSAL_PDF, ceil_segs, plan_segs=plan_segs)
    light_dims = eng.compute_light_dimensions(plan, ceil_segs)
    outer_dims = json.loads(OUTER_DIMS_JSON.read_text(encoding="utf-8"))
    print(
        f"   Extracted BOM: 75射灯={len(plan.spots_75)}, 55射灯={len(plan.spots_55)}, 格栅灯={len(plan.grilles)}, "
        f"吊灯={len(plan.chandeliers)}, 面板={len(plan.panels)}, 传感器={len(plan.sensors)}, "
        f"窗帘电机={len(CURTAIN_MOTORS)}, 灯带=(高{len(plan.leds_high)}+中{len(plan.leds_mid)}+低{len(plan.leds_low)}+木作{len(plan.leds_wood)}+立面{len(plan.leds_wall)}), "
        f"定位尺寸={len(light_dims)}"
    )

    if args.preview_only:
        render_route_previews(plan, plan_segs, ceil_segs)
        return

    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    import server  # noqa: E402
    from cad_engine import RigvonCadSession  # noqa: E402

    # Dismiss any stray dialog before starting
    for _ in range(3):
        dlg = server.autocad_dialog()
        if not dlg or "no dialog" in dlg.lower():
            break
        for btn in ("不保存", "取消", "关闭", "确定"):
            if btn in dlg:
                server.autocad_dialog(btn)
                time.sleep(0.5)
                break

    work_name = "_lxw_scx_work.dwg"
    close_if_open(server, work_name)
    close_if_open(server, OUT_DWG.name)

    sess = RigvonCadSession(work_name=work_name, keep_focus=True)
    sess.work_dwg.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, sess.work_dwg)
    os.chmod(sess.work_dwg, 0o644)

    print("2. Opening clean Shen Chenxiao master template:", server.autocad_target(str(sess.work_dwg)))

    # Load all 8 custom linetypes + register all 12 new custom SCX blocks!
    stage_lin = STAGES / "rigvon_scx.lin"
    shutil.copy2(LIN_FILE, stage_lin)
    lin_s = str(stage_lin).replace("\\", "/")

    custom_blk_lsp = STAGES / "lxw_scx_custom_blocks.lsp"
    custom_blk_lsp.write_text(
        '(setvar "CMDECHO" 0)\n'
        '(setvar "EXPERT" 5)\n'
        + build_all_custom_blocks_lisp()
        + '\n"custom_blocks_ok"\n',
        encoding="utf-8",
    )
    cblk_s = str(custom_blk_lsp).replace("\\", "/")

    init_lisp = f"""
    (setvar "CMDECHO" 0)
    (setvar "OSMODE" 0)
    (setvar "ATTDIA" 0)
    (setvar "ATTREQ" 0)
    (setvar "EXPERT" 5)
    (setq _ss_w (ssget "X" '((410 . "Model")))) (if _ss_w (command "_.ERASE" _ss_w ""))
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
    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    "init_ok"
    """
    print("3. Loaded 8 custom linetypes + 12 new SCX-style blocks:", server.run_lisp(init_lisp, timeout=120))

    # Build the 4 modular Longxiwan architectural base blocks cleanly!
    n_pg = sess.build_base_block_from_lsp("LXW_SCX_PLAN_GREY", PLAN_GREY_LSP, (ORIG_PLAN_CX, ORIG_PLAN_CY))
    n_cg = sess.build_base_block_from_lsp("LXW_SCX_CEIL_GREY", CEIL_GREY_LSP, (ORIG_CEIL_CX, ORIG_CEIL_CY))
    n_cc = sess.build_base_block_from_lsp("LXW_SCX_CEIL_COLOR", CEIL_COLOR_LSP, (ORIG_CEIL_CX, ORIG_CEIL_CY))
    # Build outer dimensions block (crisp grey dim lines + black readable numbers!)
    n_od = sess.build_outer_dims_block("LXW_SCX_OUTER_DIMS", outer_dims, layer="SCX-标注-灯具定位")
    print(f"4. Built modular architectural bases: PLAN_GREY({n_pg}), CEIL_GREY({n_cg}), CEIL_COLOR({n_cc}), OUTER_DIMS({n_od})")

    # --- Queue ALL 9 Sheets (P000..P008) cleanly via ScxDrawingBuilder ---
    b = ScxDrawingBuilder(sess)

    # P000 封面
    b.draw_cover_sheet(0.0, 0.0, PROJECT_NAME, DESIGNER, REVIEWER, COVER_DATE, PHONE)

    # P001 KNX模块排布图 (Matech 米勒铂金 Q-54+ 1:1 DIN Rail Layout!)
    ox1 = 1 * SHEET_PITCH_X
    b.draw_sheet_frame(ox1, 0.0, PROJECT_NAME, "KNX模块排布图", "P001", DRAW_DATE, DESIGNER, REVIEWER)
    b.place_block("SCX_CABINET_3ROW", ox1 + 12632.4, 9173.0, sx=21.083916, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox1 + 12632.4, 17350.0, "智能机柜：Matech 米勒铂金 Q-54+（三排54位DIN导轨箱）", height=260.0, attach=5, color=7, bold=True)
    p1_row1 = [
        ("SCX_MOD_2P_VIGI", 8828.0, "照明单片漏保"),
        ("SCX_MOD_MEANWELL_24V", 10378.0, "24V辅助电源\\PHDR-100-24N"),
        ("SCX_MOD_HDL_KNX_PSU", 11928.0, "KNX电源模块\\PHDL M/P960.1"),
        ("SCX_MOD_HDL_DALI", 13446.0, "DALI调光模块1\\PHDL M/DALI.1.03C"),
        ("SCX_MOD_HDL_DALI", 14964.0, "DALI调光模块2\\PHDL M/DALI.1.03C"),
        ("SCX_MOD_YCZNWL_GW", 16462.0, "KNX融合网关\\PYcznwl AI"),
    ]
    for blk, mx, lbl in p1_row1:
        b.place_block(blk, ox1 + mx, 12328.4, sx=21.083916, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox1 + mx, 12328.4 - 1150.0, lbl, height=118.0, attach=2, color=1, bold=True)
    # Row 2: 2x LTECH DR Switching Modules + spare DIN rail note
    for mx, lbl in [(9150.0, "开闭模块1\\P雷特 DR"), (10550.0, "开闭模块2\\P雷特 DR")]:
        b.place_block("SCX_MOD_DR_RELAY", ox1 + mx, 8741.4, sx=21.083916, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox1 + mx, 8741.4 - 800.0, lbl, height=118.0, attach=2, color=1, bold=True)
    b.add_mtext("SCX-图例与文字", ox1 + 14550.0, 8741.4, "预留 DIN 导轨扩展位", height=200.0, attach=5, color=8)
    b.add_mtext("SCX-图例与文字", ox1 + 12632.4, 5154.4, "预留 DIN 导轨扩展位（电源/弱电理线区）", height=200.0, attach=5, color=8)
    b.add_mtext(
        "SCX-图例与文字",
        ox1 + 12632.4,
        1250.0,
        "注：全屋共89只雷特DALI驱动（48射灯驱动+20吊顶灯带驱动+21木作灯带驱动），均分接入DALI调光模块1/2双总线。",
        height=190.0,
        attach=5,
        color=7,
    )

    # P002 KNX设备系统图
    ox2 = 2 * SHEET_PITCH_X
    b.draw_sheet_frame(ox2, 0.0, PROJECT_NAME, "KNX设备系统图", "P002", DRAW_DATE, DESIGNER, REVIEWER)
    draw_p002_system_diagram(b, ox2)

    # Helper to place base + outer dims + subtle room names on floorplan sheets
    def _place_base(ox: float, blk: str, show_rooms: bool = False) -> None:
        b.place_block(blk, ox + PLAN_CX, PLAN_CY, sx=PLAN_S, layer="SCX-底图-灰阶")
        b.place_block("LXW_SCX_OUTER_DIMS", ox + PLAN_CX, PLAN_CY, sx=PLAN_S, layer="SCX-标注-灯具定位")
        if show_rooms:
            room_tweaks = {"客卫": (-1950.0, -2520.0), "玄关": (5450.0, -320.0)}
            for rname, rx, ry in plan.room_labels:
                rx2, ry2 = room_tweaks.get(rname, (rx, ry))
                px, py = _pt(ox, rx2, ry2)
                b.add_mtext("SCX-图例与文字", px, py, rname, height=195.0, attach=5, color=8)

    # P003 KNX设备布线图
    ox3 = 3 * SHEET_PITCH_X
    b.draw_sheet_frame(ox3, 0.0, PROJECT_NAME, "KNX设备布线图", "P003", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox3, "LXW_SCX_PLAN_GREY", show_rooms=True)
    b.draw_left_legend(
        ox3,
        0.0,
        [
            {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 16250.0, "label": "智能机箱（预留网线）"},
            {"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "y": 14950.0, "label": "弱电箱（引CAT6入机箱）"},
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 13600.0, "label": "空调检修口（K1-K5）"},
            {"kind": "block", "block": "SCX_KNX_PANEL", "scale": 3.80, "y": 12250.0, "label": "KNX 4键智能面板（3块）"},
            {"kind": "block", "block": "SCX_KNX_PANEL_8", "scale": 3.60, "y": 10900.0, "label": "KNX 8键智能面板（10块）"},
            {"kind": "block", "block": "SCX_OPEN_CURTAIN_MOTOR", "scale": 2.00, "rot": 0.0, "y": 9550.0, "label": "开合帘电机（3台）"},
            {"kind": "block", "block": "SCX_ROLLER_MOTOR", "scale": 2.00, "rot": 0.0, "y": 8250.0, "label": "卷帘电机（4台）"},
            {"kind": "block", "block": "SCX_PRESENCE_SENSOR", "scale": 1.45, "y": 6900.0, "label": "人在传感器（6只）", "color": 252},
            {"kind": "block", "block": "SCX_IPAD_WALL", "scale": 2.00, "y": 5550.0, "label": "iPad上墙套件（1套）"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.20, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4050.0, "label": "Dali通讯线 RVVP 2*0.75"},
            {"kind": "wire", "layer": "SCX-布线-KNX通讯线", "color": 100, "ltype": "EIB", "ltscale": 0.20, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3000.0, "label": "KNX通讯线 EIB四芯屏蔽"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 150, "ltype": "CAT6_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1950.0, "label": "六类网线 CAT6"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    # Place P003 routes first (under devices so icons stay razor-sharp!)
    r3 = build_p003_routes(plan)
    for path in r3["cat6"]:
        b.add_lwpoly("SCX-布线-DALI通讯线", _pts(ox3, path), color=150, ltype="CAT6_LINE", ltscale=1.6, const_width=20.0)
    for path in r3["dali"]:
        b.add_lwpoly("SCX-布线-DALI通讯线", _pts(ox3, path), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.20, const_width=20.0)
    for path in r3["eib"]:
        b.add_lwpoly("SCX-布线-KNX通讯线", _pts(ox3, path), color=100, ltype="EIB", ltscale=0.20, const_width=20.0)
    # Place P003 devices
    sx_b, sy_b = _pt(ox3, *SMART_BOX)
    b.place_block("SCX_SMART_BOX", sx_b, sy_b, sx=0.88, layer="SCX-设备-智能点位")
    wx_b, wy_b = _pt(ox3, *WEAK_BOX)
    b.place_block("SCX_WEAK_BOX", wx_b, wy_b, sx=0.88, rot=math.pi / 2, layer="SCX-设备-智能点位")
    ix_b, iy_b = _pt(ox3, *IPAD_PT)
    b.place_block("SCX_IPAD_WALL", ix_b, iy_b, sx=1.15, layer="SCX-设备-智能点位")
    for k, kpt in AC_HATCHES.items():
        kx, ky = _pt(ox3, *kpt)
        b.place_block("SCX_AC_HATCH", kx, ky, sx=0.95, layer="SCX-设备-智能点位")
    for p in plan.panels:
        px, py = _pt(ox3, p.x, p.y)
        is_4k = p.room in FOUR_KEY_ROOMS
        blk = "SCX_KNX_PANEL" if is_4k else "SCX_KNX_PANEL_8"
        sc = 2.05 if is_4k else 1.85
        b.place_block(blk, px, py, sx=sc, rot=p.rotation, layer="SCX-设备-智能点位")
    for s in plan.sensors:
        sx, sy = _pt(ox3, *s)
        b.place_block("SCX_PRESENCE_SENSOR", sx, sy, sx=0.95, layer="SCX-设备-智能点位", color=252)
        b.add_mtext("SCX-图例与文字", sx, sy - 230.0, "人在传感器", height=115.0, attach=2, color=1)
    for m in CURTAIN_MOTORS:
        mx, my = _pt(ox3, *m["pt"])
        blk = "SCX_OPEN_CURTAIN_MOTOR" if m["kind"] == "open" else "SCX_ROLLER_MOTOR"
        b.place_block(blk, mx, my, sx=1.05, rot=m["rot"], layer="SCX-设备-智能点位")

    # P004 照明电源布线图
    ox4 = 4 * SHEET_PITCH_X
    b.draw_sheet_frame(ox4, 0.0, PROJECT_NAME, "照明电源布线图", "P004", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox4, "LXW_SCX_PLAN_GREY", show_rooms=True)
    b.draw_left_legend(
        ox4,
        0.0,
        [
            {"kind": "block", "block": "SCX_POWER_BOX", "scale": 1.65, "y": 7250.0, "label": "强电箱（原建筑Q）"},
            {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 5850.0, "label": "智能机箱（Q-54+）"},
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 4450.0, "label": "空调检修口（K1-K5）"},
            {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 1, "ltype": "BVR2X4_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3100.0, "label": "照明主进线 BVR 2*4"},
            {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 30, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1950.0, "label": "照明电源零火线 BV 2*2.5"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=210.0,
    )
    bvr4, feeders = build_p004_power_routes()
    b.add_lwpoly("SCX-布线-照明电源2.5", _pts(ox4, bvr4), color=1, ltype="BVR2X4_LINE", ltscale=1.6, const_width=22.0)
    for fd in feeders:
        b.add_lwpoly("SCX-布线-照明电源2.5", _pts(ox4, fd), color=30, ltype="Continuous", const_width=20.0)
    qx, qy = _pt(ox4, *POWER_BOX)
    b.place_block("SCX_POWER_BOX", qx, qy, sx=0.95, layer="SCX-设备-智能点位")
    sx4, sy4 = _pt(ox4, *SMART_BOX)
    b.place_block("SCX_SMART_BOX", sx4, sy4, sx=0.88, layer="SCX-设备-智能点位")
    for k, kpt in AC_HATCHES.items():
        kx, ky = _pt(ox4, *kpt)
        b.place_block("SCX_AC_HATCH", kx, ky, sx=0.95, layer="SCX-设备-智能点位")

    # P005 灯具布线图
    ox5 = 5 * SHEET_PITCH_X
    b.draw_sheet_frame(ox5, 0.0, PROJECT_NAME, "灯具布线图", "P005", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox5, "LXW_SCX_CEIL_GREY", show_rooms=False)
    b.draw_left_legend(
        ox5,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 8750.0, "label": "空调检修口（K1-K5）"},
            {"kind": "block", "block": "SCX_SPOT_75", "scale": 2.40, "y": 7450.0, "label": "75射灯（37只）"},
            {"kind": "block", "block": "SCX_SPOT_55", "scale": 2.60, "y": 6250.0, "label": "55射灯（11只）"},
            {"kind": "block", "block": "SCX_MAG_GRILLE", "scale": 1.25, "rot": math.pi / 2, "y": 5050.0, "label": "磁吸格栅灯（3只）"},
            {"kind": "block", "block": "SCX_CHANDELIER", "scale": 1.05, "y": 3850.0, "label": "餐厅吊灯（1盏）"},
            {"kind": "wire", "layer": "SCX-布线-照明电源1.5", "color": 30, "ltype": "BV2X1.5_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2550.0, "label": "照明电源零火线 BV 2*1.5"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.22, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1450.0, "label": "Dali通讯线 RVVP 2*0.75"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    zchains = build_p005_zone_chains(plan)
    for k, branches in zchains.items():
        for br in branches:
            # Orange BV 2*1.5 + parallel offset (+95, +95) Deep Blue DALI RVVSP2*1.5!
            b.add_lwpoly("SCX-布线-照明电源1.5", _pts(ox5, br), color=30, ltype="BV2X1.5_LINE", ltscale=1.60, const_width=20.0)
            b.add_lwpoly("SCX-布线-DALI通讯线", _pts(ox5, _offset_ortho_path(br, 95.0, 95.0)), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.22, const_width=20.0)
    for k, kpt in AC_HATCHES.items():
        kx, ky = _pt(ox5, *kpt)
        b.place_block("SCX_AC_HATCH", kx, ky, sx=0.95, layer="SCX-设备-智能点位")
    for x, y in plan.spots_75:
        b.place_block("SCX_SPOT_75", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")
    for x, y in plan.spots_55:
        b.place_block("SCX_SPOT_55", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")
    for x, y, _, _ in plan.grilles:
        b.place_block("SCX_MAG_GRILLE", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")
    for x, y in plan.chandeliers:
        b.place_block("SCX_CHANDELIER", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")

    # P006 吊顶灯带布线图
    ox6 = 6 * SHEET_PITCH_X
    b.draw_sheet_frame(ox6, 0.0, PROJECT_NAME, "吊顶灯带布线图", "P006", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox6, "LXW_SCX_CEIL_GREY", show_rooms=False)
    b.draw_left_legend(
        ox6,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 5450.0, "label": "空调检修口（驱动检修位）"},
            {"kind": "block", "block": "SCX_WALL_LIGHT_STRIP", "scale": 1.45, "y": 4150.0, "label": "立面灯带点位（3处）"},
            {"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2950.0, "label": "高位/中位/低位灯带 LED"},
            {"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 130, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1850.0, "label": "灯带回路线 RVV 3*0.75"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    # Cyan orthogonal loops first
    for loop in build_p006_strip_loops(plan):
        b.add_lwpoly("SCX-布线-灯带回路线", _pts(ox6, loop), color=130, ltype="Continuous", const_width=20.0)
    # Red LED_LINE high/mid/low light strips
    for arr in (plan.leds_high, plan.leds_mid, plan.leds_low):
        for kind, x0, y0, x1, y1 in arr:
            if kind == "RECT":
                p1, p2, p3, p4 = _pt(ox6, x0, y0), _pt(ox6, x1, y0), _pt(ox6, x1, y1), _pt(ox6, x0, y1)
                b.add_lwpoly("SCX-灯带-吊顶与木作", [p1, p2, p3, p4], closed=True, color=1, ltype="LED_LINE", ltscale=1.2, const_width=0.0)
            else:
                p1, p2 = _pt(ox6, x0, y0), _pt(ox6, x1, y1)
                b.add_line("SCX-灯带-吊顶与木作", p1[0], p1[1], p2[0], p2[1], color=1, ltype="LED_LINE", ltscale=1.2)
    # 3 Wall LED strips
    for wx, wy in plan.leds_wall:
        b.place_block("SCX_WALL_LIGHT_STRIP", *_pt(ox6, wx, wy), sx=1.0, layer="SCX-设备-智能点位", color=3)
    # Concise red annotations for mid/low/wall strips (placed cleanly in open room whitespace, zero overlap!)
    for lx, ly, txt in [
        (-6300.0, -2700.0, "主卫中/低位灯带"),
        (-1680.0, -1850.0, "客卫中/低位灯带"),
        (1150.0, 2650.0, "电视背景中/低位灯带"),
        (3050.0, 2400.0, "立面灯带×3 →"),
    ]:
        b.add_mtext("SCX-图例与文字", *_pt(ox6, lx, ly), txt, height=135.0, attach=5, color=1, bold=True)
    for k, kpt in AC_HATCHES.items():
        b.place_block("SCX_AC_HATCH", *_pt(ox6, *kpt), sx=0.95, layer="SCX-设备-智能点位")

    # P007 木作灯带布线图
    ox7 = 7 * SHEET_PITCH_X
    b.draw_sheet_frame(ox7, 0.0, PROJECT_NAME, "木作灯带布线图", "P007", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox7, "LXW_SCX_PLAN_GREY", show_rooms=True)
    b.draw_left_legend(
        ox7,
        0.0,
        [{"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3550.0, "label": "木作柜体灯带 LED"}],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=210.0,
    )
    b.add_mtext(
        "SCX-图例与文字",
        ox7 + 880.0,
        2550.0,
        "注：木作灯带预留220V照明电源\\P及Dali信号线（配雷特 SN-150-24-G2D\\P调光驱动×21只）",
        height=195.0,
        width=5400.0,
        attach=1,
        color=7,
    )
    for kind, x0, y0, x1, y1 in plan.leds_wood:
        p1, p2 = _pt(ox7, x0, y0), _pt(ox7, x1, y1)
        b.add_line("SCX-灯带-吊顶与木作", p1[0], p1[1], p2[0], p2[1], color=1, ltype="LED_LINE", ltscale=1.1)
    for lx, ly, txt in [
        (-5550.0, 3850.0, "← 主卧床头/衣柜灯带"),
        (-1950.0, 3650.0, "← 书房书柜灯带"),
        (-3950.0, -4550.0, "北次卧柜体灯带"),
        (1700.0, -5180.0, "餐边柜/厨柜灯带"),
        (5550.0, 420.0, "玄关柜灯带"),
        (5850.0, 5250.0, "南次卧衣柜/书桌灯带"),
    ]:
        b.add_mtext("SCX-图例与文字", *_pt(ox7, lx, ly), txt, height=138.0, attach=5, color=1, bold=True)

    # P008 灯具定位图
    ox8 = 8 * SHEET_PITCH_X
    b.draw_sheet_frame(ox8, 0.0, PROJECT_NAME, "灯具定位图", "P008", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox8, "LXW_SCX_CEIL_COLOR", show_rooms=False)
    b.draw_left_legend(
        ox8,
        0.0,
        [
            {"kind": "block", "block": "SCX_SPOT_75", "scale": 2.40, "y": 5850.0, "label": "75射灯（37只 12W）"},
            {"kind": "block", "block": "SCX_SPOT_55", "scale": 2.60, "y": 4650.0, "label": "55射灯（11只 9W）"},
            {"kind": "block", "block": "SCX_MAG_GRILLE", "scale": 1.25, "rot": math.pi / 2, "y": 3450.0, "label": "磁吸格栅灯（3只）"},
            {"kind": "block", "block": "SCX_CHANDELIER", "scale": 1.05, "y": 2250.0, "label": "餐厅吊灯（1盏）"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    for x, y in plan.spots_75:
        b.place_block("SCX_SPOT_75", *_pt(ox8, x, y), sx=1.05, layer="SCX-设备-智能点位")
    for x, y in plan.spots_55:
        b.place_block("SCX_SPOT_55", *_pt(ox8, x, y), sx=1.05, layer="SCX-设备-智能点位")
    for x, y, _, _ in plan.grilles:
        b.place_block("SCX_MAG_GRILLE", *_pt(ox8, x, y), sx=1.05, layer="SCX-设备-智能点位")
    for x, y in plan.chandeliers:
        b.place_block("SCX_CHANDELIER", *_pt(ox8, x, y), sx=1.05, layer="SCX-设备-智能点位")
    # Crisp millimeter positioning dimensions (ACI 44 warm amber, matching Shen Chenxiao P008!)
    for kind, rp1, rp2, rlpt, rtpt in light_dims:
        p1 = _pt(ox8, rp1[0], rp1[1])
        p2 = _pt(ox8, rp2[0], rp2[1])
        p_line = _pt(ox8, rlpt[0], rlpt[1])
        # Draw crisp architectural tick-style dimension lines + collision-free value text
        if kind == "H":
            ly = p_line[1]
            b.add_line("SCX-标注-灯具定位", p1[0], p1[1], p1[0], ly, color=44)
            b.add_line("SCX-标注-灯具定位", p2[0], p2[1], p2[0], ly, color=44)
            b.add_line("SCX-标注-灯具定位", p1[0], ly, p2[0], ly, color=44)
            for tx in (p1[0], p2[0]):
                b.add_line("SCX-标注-灯具定位", tx - 35.0, ly - 35.0, tx + 35.0, ly + 35.0, color=44)
            dist_mm = round(abs(rp2[0] - rp1[0]))
            if dist_mm >= 140:
                tx_p, ty_p = _pt(ox8, rtpt[0], rtpt[1]) if rtpt else (0.5 * (p1[0] + p2[0]), ly + 85.0)
                b.add_mtext("SCX-标注-灯具定位", tx_p, ty_p, str(dist_mm), height=110.0, attach=5, color=44)
        else:
            lx = p_line[0]
            b.add_line("SCX-标注-灯具定位", p1[0], p1[1], lx, p1[1], color=44)
            b.add_line("SCX-标注-灯具定位", p2[0], p2[1], lx, p2[1], color=44)
            b.add_line("SCX-标注-灯具定位", lx, p1[1], lx, p2[1], color=44)
            for ty in (p1[1], p2[1]):
                b.add_line("SCX-标注-灯具定位", lx - 35.0, ty - 35.0, lx + 35.0, ty + 35.0, color=44)
            dist_mm = round(abs(rp2[1] - rp1[1]))
            if dist_mm >= 140:
                tx_p, ty_p = _pt(ox8, rtpt[0], rtpt[1]) if rtpt else (lx - 85.0, 0.5 * (p1[1] + p2[1]))
                b.add_mtext("SCX-标注-灯具定位", tx_p, ty_p, str(dist_mm), height=110.0, attach=5, color=44, rot=math.pi / 2)

    print(f"5. Flushing {len(sess._forms)} native CAD entities into {work_name}...")
    created = sess.flush(chunk_size=180, regen=True)
    print(f"   Created {created}/{len(sess._forms)} entities cleanly!")

    server.run_lisp('(command "_.ZOOM" "_E") "zoom_ok"', timeout=60)

    pdf_jobs = []
    for idx, (sno, _) in enumerate(SHEET_TITLES):
        ox = idx * SHEET_PITCH_X
        w = 27131.65 if sno == "P000" else SHEET_W
        h = 19185.95 if sno == "P000" else SHEET_H
        pdf_jobs.append((OUT_PDF_DIR / f"{sno}.pdf", (ox, 0.0, ox + w, h)))

    print("6. Saving editable DWG & batch-exporting all 9 ISO A3 PDFs...")
    sess.save_and_export_batch(OUT_DWG, pdf_jobs, ctb="acad.ctb")
    print(f"   Saved editable DWG: {OUT_DWG} ({OUT_DWG.stat().st_size:,} bytes)")

    # 7. Merge all 9 ISO A3 PDFs into ONE bookmarked PDF
    merged = pymupdf.open()
    toc = []
    for idx, (sno, title) in enumerate(SHEET_TITLES, start=1):
        sp = OUT_PDF_DIR / f"{sno}.pdf"
        if sp.exists():
            src = pymupdf.open(sp)
            merged.insert_pdf(src)
            src.close()
            toc.append([1, f"{sno} {title}", idx])
            print(f"   PDF {sp.name}: {sp.stat().st_size:,} bytes")
    merged.set_toc(toc)
    OUT_MERGED_PDF.unlink(missing_ok=True)
    merged.save(str(OUT_MERGED_PDF), deflate=True, garbage=3)
    merged.close()
    print(f"7. Merged 9-page bookmarked ISO A3 PDF: {OUT_MERGED_PDF} ({OUT_MERGED_PDF.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

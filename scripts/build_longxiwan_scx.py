"""Full 沈晨笑标准版 (v2.1 — Human-Review Hardened) Construction Drawing Generator for 《珑玺湾 11-2-803》.

Inputs (100% genuine client materials):
  - Proposal PDF: samples/珑玺湾11-2-803（KNX方案）.pdf (fallback: ~/Desktop/...)
  - Renovation Original CAD: samples/longxiwan_orig.dwg (Plan + Ceiling + Strong/Weak Elec)
  - Master Template: templates/rigvon_scx_standard.dwg (24 SCX_* blocks + 8 custom linetypes)
  - Custom SCX-Style Symbols: scripts/scx_custom_symbols.py (15 1:1 blocks incl. SCX_LED_START_DOT)

v2.1 Human-Review Hardening Applied:
  - P002: Unified single-black DALI trunk & drops (const_width=18.0 everywhere), removed WeakBox/iPad,
          merged KNX right frame, 4-wire curtain motors (2x EIB + 2x 220V each), K1-K4 consistent labels.
  - P003: 4 AC hatches (K1-K4, removed study corridor K3), removed iPad from plan & legend,
          4 independent 1-to-1 parallel star DALI lines (no T-junctions), 26 hand-in-hand KNX_LINE
          (lts=1.0) segments stopping strictly at symbol borders (never piercing icons), clean SCX-* layers.
  - P004: Strong box rotated 90 deg flush against east wall, 4 independent staggered BV 2*2.5 feeders
          stopping cleanly at K1-K4 borders (zero overlap, zero T-junctions).
  - P005: 4 AC hatches (K1-K4), dining chandelier excluded from DALI (moved to P006), true geometric
          parallel CAD OFFSET (75mm miter dual-track, zero corner crossings), ltscale 1.0 / 0.10.
  - P006: 4 AC hatches (consistent K1-K4), dining chandelier added with independent control loop,
          living TV wall & wall-strip clutter removed, all 14 loops independent parallel in sky-blue
          ACI 140 (SCX-布线-灯带回路线) with solid SCX_LED_START_DOT (r=40mm) at every stub start.

Usage:
  uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 scripts/build_longxiwan_scx.py --preview-only
  uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf python3 -u scripts/build_longxiwan_scx.py
"""
from __future__ import annotations

import argparse
import json
import math
import os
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
from scx_builder import (  # noqa: E402
    SHEET_H,
    SHEET_PITCH_X,
    SHEET_W,
    ScxDrawingBuilder,
    find_endpoint_gaps,
    find_ortho_crossings,
    find_wire_device_overlaps,
    offset_ortho_polyline,
    route_edge_to_edge,
    simplify_ortho_polyline,
    trim_polyline_endpoints,
)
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
DRAW_DATE = "2026-12-12"
COVER_DATE = "2026.12.12"
DESIGNER = "沈晨笑"
REVIEWER = "徐月华"
PHONE = "徐13600558520"

# Exact source centers of Longxiwan original architectural CAD (14810 x 12170 mm)
ORIG_PLAN_CX, ORIG_PLAN_CY = 1169245.0, -770602.0
ORIG_CEIL_CX, ORIG_CEIL_CY = 1139105.0, -770602.0

# Exact placement of Longxiwan floorplan inside SCX_FRAME_A3 (27181.9 x 19221.5)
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

# Core real electrical hubs in plan-relative mm (human-review verified!)
POWER_BOX = (7255.2, 85.4)       # Strong box Q rotated 90 deg flush against east entrance wall
SMART_BOX = (4680.0, 980.0)      # Matech Q-54+ inside entrance shoe cabinet
WEAK_BOX = (-580.0, 2650.0)      # Weak box R on study/living partition wall

# 4 real Central AC inspection hatches (consistent across P002..P006; study corridor hatch removed!)
AC_HATCHES = {
    "K1": (-5555.2, 230.2),      # 主卧衣帽间 (主卧 + 衣帽间 + 主卫, 下移避衣柜)
    "K2": (-5120.0, -2350.0),    # 北次卧西侧空调检修位
    "K3": (1650.0, -220.0),      # 客餐厅过道 (客厅 + 东阳台 + 餐厅 + 书房 + 西阳台 + 客卫 + 过道)
    "K4": (6794.8, 1680.0),      # 南次卧 (南次卧 + 玄关, 右移贴外侧检修位)
}

# Exact symbol outer-border half-extents in plan-relative mm: (left, bottom, right, top) = local * sx / PLAN_S - 1.5mm
# Measured directly from AutoCAD BLOCK geometry so wires sit 0.00mm FLUSH on every visual border even at 1000x zoom!
BOX_SMART = (448.5, 195.8, 448.5, 182.0)        # SCX_SMART_BOX sx=0.88: local [-490.7..490.7, -215..200]
BOX_WEAK = (119.0, 273.5, 119.0, 273.5)         # SCX_WEAK_BOX sx=0.88 rot=90: local [-300..300, -131.4..131.4]
BOX_POWER = (119.5, 295.5, 128.5, 295.5)        # SCX_POWER_BOX sx=0.95 rot=90: local [-300..300, -131.4..122.3]
BOX_HATCH = (193.5, 193.5, 193.5, 193.5)        # SCX_AC_HATCH sx=0.95: outer grey +-197.9, inner red +-193.0
BOX_PANEL4 = (126.5, 126.5, 126.5, 126.5)       # SCX_KNX_PANEL sx=2.05: local +-60
BOX_PANEL8 = (152.5, 114.0, 152.5, 114.0)       # SCX_KNX_PANEL_8 sx=1.85: local +-80 x +-60
BOX_PANEL8_V = (114.0, 152.5, 114.0, 152.5)     # SCX_KNX_PANEL_8 sx=1.85 rot=+-90
BOX_SENSOR = (146.5, 146.5, 146.5, 146.5)       # SCX_PRESENCE_SENSOR sx=0.95: circle R=150.1 -> 148.5 plan mm
BOX_CURTAIN_OPEN = (260.5, 24.8, 258.5, 24.8)   # SCX_OPEN_CURTAIN_MOTOR sx=1.05: body [-240..238, -24..24]
BOX_CURTAIN_ROLLER = (266.0, 24.8, 252.0, 24.8) # SCX_ROLLER_MOTOR sx=1.05: body [-245..232, -24..24]
BOX_CURTAIN = BOX_CURTAIN_OPEN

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
    return [_pt(ox, rx, ry) for rx, ry in simplify_ortho_polyline(rel_pts)]


def _ortho_l(p1: tuple[float, float], p2: tuple[float, float], horiz_first: bool = True) -> list[tuple[float, float]]:
    if abs(p1[0] - p2[0]) < 1.0 or abs(p1[1] - p2[1]) < 1.0:
        return [p1, p2]
    mid = (p2[0], p1[1]) if horiz_first else (p1[0], p2[1])
    return [p1, mid, p2]


def _adjust_plan_spots(plan: eng.ExtractedPlan) -> None:
    """Align the two South-Bed entrance 75 spots +15mm upward to match clean horizontal wiring (human review)."""
    adjusted = []
    for x, y in plan.spots_75:
        if x > 6200.0 and abs(y - 51.0) < 40.0:
            adjusted.append((x, y + 15.6))
        else:
            adjusted.append((x, y))
    plan.spots_75 = adjusted


def _filter_p006_strips(plan: eng.ExtractedPlan) -> list[tuple[str, float, float, float, float]]:
    """Return ONLY authentic ceiling/bathroom LED strips for P006 (excludes living-room TV vertical wall strips)."""
    kept: list[tuple[str, float, float, float, float]] = []
    for it in plan.leds_high:
        kept.append(it)
    for arr in (plan.leds_mid, plan.leds_low):
        for kind, x0, y0, x1, y1 in arr:
            # Exclude the 3 vertical living-room TV backdrop strips (-600 < x < 0, y > 0)
            if kind == "LINE" and -600.0 < 0.5 * (x0 + x1) < 0.0 and max(y0, y1) > 1500.0:
                continue
            kept.append((kind, x0, y0, x1, y1))
    return kept


def prepare_scx_base_lsps() -> None:
    """Convert raw original architectural CAD exports into crisp thin-lineweight (0.05mm) greyscale & colored bases."""
    def _convert(src: Path, dst: Path, layer_name: str, col_solid: int, col_dashed: int, lw_code: int) -> None:
        raw = src.read_text(encoding="gb18030", errors="replace")
        out_lines = []
        for ln in raw.splitlines():
            s = ln.replace("RIGVON-底图-平面+顶面（250）", layer_name)
            if '(62 . 250)' in s:
                s = s.replace('(62 . 250)', f'(62 . {col_dashed})')
            if '(62 . 0)' in s:
                s = s.replace('(62 . 0)', f'(62 . {col_solid})')
            # Force crisp thin architectural base lineweight (0.05mm = 5, 0.09mm = 9) for clean PDF hierarchy!
            s = s.replace('(43 . 1.0)', '(43 . 0.0)')
            if '(100 . "AcDbEntity")' in s and '(370 .' not in s:
                s = s.replace('(100 . "AcDbEntity")', f'(100 . "AcDbEntity") (370 . {lw_code})', 1)
            out_lines.append(s)
        dst.write_text("\n".join(out_lines) + "\n", encoding="utf-8")

    # Greyscale plan & ceiling bases: ultra-crisp 0.05mm (370=5) so colored wiring stands out dramatically in PDF!
    _convert(PLAN_V4_LSP, PLAN_GREY_LSP, "SCX-底图-灰阶", col_solid=8, col_dashed=252, lw_code=5)
    _convert(CEIL_V4_LSP, CEIL_GREY_LSP, "SCX-底图-灰阶", col_solid=8, col_dashed=252, lw_code=5)
    # P008 dark-charcoal + warm-amber ceiling base at fine 0.09mm (370=9)
    _convert(CEIL_V4_LSP, CEIL_COLOR_LSP, "SCX-底图-灰阶", col_solid=251, col_dashed=40, lw_code=9)


def assign_fixture_zone(rx: float, ry: float) -> str:
    """Map every ceiling fixture cleanly to one of the 4 real Central AC inspection hatches K1..K4."""
    if rx < -3650 and ry >= -750:
        return "K1"  # Master Bed + Cloakroom
    if rx < -5150 and ry < -750:
        return "K1"  # Master Bath
    if -5150 <= rx < -2350 and ry < -750:
        return "K2"  # North Bed
    if rx >= 4250:
        return "K4"  # South Bed + Entrance
    return "K3"      # Living + Study + Guest Bath + Balconies + Dining + Kitchen


def build_p005_zone_chains(plan: eng.ExtractedPlan) -> list[tuple[list[tuple[float, float]], list[tuple[float, float]]]]:
    """Build v2.1 P005 DALI lighting dual-wire pairs (orange BV 2*1.5 + true CAD-OFFSET blue RVVSP 2*0.75).

    Rules enforced:
      - ONLY 51 DALI dimming luminaires (37x 75-spot + 11x 55-spot + 3x grille); dining chandelier EXCLUDED!
      - 4 AC hatches (K1..K4); Study/West Balcony/Guest Bath cleanly fed from K3.
      - True geometric parallel offset (75mm miter dual-track, zero diagonal corner self-crossings).
      - Both wires terminate cleanly on each K_i outer box perimeter (never piercing K center).
    """
    all_fix: list[tuple[float, float]] = []
    all_fix.extend(plan.spots_75)
    all_fix.extend(plan.spots_55)
    all_fix.extend([(x, y) for x, y, _, _ in plan.grilles])

    by_zone: dict[str, list[tuple[float, float]]] = {k: [] for k in AC_HATCHES}
    for x, y in all_fix:
        by_zone[assign_fixture_zone(x, y)].append((x, y))

    def _nn_ortho_chain(start: tuple[float, float], pts: list[tuple[float, float]], prefer_first_horiz: bool | None = None) -> list[tuple[float, float]]:
        rem = list(pts)
        cur = start
        poly = [start]
        step = 0
        while rem:
            def _score(p: tuple[float, float]) -> float:
                dx, dy = abs(p[0] - cur[0]), abs(p[1] - cur[1])
                align_bonus = 0.62 if (dx < 160 or dy < 160) else 1.0
                return (dx + dy) * align_bonus
            nxt = min(rem, key=_score)
            rem.remove(nxt)
            if step == 0 and prefer_first_horiz is not None:
                hf = prefer_first_horiz
            else:
                hf = abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1])
            seg = _ortho_l(cur, nxt, horiz_first=hf)
            poly.extend(seg[1:])
            cur = nxt
            step += 1
        return simplify_ortho_polyline(poly)

    def _make_pair(
        raw_chain: list[tuple[float, float]],
        hatch_center: tuple[float, float],
        offset_dist: float = 75.0,
    ) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """Create (orange_path, blue_parallel_path) with true miter offset & 0.0mm FLUSH K-border contact."""
        clean = simplify_ortho_polyline(raw_chain)
        orange = trim_polyline_endpoints(
            clean, start_half=BOX_HATCH, end_half=(0.0, 0.0), margin=0.0, start_center=hatch_center
        )
        blue_raw = offset_ortho_polyline(clean, offset_dist)
        if len(blue_raw) >= 2:
            # Project hatch_center onto blue_raw's first segment line (guaranteed inside BOX_HATCH since |offset|<205!)
            # so trim_polyline_endpoints clips blue cleanly at the EXACT front border of BOX_HATCH!
            hx, hy = hatch_center
            bx0, by0 = blue_raw[0]
            bx1, by1 = blue_raw[1]
            dx, dy = bx1 - bx0, by1 - by0
            ln = math.hypot(dx, dy)
            if ln > 1.0:
                ux, uy = dx / ln, dy / ln
                proj_t = (hx - bx0) * ux + (hy - by0) * uy
                px, py = bx0 + proj_t * ux, by0 + proj_t * uy
                blue_in = [(px, py)] + blue_raw[1:]
                blue = trim_polyline_endpoints(
                    blue_in, start_half=BOX_HATCH, end_half=(0.0, 0.0), margin=0.0, start_center=hatch_center
                )
            else:
                blue = simplify_ortho_polyline(blue_raw)
        else:
            blue = simplify_ortho_polyline(blue_raw)
        return orange, blue

    pairs: list[tuple[list[tuple[float, float]], list[tuple[float, float]]]] = []

    # K1: Master Bedroom (clean non-crossing counterclockwise loop) + Cloakroom left stub + Master Bath
    k1 = AC_HATCHES["K1"]
    k1_bed = [p for p in by_zone["K1"] if p[1] >= -500]
    k1_bath = [p for p in by_zone["K1"] if p[1] < -500]
    if k1_bed:
        k1_west_cloak = [p for p in k1_bed if p[1] < 400 and p[0] < k1[0]]
        k1_main = [p for p in k1_bed if p not in k1_west_cloak]
        if k1_west_cloak:
            pairs.append(_make_pair([k1, (k1_west_cloak[0][0], k1[1]), k1_west_cloak[0]], k1, offset_dist=-75.0))
        if k1_main:
            def _k1_order(p: tuple[float, float]) -> tuple[int, float]:
                x, y = p
                if y < 600: return (0, x)                # cloakroom east
                if x > -4800: return (1, y)              # east wall bottom -> top
                if y > 3200: return (2, -x)              # north wall right -> left
                if x < -6200: return (3, -y)             # west wall top -> bottom
                return (4, y)                            # center spots bottom -> top
            ord_k1 = sorted(k1_main, key=_k1_order)
            poly_k1 = [k1]
            cur = k1
            for i_k, nxt in enumerate(ord_k1):
                hf = True if i_k in (0, 1, 3) else (abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1]))
                poly_k1.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
                cur = nxt
            pairs.append(_make_pair(poly_k1, k1, offset_dist=75.0))
    if k1_bath:
        pairs.append(_make_pair(_nn_ortho_chain(k1, sorted(k1_bath, key=lambda p: -p[1]), prefer_first_horiz=False), k1, offset_dist=-75.0))

    # K2: North Bedroom
    k2 = AC_HATCHES["K2"]
    if by_zone["K2"]:
        pairs.append(_make_pair(_nn_ortho_chain(k2, by_zone["K2"], prefer_first_horiz=True), k2, offset_dist=75.0))

    # K3 (Central Living/Dining/Study/GuestBath): 4 PLANAR ZERO-CROSSING compass ports on K3!
    #   - EAST port  -> Living Room + East Balcony + Grilles (stops at west living grille, NEVER crosses Study!)
    #   - WEST-UPPER -> Center Corridor (116,-218) + Study + West Balcony
    #   - WEST-LOWER -> Guest Bath (at Y=-360, completely separate from Study & Dining!)
    #   - SOUTH port -> Dining Room + North Balcony (NO chandelier!)
    k3 = AC_HATCHES["K3"]
    k3_living = [p for p in by_zone["K3"] if p[0] >= 250 and p[1] >= -400]
    k3_study = [p for p in by_zone["K3"] if p[0] < 250 and p[1] >= -600]
    k3_gbath = [p for p in by_zone["K3"] if p[0] < -450 and p[1] < -600]
    k3_dining = [p for p in by_zone["K3"] if p[0] >= -450 and p[1] < -400]

    if k3_living:
        # Clean counterclockwise sweep: east corridor -> living center 55s -> east balcony R->L -> west grilles top->bottom
        def _liv_key(p: tuple[float, float]) -> tuple[int, float]:
            x, y = p
            if y < 500: return (0, x)                    # east corridor (3377,-218)
            if 1500 < x < 2600 and y < 4000: return (1, y)   # living center 55s bottom->top
            if y >= 4500: return (2, -x)                 # east balcony right->left
            return (3, -y)                               # west magnetic grilles top->bottom
        ord_liv = sorted(k3_living, key=_liv_key)
        poly_liv = [k3]
        cur = k3
        for idx_l, nxt in enumerate(ord_liv):
            # Step from center 55s up to East Balcony right (2962,5261): go HORIZONTAL first -> ZERO 180-deg hairpin!
            if cur[1] < 4000 and nxt[1] >= 4500 and nxt[0] > cur[0]:
                hf = True
            else:
                hf = True if idx_l == 0 else (abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1]))
            poly_liv.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
            cur = nxt
        pairs.append(_make_pair(poly_liv, k3, offset_dist=75.0))
    if k3_study:
        # Clean west sweep: K3 -> center corridor (116,-218) -> west corridor (-2950,-218) -> Study -> West Balcony
        def _std_key(p: tuple[float, float]) -> tuple[int, float]:
            x, y = p
            if y < 500: return (0, -x)                   # corridor right->left: (116,-218) -> (-2950,-218)
            if y < 3200: return (1, y)                   # study center spots bottom->top
            if x < -3000: return (2, y)                  # west wall spot (-3338, 3526)
            return (3, x)                                # west balcony left->right: (-2680,5261) -> (-1508,5261)
        ord_std = sorted(k3_study, key=_std_key)
        poly_std = [k3]
        cur = k3
        for idx_s, nxt in enumerate(ord_std):
            hf = True if idx_s in (0, 1) else (abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1]))
            poly_std.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
            cur = nxt
        # Going WEST, -75 offsets blue NORTH (+Y) -> completely clear of Guest Bath below!
        pairs.append(_make_pair(poly_std, k3, offset_dist=-75.0))
    if k3_gbath:
        # Exit K3 WEST-LOWER edge at Y = k3[1] - 90 (orange=-310, blue=-385: BOTH strictly inside K3 straight left red border [-393..-47]!)
        ordered_gb = sorted(k3_gbath, key=lambda p: (-p[1], -p[0]))
        gb_y = k3[1] - 90.0
        gb_chain = [(k3[0], gb_y), (ordered_gb[0][0], gb_y)] + _nn_ortho_chain(ordered_gb[0], ordered_gb[1:])
        # Going WEST, +75 offsets blue SOUTH (-Y) -> completely clear of Study above AND Dining below!
        pairs.append(_make_pair(gb_chain, k3, offset_dist=75.0))
    if k3_dining:
        # Exit K3 SOUTH edge straight down -> clockwise perimeter around Dining + North Balcony (NO chandelier!)
        def _din_key(p: tuple[float, float]) -> int:
            x, y = p
            if y > -1800 and x > 1800: return 1
            if -4600 <= y <= -1800 and x > 1800: return 2
            if y < -4600 and x > 2200: return 3
            if y < -4600 and 1000 <= x <= 2200: return 4
            if y < -4600 and x < 1000: return 5
            if -4600 <= y <= -1800 and x <= 1800: return 6
            return 7
        ordered_dn = sorted(k3_dining, key=_din_key)
        poly_dn = [k3]
        cur = k3
        for idx_d, nxt in enumerate(ordered_dn):
            hf = False if idx_d == 0 else (abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1]))
            poly_dn.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
            cur = nxt
        pairs.append(_make_pair(poly_dn, k3, offset_dist=-75.0))

    # K4 (South Bed + Entrance) — ZERO hairpin, ZERO crossing!
    k4 = AC_HATCHES["K4"]
    k4_bed = [p for p in by_zone["K4"] if p[1] >= 1200]
    k4_ent = [p for p in by_zone["K4"] if p[1] < 1200]
    if k4_bed:
        def _k4b_key(p: tuple[float, float]) -> tuple[int, float]:
            x, y = p
            if y < 5200 and x > 5400: return (0, y)
            if y >= 5200 and x > 5000: return (1, -x)
            return (2, -y)
        ord_4b = sorted(k4_bed, key=_k4b_key)
        poly_4b = [k4]
        cur = k4
        for idx_b, nxt in enumerate(ord_4b):
            if cur[1] < 5000 and nxt[1] >= 5200 and nxt[0] > cur[0]:
                hf = True
            elif cur[1] >= 5200 and nxt[0] < cur[0]:
                hf = True
            else:
                hf = False if idx_b == 0 else (abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1]))
            poly_4b.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
            cur = nxt
        pairs.append(_make_pair(poly_4b, k4, offset_dist=75.0))
    if k4_ent:
        # Start straight down from K4 bottom border aligned with east entrance spot X=6852.4 -> ZERO 57mm U-turn!
        ord_ent = sorted(k4_ent, key=lambda p: (-p[0], p[1]))
        poly_4e = [(ord_ent[0][0], k4[1]), ord_ent[0]]
        cur = ord_ent[0]
        for nxt in ord_ent[1:]:
            poly_4e.extend(_ortho_l(cur, nxt, horiz_first=True)[1:])
            cur = nxt
        pairs.append(_make_pair(poly_4e, k4, offset_dist=-75.0))

    return pairs


def build_p003_routes(plan: eng.ExtractedPlan) -> dict[str, list[list[tuple[float, float]]]]:
    """Build v2.1 P003 routes:
      1. CAT6: clean single L-route from WeakBox border -> SmartBox top border (clear of DALI bundle).
      2. DALI: 4 INDEPENDENT 1-to-1 parallel star lines SmartBox -> K1..K4 borders (ZERO T-junctions!).
      3. KNX:  26 hand-in-hand point-to-point orthogonal segments stopping cleanly at every symbol border!
               (iPad EXCLUDED from KNX bus!)
    """
    # 1. CAT6 from WeakBox R (-580, 2650) cleanly down to Y=1000 -> straight right into SmartBox LEFT border (0 crossings with KNX/DALI!)
    cat6_raw = [WEAK_BOX, (-580.0, 1000.0), (SMART_BOX[0], 1000.0)]
    cat6_routes = [
        trim_polyline_endpoints(cat6_raw, start_half=BOX_WEAK, end_half=BOX_SMART, margin=0.0, start_center=WEAK_BOX, end_center=SMART_BOX)
    ]

    # 2. 4 INDEPENDENT 1-to-1 star DALI lines from SmartBox -> K1..K4 (PLANAR ZERO-CROSSING fanout order!)
    #    Left-most SmartBox X (-280) -> TOP-most Y (K1, +230); mid (-80) -> mid (K3, -220); right (+150) -> bottom (K2, -460)!
    k1, k2, k3, k4 = AC_HATCHES["K1"], AC_HATCHES["K2"], AC_HATCHES["K3"], AC_HATCHES["K4"]
    dali_specs = [
        # SmartBox -> K4 (South Bed, exits TOP-right)
        ([(SMART_BOX[0] + 220.0, SMART_BOX[1]), (SMART_BOX[0] + 220.0, k4[1]), k4], SMART_BOX, k4),
        # SmartBox -> K1 (Master Cloakroom, LEFT-most bottom port -> TOP-most lane Y=+230!)
        ([(SMART_BOX[0] - 280.0, SMART_BOX[1]), (SMART_BOX[0] - 280.0, k1[1]), k1], SMART_BOX, k1),
        # SmartBox -> K3 (Living/Dining corridor, MIDDLE bottom port -> MIDDLE lane Y=-220!)
        ([(SMART_BOX[0] - 80.0, SMART_BOX[1]), (SMART_BOX[0] - 80.0, k3[1]), k3], SMART_BOX, k3),
        # SmartBox -> K2 (North Bed, RIGHT-most bottom port -> BOTTOM lane Y=-760 clear of entrance panel p_ent -> X=-2680 -> K2 right edge!)
        ([(SMART_BOX[0] + 150.0, SMART_BOX[1]), (SMART_BOX[0] + 150.0, -760.0), (-2680.0, -760.0), (-2680.0, k2[1]), k2], SMART_BOX, k2),
    ]
    dali_routes = [
        trim_polyline_endpoints(pts, start_half=BOX_SMART, end_half=BOX_HATCH, margin=0.0, start_center=sc, end_center=ec)
        for pts, sc, ec in dali_specs
    ]

    # 3. 26 Hand-in-Hand Point-to-Point KNX segments (all 13 panels + 6 sensors + 7 curtain motors, ZERO icon piercing!)
    def _find_panel(room: str, cond=lambda x, y: True) -> tuple[tuple[float, float], tuple[float, float]]:
        for p in plan.panels:
            if p.room == room and cond(p.x, p.y):
                is_4k = p.room in FOUR_KEY_ROOMS
                if is_4k:
                    box = BOX_PANEL4
                else:
                    is_vert = abs(abs(p.rotation) - math.pi / 2.0) < 0.3 or abs(abs(p.rotation) - 3 * math.pi / 2.0) < 0.3
                    box = BOX_PANEL8_V if is_vert else BOX_PANEL8
                return (p.x, p.y), box
        raise RuntimeError(f"Panel not found for {room}")

    p_ent, b_ent = _find_panel("entrance")
    p_sbed_door, b_sbed_door = _find_panel("south_bed", lambda x, y: x > 5500)
    p_sbed_low, b_sbed_low = _find_panel("south_bed", lambda x, y: x < 5500 and y < 3500)
    p_sbed_hi, b_sbed_hi = _find_panel("south_bed", lambda x, y: x < 5500 and y >= 3500)
    p_study, b_study = _find_panel("study")
    p_gbath, b_gbath = _find_panel("guest_bath")
    p_din, b_din = _find_panel("dining")
    p_nbed_door, b_nbed_door = _find_panel("north_bed", lambda x, y: x > -4200)
    p_nbed_bed, b_nbed_bed = _find_panel("north_bed", lambda x, y: x <= -4200)
    p_mbed_door, b_mbed_door = _find_panel("master_bed", lambda x, y: x > -5000)
    p_mbed_low, b_mbed_low = _find_panel("master_bed", lambda x, y: x <= -5000 and y < 2500)
    p_mbed_hi, b_mbed_hi = _find_panel("master_bed", lambda x, y: x <= -5000 and y >= 2500)
    p_mbath, b_mbath = _find_panel("master_bath")

    # 6 Presence Sensors
    s_ent = (5996.2, 89.0)
    s_din = (1175.9, -3729.3)
    s_gbath_dry = (-1772.6, -1838.4)
    s_gbath_wet = (-1422.2, -3729.3)
    s_corridor = (-3120.2, -22.5)
    s_mbath = (-6191.8, -3291.5)

    # 7 Curtain Motors
    m_mbed_1 = (-7137.6, 4688.0)
    m_mbed_2 = (-7137.6, 5181.9)
    m_liv = (3715.9, 5980.0)
    m_sbed = (6450.0, 5980.0)
    m_nbed = (-3200.0, -5260.0)
    m_din_l = (120.0, -5980.0)
    m_din_r = (3150.0, -5980.0)

    eib_routes = [
        # --- East Branch (SmartBox -> South Bed Door RIGHT, SmartBox -> South Bed Low STRAIGHT UP -> Hi -> Curtains: ZERO crossing with DALI_K4 or CAT6!) ---
        route_edge_to_edge(SMART_BOX, p_sbed_door, BOX_SMART, b_sbed_door, horiz_first=True),
        trim_polyline_endpoints([(p_sbed_low[0], SMART_BOX[1]), p_sbed_low], start_half=BOX_SMART, end_half=b_sbed_low, margin=0.0, start_center=SMART_BOX, end_center=p_sbed_low),
        route_edge_to_edge(p_sbed_low, p_sbed_hi, b_sbed_low, b_sbed_hi, horiz_first=False),
        route_edge_to_edge(p_sbed_hi, m_sbed, b_sbed_hi, BOX_CURTAIN_ROLLER, horiz_first=False),
        route_edge_to_edge(p_sbed_hi, m_liv, b_sbed_hi, BOX_CURTAIN_OPEN, horiz_first=True),

        # --- Main Hand-in-Hand Loop (exits SmartBox BOTTOM-RIGHT at X=5020 clear of DALI_K2 at X=4830!) ---
        trim_polyline_endpoints([(SMART_BOX[0] + 340.0, SMART_BOX[1]), (SMART_BOX[0] + 340.0, s_ent[1]), s_ent], start_half=BOX_SMART, end_half=BOX_SENSOR, margin=0.0, start_center=SMART_BOX, end_center=s_ent),
        route_edge_to_edge(s_ent, p_ent, BOX_SENSOR, b_ent, horiz_first=False),
        route_edge_to_edge(p_ent, s_din, b_ent, BOX_SENSOR, via_x=3850.0),
        route_edge_to_edge(s_din, p_din, BOX_SENSOR, b_din, horiz_first=False),
        route_edge_to_edge(p_din, m_din_l, b_din, BOX_CURTAIN_ROLLER, horiz_first=False),
        route_edge_to_edge(m_din_l, m_din_r, BOX_CURTAIN_ROLLER, BOX_CURTAIN_ROLLER, horiz_first=True),
        route_edge_to_edge(p_din, s_gbath_wet, b_din, BOX_SENSOR, horiz_first=True),
        route_edge_to_edge(s_gbath_wet, s_gbath_dry, BOX_SENSOR, BOX_SENSOR, horiz_first=False),
        route_edge_to_edge(s_gbath_dry, p_gbath, BOX_SENSOR, b_gbath, horiz_first=False),
        route_edge_to_edge(p_gbath, p_study, b_gbath, b_study, horiz_first=True),
        route_edge_to_edge(p_gbath, s_corridor, b_gbath, BOX_SENSOR, horiz_first=False),
        route_edge_to_edge(s_corridor, p_nbed_door, BOX_SENSOR, b_nbed_door, horiz_first=False),
        route_edge_to_edge(p_nbed_door, p_nbed_bed, b_nbed_door, b_nbed_bed, horiz_first=False),
        route_edge_to_edge(p_nbed_bed, m_nbed, b_nbed_bed, BOX_CURTAIN_ROLLER, horiz_first=False),
        route_edge_to_edge(p_nbed_bed, s_mbath, b_nbed_bed, BOX_SENSOR, horiz_first=True),
        route_edge_to_edge(s_mbath, p_mbath, BOX_SENSOR, b_mbath, horiz_first=True),
        route_edge_to_edge(p_mbath, p_mbed_low, b_mbath, b_mbed_low, horiz_first=False),
        route_edge_to_edge(p_mbed_low, p_mbed_door, b_mbed_low, b_mbed_door, horiz_first=True),
        route_edge_to_edge(p_mbed_low, p_mbed_hi, b_mbed_low, b_mbed_hi, horiz_first=False),
        route_edge_to_edge(p_mbed_hi, m_mbed_1, b_mbed_hi, BOX_CURTAIN_OPEN, horiz_first=False),
        route_edge_to_edge(m_mbed_1, m_mbed_2, BOX_CURTAIN_OPEN, BOX_CURTAIN_OPEN, horiz_first=False),
    ]

    return {"cat6": cat6_routes, "dali": dali_routes, "eib": eib_routes}


def build_p004_power_routes() -> tuple[list[tuple[float, float]], list[list[tuple[float, float]]]]:
    """Build v2.2 P004 lighting power trunk routes: 0.0mm flush border contact & ZERO crossings."""
    bvr4_raw = [POWER_BOX, (POWER_BOX[0], SMART_BOX[1]), SMART_BOX]
    bvr4 = trim_polyline_endpoints(
        bvr4_raw, start_half=BOX_POWER, end_half=BOX_SMART, margin=0.0, start_center=POWER_BOX, end_center=SMART_BOX
    )

    # Planar ZERO-CROSSING & ZERO-DEVICE-OVERLAP fanout order:
    #   Left-most X (-250) -> TOP lane (K1 Y=+230.2)
    #   Middle X (-20)     -> MID lane (K2 Y=+95.0, strictly +117mm clear ABOVE K3 top edge Y=-22.1!)
    #   Right-most X (+210)-> BOTTOM lane (K3 Y=-220.0)
    k1, k2, k3, k4 = AC_HATCHES["K1"], AC_HATCHES["K2"], AC_HATCHES["K3"], AC_HATCHES["K4"]
    feeder_specs = [
        ([(SMART_BOX[0], SMART_BOX[1]), (SMART_BOX[0], k4[1]), k4], SMART_BOX, k4),
        ([(SMART_BOX[0] - 250.0, SMART_BOX[1]), (SMART_BOX[0] - 250.0, k1[1]), k1], SMART_BOX, k1),
        ([(SMART_BOX[0] - 20.0, SMART_BOX[1]), (SMART_BOX[0] - 20.0, 95.0), (k2[0], 95.0), k2], SMART_BOX, k2),
        ([(SMART_BOX[0] + 210.0, SMART_BOX[1]), (SMART_BOX[0] + 210.0, k3[1]), k3], SMART_BOX, k3),
    ]
    feeders = [
        trim_polyline_endpoints(pts, start_half=BOX_SMART, end_half=BOX_HATCH, margin=0.0, start_center=sc, end_center=ec)
        for pts, sc, ec in feeder_specs
    ]
    return bvr4, feeders


def build_p006_strip_loops(plan: eng.ExtractedPlan) -> list[tuple[tuple[float, float], list[tuple[float, float]]]]:
    """Build v2.2 P006 independent sky-blue (ACI 140) circuits: 13 ceiling/bath LED strips + 1 dining chandelier = 14 loops.

    GUARANTEES:
      - 0.0mm FLUSH termination onto exact K1..K4 red box perimeter (using explicit end_center=k_target — ZERO mid-air disconnection!).
      - ZERO wire crossings across ALL 14 circuits (planar non-crossing fanout order!).
      - Every circuit start point gets SCX_LED_START_DOT (r=40mm, ACI 140).
    """
    k1, k2, k3, k4 = AC_HATCHES["K1"], AC_HATCHES["K2"], AC_HATCHES["K3"], AC_HATCHES["K4"]
    loops: list[tuple[tuple[float, float], list[tuple[float, float]]]] = []

    def _add_loop(raw_pts: list[tuple[float, float]], k_center: tuple[float, float]) -> None:
        clean = simplify_ortho_polyline(raw_pts)
        trimmed = trim_polyline_endpoints(
            clean, start_half=(0.0, 0.0), end_half=BOX_HATCH, margin=0.0, end_center=k_center
        )
        loops.append((clean[0], trimmed))

    # --- K1 (Master Bedroom + Master Bath: 4 planar zero-crossing circuits entering K1 exact perimeter) ---
    # 1. Master Bed cove rect -> right edge of K1
    _add_loop([(-4320.0, 1074.2), (-4320.0, k1[1]), k1], k1)
    # 2. Master Bath mid strip (-7329.7, outer left) -> upper left lane -> K1 left-top border
    _add_loop([(-7329.7, -968.2), (-7329.7, k1[1] + 95.0), (k1[0], k1[1] + 95.0)], k1)
    # 3. Master Bath low strip (-6859.5, inner left) -> lower left lane -> K1 left-bottom border
    _add_loop([(-6859.5, -1012.8), (-6859.5, k1[1] - 25.0), (k1[0], k1[1] - 25.0)], k1)
    # 4. Master Bath high strip (-5762.1, below K1) -> cleanly up into K1 bottom border
    _add_loop([(-5762.1, -956.1), (-5762.1, -380.0), (k1[0], -380.0), k1], k1)

    # --- K2 (North Bedroom: 1 circuit into K2 bottom border) ---
    _add_loop([(-4688.2, -3500.0), (k2[0], -3500.0), k2], k2)

    # --- K3 (Living + Dining + Chandelier + Balcony + Study + Guest Bath: 8 PLANAR ZERO-CROSSING circuits!) ---
    # 6. North Balcony long curtain-box strip -> RIGHT end straight down right wall -> K3 right border
    _add_loop([(4051.2, 5852.8), (4051.2, k3[1]), k3], k3)
    # 7. Living Room cove rect (150, 256.1) -> right -> down into K3 top border
    _add_loop([(150.0, 256.1), (k3[0], 256.1), k3], k3)
    # 8. Study cove rect (-1011.8, 275.7) -> down to Y=k3.y+135 -> straight right into K3 left-top border
    _add_loop([(-1011.8, 275.7), (-1011.8, k3[1] + 135.0), (k3[0], k3[1] + 135.0)], k3)
    # 9. Guest Bath high strip (-1995.3, LEFT-MOST X -> TOP-MOST GuestBath lane Y=k3.y+55!) -> K3 left border
    _add_loop([(-1995.3, -2736.8), (-1995.3, k3[1] + 55.0), (k3[0], k3[1] + 55.0)], k3)
    # 10. Guest Bath low strip (-1306.2, MIDDLE X -> MIDDLE lane Y=k3.y-25!) -> K3 left border
    _add_loop([(-1306.2, -671.5), (-1306.2, k3[1] - 25.0), (k3[0], k3[1] - 25.0)], k3)
    # 11. Guest Bath mid strip (-866.8, RIGHT-MOST X -> BOTTOM lane Y=k3.y-105!) -> K3 left-bottom border
    _add_loop([(-866.8, -719.7), (-866.8, k3[1] - 105.0), (k3[0], k3[1] - 105.0)], k3)
    # 12. Dining Room cove rect (1560, -1020.7) -> straight up into K3 bottom-left border
    _add_loop([(1560.0, -1020.7), (1560.0, k3[1])], k3)
    # 13. Dining Room Chandelier (1745.2, -2379.5, DR Relay independent switch circuit!) -> straight up into K3 bottom-right border
    if plan.chandeliers:
        cx, cy = plan.chandeliers[0]
        _add_loop([(cx, cy), (cx, k3[1])], k3)

    # --- K4 (South Bedroom: 1 circuit into K4 bottom border) ---
    _add_loop([(7277.8, 917.6), (k4[0], 917.6), k4], k4)

    return loops


def draw_p002_system_diagram(b: ScxDrawingBuilder, ox: float) -> None:
    """Draw v2.1 Shen-Chenxiao-style KNX System Diagram (P002) strictly hardened to human review + unified DALI linewidth.

    Key upgrades:
      - DALI Bus 1 & Bus 2: SINGLE pure black wire (col=7) representing RVVP 2*0.75, with 100% UNIFIED
        const_width=18.0 across BOTH main trunks AND every single vertical drop branch!
      - All 220V & EIB drops also upgraded to crisp const_width=18.0 for total visual consistency.
      - WeakBox/CAT6 & iPad REMOVED (iPad does not connect to KNX EIB bus).
      - Right KNX Panel/Sensor & Curtain boxes MERGED into one clean green frame.
      - BOTH Curtain Motors (Open & Roller) fully wired with 4 wires each (top 2x EIB Red+Black, bottom 2x 220V Red+Blue).
      - K1-K4 label consistent with floorplans; zero text striking wires.
    """
    W_MAIN = 22.0
    W_WIRE = 18.0  # Unified wire width across ALL DALI trunks, DALI drops, 220V & EIB branches!

    # Top-left: Strong Power Box -> BVR 2*4 -> 2P Leakage Breaker -> Main Switch
    b.place_block("SCX_POWER_BOX", ox + 2950.0, 16650.0, sx=5.0, layer="SCX-设备-智能点位")
    b.place_block("SCX_MOD_2P_VIGI", ox + 2750.0, 11350.0, sx=20.4, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 1220.0, 11350.0, "照明\\P单片漏保", height=220.0, attach=5, color=7, bold=True)
    b.place_block("SCX_MOD_BREAKER_MAIN", ox + 5550.0, 13700.0, sx=1.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 6420.0, 13700.0, "照明总开", height=205.0, attach=4, color=7)

    # Strong Box -> 2P Breaker (BVR 2*4: Blue N + Red L — 0.0mm flush to SCX_POWER_BOX bottom 15992.8 & 2P_VIGI top 12268.2!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 15994.0), (ox + 2450.0, 12267.0)], color=5, const_width=24.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 15994.0), (ox + 3050.0, 12267.0)], color=1, const_width=24.0)
    b.add_mtext("SCX-图例与文字", ox + 2280.0, 14350.0, "BVR 1*4 零线", height=185.0, attach=6, color=5)
    b.add_mtext("SCX-图例与文字", ox + 3200.0, 14350.0, "BVR 1*4 火线", height=185.0, attach=4, color=1)

    # 2P Breaker -> Main Switch (2.5mm^2 N & L — 0.0mm flush to 2P_VIGI bottom 10431.8 & MainBreaker top 14628.5!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 10433.0), (ox + 2450.0, 9150.0), (ox + 4450.0, 9150.0), (ox + 4450.0, 15600.0), (ox + 5350.0, 15600.0), (ox + 5350.0, 14627.0)], color=5, const_width=W_MAIN)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 10433.0), (ox + 3050.0, 9600.0), (ox + 4850.0, 9600.0), (ox + 4850.0, 15250.0), (ox + 5750.0, 15250.0), (ox + 5750.0, 14627.0)], color=1, const_width=W_MAIN)

    # Main Switch -> Top-Right Box 1 (via AC Hatch K1-K4 — 0.0mm flush to SCX_AC_HATCH left edge 13180.0!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 15600.0), (ox + 11500.0, 15600.0), (ox + 11500.0, 14100.0), (ox + 13185.0, 14100.0)], color=5, const_width=W_MAIN)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 15250.0), (ox + 11100.0, 15250.0), (ox + 11100.0, 13750.0), (ox + 13185.0, 13750.0)], color=1, const_width=W_MAIN)
    b.add_mtext("SCX-图例与文字", ox + 8450.0, 15920.0, "BV 1*2.5平方 零线", height=190.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 8450.0, 14920.0, "BV 1*2.5平方 火线", height=190.0, attach=5, color=1)

    # AC Hatch K1-K4 junction symbol
    b.place_block("SCX_AC_HATCH", ox + 13550.0, 13920.0, sx=1.85, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 13550.0, 12850.0, "空调检修口(K1-K4)", height=165.0, attach=2, color=1)

    # --- GREEN BOX 1: DALI-2 调光照明与吊顶灯带 (Top Right) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 12800.0), (ox + 22950.0, 12800.0), (ox + 22950.0, 16250.0), (ox + 15700.0, 16250.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 15980.0, "DALI-2 双色温调光（射灯48 / 格栅3 / 吊顶灯带20驱）", height=175.0, attach=1, color=3, bold=True)
    # 1*1.5 N/L from K right edge 13920.0 -> Box 1 (solid square miter end at rightmost drop + W_WIRE/2!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13915.0, 14100.0), (ox + 22014.0, 14100.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13915.0, 13750.0), (ox + 22109.0, 13750.0)], color=1, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 14420.0, "BV 1*1.5 零", height=160.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 13450.0, "BV 1*1.5 火", height=160.0, attach=5, color=1)
    # DALI BUS 1 (SINGLE pure black line col=7, UNIFIED const_width=18.0, solid square corner end!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 9850.0, 6250.0), (ox + 9850.0, 13200.0), (ox + 22204.0, 13200.0)], color=7, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 9450.0, 11400.0, "DALI总线1\\PRVVP 2*0.75屏蔽线", height=180.0, attach=6, color=170)
    # 4 representative DALI fixtures inside Box 1 — EXACT circle-chord touch (0.0mm air gap!)
    cy1, r_cir = 14880.0, 340.0
    y_ch95 = cy1 - math.sqrt(r_cir**2 - 95.0**2)
    for fx, lbl in [(16750.0, "75射灯\\P(37只)"), (18550.0, "55射灯\\P(11只)"), (20350.0, "格栅灯\\P(3只)"), (22100.0, "吊顶灯带\\P(20驱)")]:
        b.add_circle("SCX-图例与文字", ox + fx, cy1, r_cir, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, cy1, lbl, height=130.0, attach=5, color=1)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx - 95.0, y_ch95), (ox + fx - 95.0, 14100.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx, cy1 - r_cir), (ox + fx, 13750.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx + 95.0, y_ch95), (ox + fx + 95.0, 13200.0)], color=7, const_width=W_WIRE)

    # --- GREEN BOX 2: 木作灯带 + 雷特 DR 开闭控制 (Middle Right) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 8850.0), (ox + 22950.0, 8850.0), (ox + 22950.0, 12150.0), (ox + 15700.0, 12150.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 11880.0, "木作柜体调光灯带（驱动×21）& 雷特DR开闭模块（×2）", height=175.0, attach=1, color=3, bold=True)
    # DALI BUS 2 (SINGLE pure black line col=7, UNIFIED const_width=18.0, solid square end at 21869!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11800.0, 6250.0), (ox + 11800.0, 9350.0), (ox + 21869.0, 9350.0)], color=7, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 12050.0, 8950.0, "DALI总线2\\PRVVP 2*0.75屏蔽线", height=175.0, attach=1, color=170)
    # 220V branch to Box 2 (solid square ends at 21669 / 21759!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11500.0, 14100.0), (ox + 11500.0, 10150.0), (ox + 21669.0, 10150.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11100.0, 13750.0), (ox + 11100.0, 9850.0), (ox + 21759.0, 9850.0)], color=1, const_width=W_WIRE)
    # Inside Box 2: Wood LED Drivers + Chandelier + LTECH DR Relay — EXACT chord touch (0.0mm air gap!)
    cy2 = 10950.0
    y_ch90 = cy2 - math.sqrt(r_cir**2 - 90.0**2)
    for fx, lbl in [(17100.0, "木作灯带\\P(21只驱)"), (19400.0, "餐厅吊灯\\P(DR开闭)")]:
        b.add_circle("SCX-图例与文字", ox + fx, cy2, r_cir, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, cy2, lbl, height=130.0, attach=5, color=1)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx - 90.0, y_ch90), (ox + fx - 90.0, 10150.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx, cy2 - r_cir), (ox + fx, 9850.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx + 90.0, y_ch90), (ox + fx + 90.0, 9350.0)], color=7, const_width=W_WIRE)
    b.place_block("SCX_MOD_DR_RELAY", ox + 21750.0, 10850.0, sx=16.0, layer="SCX-设备-智能点位")
    b.add_lwpoly("SCX-图例与文字", [(ox + 21660.0, 10410.0), (ox + 21660.0, 10150.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 21750.0, 10410.0), (ox + 21750.0, 9850.0)], color=1, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 21860.0, 10410.0), (ox + 21860.0, 9350.0)], color=7, const_width=W_WIRE)

    # --- BOTTOM-LEFT GREEN BOX: 智能机柜核心模块排 (Matech Q-54+) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 4950.0, 4650.0), (ox + 14950.0, 4650.0), (ox + 14950.0, 6750.0), (ox + 4950.0, 6750.0)], closed=True, color=3, const_width=W_WIRE)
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

    # 220V power from Main Switch -> Cabinet Modules (0.0mm flush to MainBreaker bottom 12771.5 & solid square ends!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 12773.0), (ox + 5350.0, 7200.0), (ox + 13559.0, 7200.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 12773.0), (ox + 5750.0, 6950.0), (ox + 13959.0, 6950.0)], color=1, const_width=W_WIRE)
    for mx, _ in mods:
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 200.0, 7200.0), (ox + mx - 200.0, 6250.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mx + 200.0, 6950.0), (ox + mx + 200.0, 6250.0)], color=1, const_width=W_WIRE)

    # KNX EIB Bus (solid square ends at 21389 / 21529 — zero corner notch!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5850.0, 4920.0), (ox + 5850.0, 4150.0), (ox + 21389.0, 4150.0)], color=1, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 6050.0, 4920.0), (ox + 6050.0, 3950.0), (ox + 21529.0, 3950.0)], color=7, const_width=W_WIRE)
    for mx in (9750.0, 11700.0, 13650.0):
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 80.0, 4920.0), (ox + mx - 80.0, 4150.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mx + 80.0, 4920.0), (ox + mx + 80.0, 3950.0)], color=7, const_width=W_WIRE)
    # 24V AUX Bus (Yellow from Aux PSU)
    b.add_lwpoly("SCX-图例与文字", [(ox + 7850.0, 4920.0), (ox + 7850.0, 3550.0), (ox + 13350.0, 3550.0), (ox + 13350.0, 4920.0)], color=2, const_width=16.0)
    b.add_mtext("SCX-图例与文字", ox + 9800.0, 3300.0, "24V辅助供电 + EIB四芯屏蔽总线", height=175.0, attach=2, color=100)

    # --- MERGED LOWER-RIGHT GREEN BOX: KNX 智能面板 / 人体存在传感器 / 智能窗帘电机 (0.0mm FLUSH connections!) ---
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 920.0), (ox + 22950.0, 920.0), (ox + 22950.0, 8250.0), (ox + 15700.0, 8250.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 7950.0, "KNX 智能面板 / 人体存在传感器 / 智能窗帘电机", height=180.0, attach=1, color=3, bold=True)
    # (block, x, y, scale, label, exact_bottom_y_for_flush_wire_contact)
    devs_upper = [
        ("SCX_KNX_PANEL", 16850.0, 6150.0, 4.6, "4键面板×3", 5874.0),
        ("SCX_KNX_PANEL_8", 19150.0, 6150.0, 4.2, "8键面板×10", 5898.0),
        # Exact circle chord at dx=+-70 for R=150.1*2.2=330.22: 6150 - sqrt(330.22^2 - 70^2) = 5827.3 -> 5829.0 flush!
        ("SCX_PRESENCE_SENSOR", 21450.0, 6150.0, 2.2, "人在传感器×6", 5829.0),
    ]
    for blk, dx, dy, sc, lbl, y_bot in devs_upper:
        b.place_block(blk, ox + dx, dy, sx=sc, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox + dx, 7050.0, lbl, height=160.0, attach=2, color=7)
        b.add_lwpoly("SCX-图例与文字", [(ox + dx - 70.0, y_bot), (ox + dx - 70.0, 4150.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + dx + 70.0, y_bot), (ox + dx + 70.0, 3950.0)], color=7, const_width=W_WIRE)

    # Curtain Motors section — 0.0mm FLUSH wire contact on top (+57.6) & bottom (-57.6), exact bus termination!
    open_cx, roll_cx, mot_y = 17250.0, 21150.0, 2900.0
    b.place_block("SCX_OPEN_CURTAIN_MOTOR", ox + open_cx, mot_y, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + open_cx, 1680.0, "HDL开合帘电机×3", height=160.0, attach=2, color=7)
    b.place_block("SCX_ROLLER_MOTOR", ox + roll_cx, mot_y, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + roll_cx, 1680.0, "HDL卷帘电机×4", height=160.0, attach=2, color=7)
    b.add_mtext("SCX-图例与文字", ox + 19325.0, 1220.0, "KNX 智能窗帘电机（EIB总线直控 + 预留220V电源）", height=175.0, attach=5, color=3, bold=True)

    # 220V trunks end with solid square corners at rightmost curtain motor drops (+W_WIRE/2 = +9.0mm!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 9150.0), (ox + 2450.0, 1850.0), (ox + roll_cx - 101.0, 1850.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 9600.0), (ox + 3050.0, 2050.0), (ox + roll_cx + 119.0, 2050.0)], color=1, const_width=W_WIRE)
    for mcx in (open_cx, roll_cx):
        # Top: 2x EIB bus (Black + Red) FLUSH into motor top body (mot_y + 57.0)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx - 110.0, 3950.0), (ox + mcx - 110.0, mot_y + 57.0)], color=7, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx + 110.0, 4150.0), (ox + mcx + 110.0, mot_y + 57.0)], color=1, const_width=W_WIRE)
        # Bottom: 2x 220V (Blue N + Red L) FLUSH into motor bottom body (mot_y - 57.0)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx - 110.0, 1850.0), (ox + mcx - 110.0, mot_y - 57.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx + 110.0, 2050.0), (ox + mcx + 110.0, mot_y - 57.0)], color=1, const_width=W_WIRE)


def render_route_previews(plan: eng.ExtractedPlan, plan_segs, ceil_segs) -> None:
    """Fast 1-second PIL visual pre-check of P003..P006 v2.1 wiring before touching AutoCAD."""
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
    sx, sy = tp(SMART_BOX)
    dr.rectangle([sx - 44, sy - 19, sx + 44, sy + 19], outline=(0, 180, 180), width=2)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x - 20, y - 20, x + 20, y + 20], outline=(220, 0, 0), width=2)
    for p in plan.panels:
        x, y = tp((p.x, p.y))
        dr.rectangle([x - 14, y - 12, x + 14, y + 12], outline=(0, 180, 220), width=2)
    for s in plan.sensors:
        x, y = tp(s)
        dr.ellipse([x - 13, y - 13, x + 13, y + 13], outline=(220, 40, 40), width=2)
    for m in CURTAIN_MOTORS:
        x, y = tp(m["pt"])
        dr.rectangle([x - 26, y - 5, x + 26, y + 5], outline=(200, 50, 180), width=2)
    im.save(SCRATCH_DIR / "preview_P003.png")

    # P004 Preview
    im, dr = _base(plan_segs)
    bvr4, feeders = build_p004_power_routes()
    dr.line([tp(p) for p in bvr4], fill=(220, 0, 0), width=3)
    for fd in feeders:
        dr.line([tp(p) for p in fd], fill=(245, 130, 0), width=3)
    qx, qy = tp(POWER_BOX)
    dr.rectangle([qx - 14, qy - 30, qx + 14, qy + 30], outline=(220, 0, 220), width=2)
    sx, sy = tp(SMART_BOX)
    dr.rectangle([sx - 44, sy - 19, sx + 44, sy + 19], outline=(0, 180, 180), width=2)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x - 20, y - 20, x + 20, y + 20], outline=(220, 0, 0), width=2)
    im.save(SCRATCH_DIR / "preview_P004.png")

    # P005 Preview
    im, dr = _base(ceil_segs)
    for orange, blue in build_p005_zone_chains(plan):
        dr.line([tp(p) for p in orange], fill=(245, 120, 0), width=3)
        dr.line([tp(p) for p in blue], fill=(30, 60, 220), width=2)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x - 20, y - 20, x + 20, y + 20], outline=(220, 0, 0), width=2)
    im.save(SCRATCH_DIR / "preview_P005.png")

    # P006 Preview
    im, dr = _base(ceil_segs)
    for kind, x0, y0, x1, y1 in _filter_p006_strips(plan):
        if kind == "RECT":
            p1, p2 = tp((x0, y0)), tp((x1, y1))
            dr.rectangle([min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1])], outline=(230, 0, 0), width=2)
        else:
            dr.line([tp((x0, y0)), tp((x1, y1))], fill=(230, 0, 0), width=2)
    for dot_pt, loop in build_p006_strip_loops(plan):
        dr.line([tp(p) for p in loop], fill=(0, 130, 240), width=2)
        dx, dy = tp(dot_pt)
        dr.ellipse([dx - 5, dy - 5, dx + 5, dy + 5], fill=(0, 130, 240))
    for cx, cy in plan.chandeliers:
        x, y = tp((cx, cy))
        dr.ellipse([x - 20, y - 20, x + 20, y + 20], outline=(240, 130, 0), width=2)
    for k, pt in AC_HATCHES.items():
        x, y = tp(pt)
        dr.rectangle([x - 20, y - 20, x + 20, y + 20], outline=(220, 0, 0), width=2)
    im.save(SCRATCH_DIR / "preview_P006.png")

    # Automated geometric QA gates: 1) Zero wire-wire crossings  2) Zero wire-device overlaps  3) Zero endpoint air gaps!
    x_p4 = find_ortho_crossings([("BVR4", bvr4)] + [(f"F{i}", fd) for i, fd in enumerate(feeders)])
    p5_pairs = build_p005_zone_chains(plan)
    p5_named = []
    for idx_p, (op, bp) in enumerate(p5_pairs):
        p5_named.append((f"O{idx_p}", op))
        p5_named.append((f"B{idx_p}", bp))
    x_p5 = find_ortho_crossings(p5_named)
    p6_loops = build_p006_strip_loops(plan)
    x_p6 = find_ortho_crossings([(f"L{i}", lp) for i, (_, lp) in enumerate(p6_loops)])
    x_p3_same = find_ortho_crossings([(f"E{i}", ep) for i, ep in enumerate(r3["eib"])])
    x_p3_dali = find_ortho_crossings([(f"D{i}", dp) for i, dp in enumerate(r3["dali"])])
    print(f"QA Crossings -> P003_KNX={len(x_p3_same)}, P003_DALI={len(x_p3_dali)}, P004={len(x_p4)}, P005={len(x_p5)}, P006={len(x_p6)}")
    for tag, xs in (("P003_KNX", x_p3_same), ("P003_DALI", x_p3_dali), ("P004", x_p4), ("P005", x_p5), ("P006", x_p6)):
        for a, b_n, cx, cy in xs[:12]:
            print(f"   [CROSS {tag}] {a} x {b_n} @ ({cx:.0f}, {cy:.0f})")

    # Build exact device catalogs for Wire-vs-Device overlap QA on P003, P004, P005, P006
    hatches_devs = [(k, pt, BOX_HATCH) for k, pt in AC_HATCHES.items()]
    p3_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = [
        ("SMART_BOX", SMART_BOX, BOX_SMART),
        ("WEAK_BOX", WEAK_BOX, BOX_WEAK),
    ] + hatches_devs
    for i_p, p in enumerate(plan.panels):
        is_4k = p.room in FOUR_KEY_ROOMS
        is_v = abs(abs(p.rotation) - math.pi / 2.0) < 0.3 or abs(abs(p.rotation) - 3 * math.pi / 2.0) < 0.3
        pbox = BOX_PANEL4 if is_4k else (BOX_PANEL8_V if is_v else BOX_PANEL8)
        p3_devs.append((f"PANEL_{p.room}_{i_p}", (p.x, p.y), pbox))
    for i_s, spt in enumerate(plan.sensors):
        p3_devs.append((f"SENSOR_{i_s}", spt, BOX_SENSOR))
    for m in CURTAIN_MOTORS:
        cbox = BOX_CURTAIN_OPEN if m["kind"] == "open" else BOX_CURTAIN_ROLLER
        p3_devs.append((f"CURTAIN_{m['label']}", m["pt"], cbox))

    p3_all_wires = (
        [(f"CAT6_{i}", wp) for i, wp in enumerate(r3["cat6"])]
        + [(f"DALI_{i}", wp) for i, wp in enumerate(r3["dali"])]
        + [(f"EIB_{i}", wp) for i, wp in enumerate(r3["eib"])]
    )
    p4_devs = [("POWER_BOX", POWER_BOX, BOX_POWER), ("SMART_BOX", SMART_BOX, BOX_SMART)] + hatches_devs
    p4_wires = [("BVR4", bvr4)] + [(f"FEEDER_{i}", fd) for i, fd in enumerate(feeders)]
    p6_devs = list(hatches_devs)

    ov_p3 = find_wire_device_overlaps(p3_all_wires, p3_devs, clearance=60.0)
    ov_p4 = find_wire_device_overlaps(p4_wires, p4_devs, clearance=60.0)
    ov_p5 = find_wire_device_overlaps(p5_named, hatches_devs, clearance=45.0)
    ov_p6 = find_wire_device_overlaps([(f"L{i}", lp) for i, (_, lp) in enumerate(p6_loops)], p6_devs, clearance=45.0)
    print(f"QA Device Overlaps (clearance=60/45mm) -> P003={len(ov_p3)}, P004={len(ov_p4)}, P005={len(ov_p5)}, P006={len(ov_p6)}")
    for tag, ovs in (("P003", ov_p3), ("P004", ov_p4), ("P005", ov_p5), ("P006", ov_p6)):
        for wn, dn, rsn, hx, hy in ovs[:20]:
            print(f"   [OVERLAP {tag}] {wn} vs {dn} ({rsn}) @ ({hx:.0f}, {hy:.0f})")

    # Exhaustive endpoint-to-device-border gap audit across ALL sheets (P003, P004, P005, P006)!
    def _nearest_dev_gap(pt: tuple[float, float], devs: list[tuple[str, tuple[float, float], tuple[float, ...]]]) -> tuple[str, float]:
        from scx_builder import _pt_dist_to_rect, _unpack_box
        best_n, best_d = "", 1e9
        for dn, (cx, cy), dbox in devs:
            lx, by, rx, ty = _unpack_box(dbox)
            d = _pt_dist_to_rect(pt[0], pt[1], cx - lx, cy - by, cx + rx, cy + ty)
            if d < best_d:
                best_n, best_d = dn, d
        return best_n, best_d

    bad_gaps: list[tuple[str, str, str, float]] = []
    for wn, wp in p3_all_wires:
        for side, ep in (("start", wp[0]), ("end", wp[-1])):
            dn, d = _nearest_dev_gap(ep, p3_devs)
            if d > 4.0:
                bad_gaps.append(("P003", f"{wn}.{side}", dn, d))
    for wn, wp in p4_wires:
        for side, ep in (("start", wp[0]), ("end", wp[-1])):
            dn, d = _nearest_dev_gap(ep, p4_devs)
            if d > 4.0:
                bad_gaps.append(("P004", f"{wn}.{side}", dn, d))
    for wn, wp in p5_named:
        dn, d = _nearest_dev_gap(wp[0], hatches_devs)
        if d > 4.0:
            bad_gaps.append(("P005", f"{wn}.start", dn, d))
    for i_l, (_, lp) in enumerate(p6_loops):
        dn, d = _nearest_dev_gap(lp[-1], hatches_devs)
        if d > 4.0:
            bad_gaps.append(("P006", f"L{i_l}.end", dn, d))
    print(f"QA Endpoint Gaps (>4mm across 104 endpoints) -> total={len(bad_gaps)}")
    for tag, wn, dn, dist in bad_gaps[:20]:
        print(f"   [GAP {tag}] {wn} -> {dn}: {dist:.1f}mm")
    print(f"Saved v2.3 pre-flight previews to {SCRATCH_DIR}/preview_P003..P006.png")


def close_if_open(server_mod, name: str) -> None:
    try:
        docs = server_mod.autocad_drawings()
        if name in docs:
            server_mod.autocad_switch_drawing(name)
            time.sleep(0.4)
            try:
                server_mod.run_lisp('(command "_.CLOSE" "_Y")', timeout=12)
            except Exception:
                pass
            time.sleep(0.8)
            for _ in range(4):
                dlg = server_mod.autocad_dialog()
                if dlg and ("不保存" in dlg or "Don't Save" in dlg):
                    server_mod.autocad_dialog("不保存" if "不保存" in dlg else "Don't Save")
                    time.sleep(0.6)
                else:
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
    _adjust_plan_spots(plan)
    light_dims = eng.compute_light_dimensions(plan, ceil_segs)
    outer_dims = json.loads(OUTER_DIMS_JSON.read_text(encoding="utf-8"))
    p006_strips = _filter_p006_strips(plan)
    print(
        f"   Extracted BOM (v2.1): 75射灯={len(plan.spots_75)}, 55射灯={len(plan.spots_55)}, 格栅灯={len(plan.grilles)}, "
        f"吊灯={len(plan.chandeliers)} (P006独立回路), 面板={len(plan.panels)}, 传感器={len(plan.sensors)}, "
        f"窗帘电机={len(CURTAIN_MOTORS)}, 空调检修口={len(AC_HATCHES)} (K1-K4), "
        f"P006吊顶灯带={len(p006_strips)}, P007木作灯带={len(plan.leds_wood)}, 定位尺寸={len(light_dims)}"
    )

    if args.preview_only:
        render_route_previews(plan, plan_segs, ceil_segs)
        return

    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    import server  # noqa: E402
    from cad_engine import RigvonCadSession  # noqa: E402

    if server._running():
        for _ in range(3):
            dlg = server.autocad_dialog()
            if not dlg or "no dialog" in dlg.lower():
                break
            for btn in ("不保存", "取消", "关闭", "确定"):
                if btn in dlg:
                    server.autocad_dialog(btn)
                    time.sleep(0.5)
                    break

        close_if_open(server, "_lxw_scx_work.dwg")
        close_if_open(server, OUT_DWG.name)
    work_name = "_lxw_scx_work.dwg"

    sess = RigvonCadSession(work_name=work_name, keep_focus=True)
    sess.work_dwg.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, sess.work_dwg)
    os.chmod(sess.work_dwg, 0o644)

    print("2. Opening clean Shen Chenxiao master template:", server.autocad_target(str(sess.work_dwg)))

    # Load all 8 custom linetypes + register all 15 custom SCX blocks (incl. SCX_LED_START_DOT!)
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
    (if (tblsearch "LAYER" "SCX-底图-灰阶")
      (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" ""))
    (setvar "LWDEFAULT" 9)
    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    (strcat "init_ok|METALMODE=" (itoa (getvar "METALMODE")))
    """
    print("3. Loaded 8 custom linetypes + 15 SCX-style blocks (incl. SCX_LED_START_DOT):", server.run_lisp(init_lisp, timeout=120))

    n_pg = sess.build_base_block_from_lsp("LXW_SCX_PLAN_GREY", PLAN_GREY_LSP, (ORIG_PLAN_CX, ORIG_PLAN_CY))
    n_cg = sess.build_base_block_from_lsp("LXW_SCX_CEIL_GREY", CEIL_GREY_LSP, (ORIG_CEIL_CX, ORIG_CEIL_CY))
    n_cc = sess.build_base_block_from_lsp("LXW_SCX_CEIL_COLOR", CEIL_COLOR_LSP, (ORIG_CEIL_CX, ORIG_CEIL_CY))
    n_od = sess.build_outer_dims_block("LXW_SCX_OUTER_DIMS", outer_dims, layer="SCX-标注-灯具定位")
    print(f"4. Built modular architectural bases: PLAN_GREY({n_pg}), CEIL_GREY({n_cg}), CEIL_COLOR({n_cc}), OUTER_DIMS({n_od})")

    b = ScxDrawingBuilder(sess)

    # P000 封面
    b.draw_cover_sheet(0.0, 0.0, PROJECT_NAME, DESIGNER, REVIEWER, COVER_DATE, PHONE)

    # P001 KNX模块排布图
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

    # P002 KNX设备系统图 (v2.1 — Unified DALI single-black linewidth + 4-wire curtains + no WeakBox/iPad!)
    ox2 = 2 * SHEET_PITCH_X
    b.draw_sheet_frame(ox2, 0.0, PROJECT_NAME, "KNX设备系统图", "P002", DRAW_DATE, DESIGNER, REVIEWER)
    draw_p002_system_diagram(b, ox2)

    def _place_base(ox: float, blk: str, show_rooms: bool = False) -> None:
        b.place_block(blk, ox + PLAN_CX, PLAN_CY, sx=PLAN_S, layer="SCX-底图-灰阶")
        b.place_block("LXW_SCX_OUTER_DIMS", ox + PLAN_CX, PLAN_CY, sx=PLAN_S, layer="SCX-标注-灯具定位")
        if show_rooms:
            room_tweaks = {"客卫": (-1950.0, -2520.0), "玄关": (5450.0, -320.0)}
            for rname, rx, ry in plan.room_labels:
                rx2, ry2 = room_tweaks.get(rname, (rx, ry))
                px, py = _pt(ox, rx2, ry2)
                b.add_mtext("SCX-图例与文字", px, py, rname, height=195.0, attach=5, color=8)

    # P003 KNX设备布线图 (v2.1 — 4 hatches K1-K4, no iPad, 4 star DALI lines, 26 edge-stopped KNX_LINE segments!)
    ox3 = 3 * SHEET_PITCH_X
    b.draw_sheet_frame(ox3, 0.0, PROJECT_NAME, "KNX设备布线图", "P003", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox3, "LXW_SCX_PLAN_GREY", show_rooms=True)
    b.draw_left_legend(
        ox3,
        0.0,
        [
            {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 15950.0, "label": "智能机箱（预留网线）"},
            {"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "y": 14600.0, "label": "弱电箱（引CAT6入机箱）"},
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 13200.0, "label": "空调检修口（K1-K4）"},
            {"kind": "block", "block": "SCX_KNX_PANEL", "scale": 3.80, "y": 11800.0, "label": "KNX 4键智能面板（3块）"},
            {"kind": "block", "block": "SCX_KNX_PANEL_8", "scale": 3.60, "y": 10400.0, "label": "KNX 8键智能面板（10块）"},
            {"kind": "block", "block": "SCX_OPEN_CURTAIN_MOTOR", "scale": 2.00, "rot": 0.0, "y": 9000.0, "label": "开合帘电机（3台）"},
            {"kind": "block", "block": "SCX_ROLLER_MOTOR", "scale": 2.00, "rot": 0.0, "y": 7650.0, "label": "卷帘电机（4台）"},
            {"kind": "block", "block": "SCX_PRESENCE_SENSOR", "scale": 1.45, "y": 6250.0, "label": "人在传感器（6只）", "color": 252},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.20, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4650.0, "label": "Dali通讯线 RVVP 2*0.75"},
            {"kind": "wire", "layer": "SCX-布线-KNX通讯线", "color": 100, "ltype": "KNX_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3450.0, "label": "KNX通讯线 EIB四芯屏蔽"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 150, "ltype": "CAT6_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2250.0, "label": "六类网线 CAT6"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    r3 = build_p003_routes(plan)
    for path in r3["cat6"]:
        b.add_lwpoly("SCX-布线-DALI通讯线", _pts(ox3, path), color=150, ltype="CAT6_LINE", ltscale=1.6, const_width=20.0)
    for path in r3["dali"]:
        b.add_lwpoly("SCX-布线-DALI通讯线", _pts(ox3, path), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.20, const_width=20.0)
    for path in r3["eib"]:
        b.add_lwpoly("SCX-布线-KNX通讯线", _pts(ox3, path), color=100, ltype="KNX_LINE", ltscale=1.0, const_width=20.0)
    b.place_block("SCX_SMART_BOX", *_pt(ox3, *SMART_BOX), sx=0.88, layer="SCX-设备-智能点位")
    b.place_block("SCX_WEAK_BOX", *_pt(ox3, *WEAK_BOX), sx=0.88, rot=math.pi / 2, layer="SCX-设备-智能点位")
    for k, kpt in AC_HATCHES.items():
        b.place_block("SCX_AC_HATCH", *_pt(ox3, *kpt), sx=0.95, layer="SCX-设备-智能点位")
    for p in plan.panels:
        is_4k = p.room in FOUR_KEY_ROOMS
        blk = "SCX_KNX_PANEL" if is_4k else "SCX_KNX_PANEL_8"
        sc = 2.05 if is_4k else 1.85
        b.place_block(blk, *_pt(ox3, p.x, p.y), sx=sc, rot=p.rotation, layer="SCX-设备-智能点位")
    for s in plan.sensors:
        sx, sy = _pt(ox3, *s)
        b.place_block("SCX_PRESENCE_SENSOR", sx, sy, sx=0.95, layer="SCX-设备-智能点位", color=252)
        b.add_mtext("SCX-图例与文字", sx, sy - 230.0, "人在传感器", height=115.0, attach=2, color=1)
    for m in CURTAIN_MOTORS:
        blk = "SCX_OPEN_CURTAIN_MOTOR" if m["kind"] == "open" else "SCX_ROLLER_MOTOR"
        b.place_block(blk, *_pt(ox3, *m["pt"]), sx=1.05, rot=m["rot"], layer="SCX-设备-智能点位")

    # P004 照明电源布线图 (v2.1 — rotated StrongBox Q, 4 independent star BV 2*2.5 feeders -> K1-K4 borders!)
    ox4 = 4 * SHEET_PITCH_X
    b.draw_sheet_frame(ox4, 0.0, PROJECT_NAME, "照明电源布线图", "P004", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox4, "LXW_SCX_PLAN_GREY", show_rooms=True)
    b.draw_left_legend(
        ox4,
        0.0,
        [
            {"kind": "block", "block": "SCX_POWER_BOX", "scale": 1.65, "y": 7250.0, "label": "强电箱（原建筑Q）"},
            {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 5850.0, "label": "智能机箱（Q-54+）"},
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 4450.0, "label": "空调检修口（K1-K4）"},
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
    b.place_block("SCX_POWER_BOX", *_pt(ox4, *POWER_BOX), sx=0.95, rot=math.pi / 2.0, layer="SCX-设备-智能点位")
    b.place_block("SCX_SMART_BOX", *_pt(ox4, *SMART_BOX), sx=0.88, layer="SCX-设备-智能点位")
    for k, kpt in AC_HATCHES.items():
        b.place_block("SCX_AC_HATCH", *_pt(ox4, *kpt), sx=0.95, layer="SCX-设备-智能点位")

    # P005 灯具布线图 (v2.1 — K1-K4, NO dining chandelier on DALI, true geometric parallel OFFSET, lts 1.0/0.10!)
    ox5 = 5 * SHEET_PITCH_X
    b.draw_sheet_frame(ox5, 0.0, PROJECT_NAME, "灯具布线图", "P005", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox5, "LXW_SCX_CEIL_GREY", show_rooms=False)
    b.draw_left_legend(
        ox5,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 8250.0, "label": "空调检修口（K1-K4）"},
            {"kind": "block", "block": "SCX_SPOT_75", "scale": 2.40, "y": 6900.0, "label": "75射灯（37只）"},
            {"kind": "block", "block": "SCX_SPOT_55", "scale": 2.60, "y": 5600.0, "label": "55射灯（11只）"},
            {"kind": "block", "block": "SCX_MAG_GRILLE", "scale": 1.25, "rot": math.pi / 2, "y": 4300.0, "label": "磁吸格栅灯（3只）"},
            {"kind": "wire", "layer": "SCX-布线-照明电源1.5", "color": 30, "ltype": "BV2X1.5_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2900.0, "label": "照明电源零火线 BV 2*1.5"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.10, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1700.0, "label": "Dali通讯线 RVVP 2*0.75"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    for orange_pts, blue_pts in build_p005_zone_chains(plan):
        b.add_lwpoly("SCX-布线-照明电源1.5", _pts(ox5, orange_pts), color=30, ltype="BV2X1.5_LINE", ltscale=1.00, const_width=20.0)
        b.add_lwpoly("SCX-布线-DALI通讯线", _pts(ox5, blue_pts), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.10, const_width=20.0)
    for k, kpt in AC_HATCHES.items():
        b.place_block("SCX_AC_HATCH", *_pt(ox5, *kpt), sx=0.95, layer="SCX-设备-智能点位")
    for x, y in plan.spots_75:
        b.place_block("SCX_SPOT_75", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")
    for x, y in plan.spots_55:
        b.place_block("SCX_SPOT_55", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")
    for x, y, _, _ in plan.grilles:
        b.place_block("SCX_MAG_GRILLE", *_pt(ox5, x, y), sx=1.0, layer="SCX-设备-智能点位")

    # P006 吊顶灯带布线图 (v2.1 — K1-K4 unified, dining chandelier added, no TV/wall strips, ACI 140 + SCX_LED_START_DOT!)
    ox6 = 6 * SHEET_PITCH_X
    b.draw_sheet_frame(ox6, 0.0, PROJECT_NAME, "吊顶灯带布线图", "P006", DRAW_DATE, DESIGNER, REVIEWER)
    _place_base(ox6, "LXW_SCX_CEIL_GREY", show_rooms=False)
    b.draw_left_legend(
        ox6,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 5850.0, "label": "空调检修口（K1-K4 驱动位）"},
            {"kind": "block", "block": "SCX_CHANDELIER", "scale": 1.05, "y": 4450.0, "label": "餐厅吊灯（1盏，DR开闭）"},
            {"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3100.0, "label": "高位/中位/低位灯带 LED"},
            {"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 140, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1900.0, "label": "灯带/吊灯回路线 RVV 3*0.75"},
        ],
        icon_cx=1450.0,
        text_x=2200.0,
        text_h=205.0,
    )
    # 14 independent sky-blue (ACI 140) circuits + solid start dots (SCX_LED_START_DOT r=40mm)
    for dot_pt, loop in build_p006_strip_loops(plan):
        b.add_lwpoly("SCX-布线-灯带回路线", _pts(ox6, loop), color=140, ltype="Continuous", const_width=20.0)
        b.place_block("SCX_LED_START_DOT", *_pt(ox6, *dot_pt), sx=1.0, layer="SCX-设备-智能点位", color=140)
    # Red LED_LINE authentic ceiling & bath strips (NO living TV wall strips!)
    for kind, x0, y0, x1, y1 in p006_strips:
        if kind == "RECT":
            p1, p2, p3, p4 = _pt(ox6, x0, y0), _pt(ox6, x1, y0), _pt(ox6, x1, y1), _pt(ox6, x0, y1)
            b.add_lwpoly("SCX-灯带-吊顶与木作", [p1, p2, p3, p4], closed=True, color=1, ltype="LED_LINE", ltscale=1.2, const_width=0.0)
        else:
            p1, p2 = _pt(ox6, x0, y0), _pt(ox6, x1, y1)
            b.add_line("SCX-灯带-吊顶与木作", p1[0], p1[1], p2[0], p2[1], color=1, ltype="LED_LINE", ltscale=1.2)
    # Dining Chandelier on P006 (independent DR switch circuit!)
    for x, y in plan.chandeliers:
        b.place_block("SCX_CHANDELIER", *_pt(ox6, x, y), sx=1.0, layer="SCX-设备-智能点位")
    # Clean bathroom mid/low strip labels only
    for lx, ly, txt in [
        (-6300.0, -2700.0, "主卫中/低位灯带"),
        (-1680.0, -1850.0, "客卫中/低位灯带"),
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
    for kind, rp1, rp2, rlpt, rtpt in light_dims:
        p1 = _pt(ox8, rp1[0], rp1[1])
        p2 = _pt(ox8, rp2[0], rp2[1])
        p_line = _pt(ox8, rlpt[0], rlpt[1])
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

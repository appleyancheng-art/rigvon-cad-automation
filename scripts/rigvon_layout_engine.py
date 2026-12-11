"""Reusable Rigvon CAD layout engine: PDF vector affine extraction, algorithmic spotlight dimensioning,
clean orthogonal 220V/DALI/EIB routing, and curved LED strip spline routing."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from pathlib import Path
import pymupdf as fitz


@dataclass
class ExtractedPlan:
    width_mm: float
    height_mm: float
    spots_75: list[tuple[float, float]] = field(default_factory=list)
    spots_55: list[tuple[float, float]] = field(default_factory=list)
    grilles: list[tuple[float, float, float, float]] = field(default_factory=list)  # (cx, cy, w, h)
    # LED strips: (kind "RECT"|"LINE", x0, y0, x1, y1)
    leds_high: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    leds_mid: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    leds_low: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    leds_wood: list[tuple[str, float, float, float, float]] = field(default_factory=list)
    panels: list[tuple[float, float]] = field(default_factory=list)
    sensors: list[tuple[float, float]] = field(default_factory=list)
    curtains_open: list[tuple[float, float]] = field(default_factory=list)
    curtains_roller: list[tuple[float, float]] = field(default_factory=list)
    room_labels: list[tuple[str, float, float]] = field(default_factory=list)


def _find_dim_anchors(page: fitz.Page, expected_w_range=(850, 1000), expected_h_range=(700, 820)) -> tuple[float, float, float, float]:
    """Locate exact outer horizontal & vertical dimension line spans on a Keynote proposal page."""
    h_lines, v_lines = [], []
    for d in page.get_drawings():
        r = d["rect"]
        if r.x0 < 500 or r.width > 1350 or r.height > 1020:
            continue
        if r.height < 2.5 and expected_w_range[0] < r.width < expected_w_range[1]:
            h_lines.append((r.x0, r.x1, r.width))
        if r.width < 2.5 and expected_h_range[0] < r.height < expected_h_range[1]:
            v_lines.append((r.y0, r.y1, r.height))
    if not h_lines or not v_lines:
        raise RuntimeError(f"Could not locate outer dimension anchor lines on PDF page {page.number + 1}")
    # Pick longest matching outer dimension line
    hl = max(h_lines, key=lambda t: t[2])
    vl = max(v_lines, key=lambda t: t[2])
    return hl[0], hl[1], vl[0], vl[1]


def extract_longxiwan_proposal(pdf_path: Path, width_mm: float = 14810.0, height_mm: float = 12170.0) -> ExtractedPlan:
    """Extract all lights, LED strips, panels, sensors, curtains, and room labels via exact dimension-line affine mapping."""
    doc = fitz.open(str(pdf_path))
    plan = ExtractedPlan(width_mm=width_mm, height_mm=height_mm)

    # Calibrate Lighting pages (P15..P19)
    lx0, lx1, ly0, ly1 = _find_dim_anchors(doc[14])

    def map_light(px: float, py: float) -> tuple[float, float]:
        x = -width_mm / 2.0 + (px - lx0) / (lx1 - lx0) * width_mm
        y = +height_mm / 2.0 - (py - ly0) / (ly1 - ly0) * height_mm
        return round(x, 1), round(y, 1)

    # P15: Spotlights & Grille lights
    for d in doc[14].get_drawings():
        f = d.get("fill")
        if not f:
            continue
        rgb = tuple(round(c, 2) for c in f)
        r = d["rect"]
        mx, my = (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0
        if rgb == (0.93, 0.13, 0.05):
            plan.spots_75.append(map_light(mx, my))
        elif rgb == (0.0, 0.63, 1.0):
            plan.spots_55.append(map_light(mx, my))
        elif rgb == (0.38, 0.85, 0.21):
            p0 = map_light(r.x0, r.y0)
            p1 = map_light(r.x1, r.y1)
            plan.grilles.append((round((p0[0] + p1[0]) / 2, 1), round((p0[1] + p1[1]) / 2, 1),
                                 round(abs(p1[0] - p0[0]), 1), round(abs(p1[1] - p0[1]), 1)))

    # P16..P19: LED Strips (exact rectangles vs strictly axis-aligned centerlines!)
    led_specs = [
        (15, (0.93, 0.13, 0.05), plan.leds_high),
        (16, (1.0, 0.26, 0.63), plan.leds_mid),
        (17, (0.38, 0.85, 0.21), plan.leds_low),
        (18, (0.95, 0.45, 0.0), plan.leds_wood),
    ]
    for pg_idx, target_rgb, out_list in led_specs:
        for d in doc[pg_idx].get_drawings():
            f = d.get("fill")
            if not f or tuple(round(c, 2) for c in f) != target_rgb:
                continue
            r = d["rect"]
            if r.width > 20.0 and r.height > 20.0:
                # Closed ceiling cove rectangle (inset by half stroke ~3.5pt so line sits right on cove)
                p0 = map_light(r.x0 + 3.5, r.y0 + 3.5)
                p1 = map_light(r.x1 - 3.5, r.y1 - 3.5)
                out_list.append(("RECT", min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1])))
            elif r.width >= r.height:
                # Strictly horizontal LED strip along vertical midpoint
                my = (r.y0 + r.y1) / 2.0
                p0 = map_light(r.x0, my)
                p1 = map_light(r.x1, my)
                out_list.append(("LINE", p0[0], p0[1], p1[0], p1[1]))
            else:
                # Strictly vertical LED strip along horizontal midpoint
                mx = (r.x0 + r.x1) / 2.0
                p0 = map_light(mx, r.y0)
                p1 = map_light(mx, r.y1)
                out_list.append(("LINE", p0[0], p0[1], p1[0], p1[1]))

    # Calibrate Device pages (P22..P25)
    dx0, dx1, dy0, dy1 = _find_dim_anchors(doc[24])

    def map_dev(px: float, py: float) -> tuple[float, float]:
        x = -width_mm / 2.0 + (px - dx0) / (dx1 - dx0) * width_mm
        y = +height_mm / 2.0 - (py - dy0) / (dy1 - dy0) * height_mm
        return round(x, 1), round(y, 1)

    raw_curtains: list[tuple[float, float]] = []
    for d in doc[24].get_drawings():
        f = d.get("fill")
        r = d["rect"]
        if not f or not (10 < r.width < 80 and 10 < r.height < 80):
            continue
        rgb = tuple(round(c, 2) for c in f)
        mx, my = (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0
        pt = map_dev(mx, my)
        if rgb == (0.09, 0.9, 0.81):
            plan.panels.append(pt)
        elif rgb == (0.93, 0.13, 0.05):
            plan.sensors.append(pt)
        elif rgb == (0.95, 0.45, 0.0):
            raw_curtains.append(pt)

    # Classify curtains matching BOM (3 open curtains: Master bed double-track + Living south balcony; 4 roller blinds: South bed + North bed + Dining north x2)
    for rx, ry in raw_curtains:
        if ry > 3000 and rx < 4500:  # Master bedroom top-left (2) + Living room top balcony (1)
            plan.curtains_open.append((rx, ry))
        else:
            plan.curtains_roller.append((rx, ry))

    # Room labels from P25
    known_rooms = {"主卧室", "书房", "客厅", "南次室", "玄关", "主卫", "北次卧", "客卫", "餐厅"}
    for b in doc[24].get_text("dict")["blocks"]:
        for line in b.get("lines", []):
            txt = "".join(s["text"] for s in line["spans"]).strip()
            if txt in known_rooms:
                bb = line["bbox"]
                mx, my = (bb[0] + bb[2]) / 2.0, (bb[1] + bb[3]) / 2.0
                rx, ry = map_dev(mx, my)
                plan.room_labels.append((txt, rx, ry))

    return plan


def parse_cad_segments(lsp_path: Path, cx: float, cy: float) -> list[tuple[float, float, float, float]]:
    """Parse relative LINE segments from an exported clean LISP base."""
    txt = lsp_path.read_text(encoding="gb18030", errors="replace")
    p10_re = re.compile(r"\(10\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
    p11_re = re.compile(r"\(11\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
    segs = []
    for line in txt.splitlines():
        if not line.startswith("(if (entmake") or '(0 . "LINE")' not in line:
            continue
        m10, m11 = p10_re.search(line), p11_re.search(line)
        if m10 and m11:
            x1, y1 = float(m10.group(1)) - cx, float(m10.group(2)) - cy
            x2, y2 = float(m11.group(1)) - cx, float(m11.group(2)) - cy
            if abs(x1) < 10000 and abs(y1) < 10000:
                segs.append((x1, y1, x2, y2))
    return segs


def _has_wall_between(
    p1: tuple[float, float],
    p2: tuple[float, float],
    h_walls: list[tuple[float, float, float]],  # (y, x_min, x_max)
    v_walls: list[tuple[float, float, float]],  # (x, y_min, y_max)
) -> bool:
    """Return True if a substantial architectural wall crosses between two nearly collinear points."""
    x1, y1 = p1
    x2, y2 = p2
    if abs(y1 - y2) <= abs(x1 - x2):
        # Horizontal pair: check vertical walls crossing x in (min+60, max-60) at y_mid
        xa, xb = min(x1, x2) + 80, max(x1, x2) - 80
        ym = (y1 + y2) / 2.0
        for wx, wy1, wy2 in v_walls:
            if xa < wx < xb and wy1 - 100 <= ym <= wy2 + 100 and (wy2 - wy1) >= 600:
                return True
    else:
        # Vertical pair: check horizontal walls crossing y in (min+60, max-60) at x_mid
        ya, yb = min(y1, y2) + 80, max(y1, y2) - 80
        xm = (x1 + x2) / 2.0
        for wy, wx1, wx2 in h_walls:
            if ya < wy < yb and wx1 - 100 <= xm <= wx2 + 100 and (wx2 - wx1) >= 600:
                return True
    return False


def _nearest_wall(
    x: float,
    y: float,
    direction: str,  # 'L','R','U','D'
    h_walls: list[tuple[float, float, float]],
    v_walls: list[tuple[float, float, float]],
    max_dist: float = 2800.0,
) -> float | None:
    """Find nearest substantial wall/cove edge in a cardinal direction from (x, y)."""
    best = None
    if direction in ("L", "R"):
        for wx, wy1, wy2 in v_walls:
            if (wy2 - wy1) < 400 or not (wy1 - 50 <= y <= wy2 + 50):
                continue
            d = (x - wx) if direction == "L" else (wx - x)
            if 80 < d < max_dist and (best is None or d < abs(x - best)):
                best = wx
    else:
        for wy, wx1, wx2 in h_walls:
            if (wx2 - wx1) < 400 or not (wx1 - 50 <= x <= wx2 + 50):
                continue
            d = (wy - y) if direction == "U" else (y - wy)
            if 80 < d < max_dist and (best is None or d < abs(y - best)):
                best = wy
    return best


def compute_light_dimensions(
    plan: ExtractedPlan,
    cad_segs: list[tuple[float, float, float, float]],
) -> list[tuple[str, tuple[float, float], tuple[float, float], tuple[float, float]]]:
    """Generate clean, collision-free architectural lighting dimensions (type 'H'|'V', p1, p2, dim_line_pt)."""
    h_walls = [(y1, min(x1, x2), max(x1, x2)) for x1, y1, x2, y2 in cad_segs if abs(y1 - y2) < 5.0 and abs(x2 - x1) >= 400]
    v_walls = [(x1, min(y1, y2), max(y1, y2)) for x1, y1, x2, y2 in cad_segs if abs(x1 - x2) < 5.0 and abs(y2 - y1) >= 400]

    pts = list(plan.spots_75) + list(plan.spots_55) + [(g[0], g[1]) for g in plan.grilles]
    dims: list[tuple[str, tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    placed_boxes: list[tuple[float, float, float, float]] = []

    def try_add(kind: str, p1: tuple[float, float], p2: tuple[float, float], offset: float) -> bool:
        dist = abs(p2[0] - p1[0]) if kind == "H" else abs(p2[1] - p1[1])
        if dist < 130.0:
            return False
        if kind == "H":
            ly = max(p1[1], p2[1]) + offset if offset > 0 else min(p1[1], p2[1]) + offset
            mx = (p1[0] + p2[0]) / 2.0
            box = (mx - 220, ly - 130, mx + 220, ly + 130)
            lpt = (mx, ly)
        else:
            lx = max(p1[0], p2[0]) + offset if offset > 0 else min(p1[0], p2[0]) + offset
            my = (p1[1] + p2[1]) / 2.0
            box = (lx - 130, my - 220, lx + 130, my + 220)
            lpt = (lx, my)
        for bx0, by0, bx1, by1 in placed_boxes:
            if not (box[2] < bx0 or box[0] > bx1 or box[3] < by0 or box[1] > by1):
                return False
        placed_boxes.append(box)
        dims.append((kind, p1, p2, lpt))
        return True

    # 1. Cluster horizontal rows (|dy| < 110mm) and split at walls
    used_h = set()
    sorted_by_y = sorted(enumerate(pts), key=lambda t: (-t[1][1], t[1][0]))
    h_chains: list[list[tuple[float, float]]] = []
    for idx, p in sorted_by_y:
        if idx in used_h:
            continue
        row = [(idx, p)]
        for j, q in sorted_by_y:
            if j != idx and j not in used_h and abs(q[1] - p[1]) < 110.0:
                row.append((j, q))
        row.sort(key=lambda t: t[1][0])
        # Split into contiguous wall-free runs
        run = [row[0]]
        for k in range(1, len(row)):
            prev_p, cur_p = run[-1][1], row[k][1]
            if (cur_p[0] - prev_p[0]) < 3600.0 and not _has_wall_between(prev_p, cur_p, h_walls, v_walls):
                run.append(row[k])
            else:
                if len(run) >= 2:
                    h_chains.append([t[1] for t in run])
                    used_h.update(t[0] for t in run)
                run = [row[k]]
        if len(run) >= 2:
            h_chains.append([t[1] for t in run])
            used_h.update(t[0] for t in run)

    for chain in h_chains:
        # Place top balcony/north-edge row dimensions cleanly BELOW the lights to avoid top ceiling beam clutter
        avg_y = sum(p[1] for p in chain) / len(chain)
        off = -290.0 if avg_y > 4600.0 else 260.0
        # Left wall anchor -> first light
        wl = _nearest_wall(chain[0][0], chain[0][1], "L", h_walls, v_walls, max_dist=2200.0)
        if wl is not None:
            try_add("H", (wl, chain[0][1]), chain[0], off)
        # Light-to-light spacings
        for a, b in zip(chain, chain[1:]):
            if not try_add("H", a, b, off):
                try_add("H", a, b, -off)
        # Last light -> right wall anchor
        wr = _nearest_wall(chain[-1][0], chain[-1][1], "R", h_walls, v_walls, max_dist=2200.0)
        if wr is not None:
            try_add("H", chain[-1], (wr, chain[-1][1]), off)

    # 2. Cluster vertical columns (|dx| < 110mm) and split at walls
    used_v = set()
    sorted_by_x = sorted(enumerate(pts), key=lambda t: (t[1][0], -t[1][1]))
    v_chains: list[list[tuple[float, float]]] = []
    for idx, p in sorted_by_x:
        if idx in used_v:
            continue
        col = [(idx, p)]
        for j, q in sorted_by_x:
            if j != idx and j not in used_v and abs(q[0] - p[0]) < 110.0:
                col.append((j, q))
        col.sort(key=lambda t: -t[1][1])  # top to bottom
        run = [col[0]]
        for k in range(1, len(col)):
            prev_p, cur_p = run[-1][1], col[k][1]
            if (prev_p[1] - cur_p[1]) < 3600.0 and not _has_wall_between(prev_p, cur_p, h_walls, v_walls):
                run.append(col[k])
            else:
                if len(run) >= 2:
                    v_chains.append([t[1] for t in run])
                    used_v.update(t[0] for t in run)
                run = [col[k]]
        if len(run) >= 2:
            v_chains.append([t[1] for t in run])
            used_v.update(t[0] for t in run)

    for chain in v_chains:
        off = -320.0
        wt = _nearest_wall(chain[0][0], chain[0][1], "U", h_walls, v_walls, max_dist=2200.0)
        if wt is not None:
            if not try_add("V", (chain[0][0], wt), chain[0], off):
                try_add("V", (chain[0][0], wt), chain[0], -off)
        for a, b in zip(chain, chain[1:]):
            if not try_add("V", a, b, off):
                try_add("V", a, b, -off)
        wb = _nearest_wall(chain[-1][0], chain[-1][1], "D", h_walls, v_walls, max_dist=2200.0)
        if wb is not None:
            if not try_add("V", chain[-1], (chain[-1][0], wb), off):
                try_add("V", chain[-1], (chain[-1][0], wb), -off)

    # 3. Single isolated lights not covered in both H and V -> give wall anchor in nearest H & V direction
    for idx, p in enumerate(pts):
        if idx not in used_h:
            wl = _nearest_wall(p[0], p[1], "L", h_walls, v_walls, 2200.0)
            wr = _nearest_wall(p[0], p[1], "R", h_walls, v_walls, 2200.0)
            cand = wl if (wl is not None and (wr is None or (p[0] - wl) <= (wr - p[0]))) else wr
            if cand is not None:
                try_add("H", (min(p[0], cand), p[1]), (max(p[0], cand), p[1]), 220.0)
        if idx not in used_v:
            wt = _nearest_wall(p[0], p[1], "U", h_walls, v_walls, 2200.0)
            wb = _nearest_wall(p[0], p[1], "D", h_walls, v_walls, 2200.0)
            cand = wt if (wt is not None and (wb is None or (wt - p[1]) <= (p[1] - wb))) else wb
            if cand is not None:
                try_add("V", (p[0], max(p[1], cand)), (p[0], min(p[1], cand)), -280.0)

    return dims


def _ortho_path_2seg(a: tuple[float, float], b: tuple[float, float], horiz_first: bool = True) -> list[tuple[float, float]]:
    if abs(a[0] - b[0]) < 5 or abs(a[1] - b[1]) < 5:
        return [a, b]
    mid = (b[0], a[1]) if horiz_first else (a[0], b[1])
    return [a, mid, b]


def _build_zone_tree_orthogonal(
    points: list[tuple[float, float]],
    entry_pt: tuple[float, float],
) -> list[list[tuple[float, float]]]:
    """Connect a room's points with clean orthogonal Prim-MST segments anchored at entry_pt."""
    if not points:
        return []
    # First cluster tightly collinear lights (e.g., 3x 55-spots in a vertical line, or 4 balcony lights in a row)
    # Using Manhattan Prim MST from entry_pt produces zero diagonal spaghetti and minimal wire length!
    connected = [entry_pt]
    remaining = list(points)
    polylines: list[list[tuple[float, float]]] = []
    while remaining:
        best_dist = 1e18
        best_c = connected[0]
        best_i = 0
        for i, rp in enumerate(remaining):
            for cp in connected:
                # Slight bonus for exact H or V alignment so rows/cols chain straight!
                dx, dy = abs(rp[0] - cp[0]), abs(rp[1] - cp[1])
                align_penalty = 0.0 if (dx < 120 or dy < 120) else 250.0
                d = dx + dy + align_penalty
                if d < best_dist:
                    best_dist = d
                    best_c = cp
                    best_i = i
        nxt = remaining.pop(best_i)
        # Prefer running along the longer axis first, or snapping minor offset (<40mm) cleanly
        dx, dy = abs(nxt[0] - best_c[0]), abs(nxt[1] - best_c[1])
        polylines.append(_ortho_path_2seg(best_c, nxt, horiz_first=(dx >= dy)))
        connected.append(nxt)
    return polylines


def _room_id(rx: float, ry: float) -> str:
    """Assign a spatial room zone for clean corridor-fed architectural circuit routing."""
    if ry > 4350 and -4500 <= rx < 4200:
        return "balcony_s"
    if rx < -3650 and ry >= 650:
        return "master_bed"
    if rx < -3650 and -800 <= ry < 650:
        return "master_cloak"
    if rx < -5200 and ry < -800:
        return "master_bath"
    if -5200 <= rx < -2300 and ry < -800:
        return "north_bed"
    if -3650 <= rx < -500 and ry >= -50:
        return "study"
    if -2300 <= rx < -550 and ry < -800:
        return "guest_bath"
    if -500 <= rx < 4250 and ry >= 150:
        return "living"
    if rx >= 4250 and ry >= 550:
        return "south_bed"
    if rx >= 4250 and -1200 <= ry < 550:
        return "entrance"
    if -550 <= rx < 4250 and ry < -750:
        return "dining"
    return "hallway"


# Corridor trunk entry point for each room zone (sits cleanly on the apartment's real hallway/doorways!)
ROOM_HUBS: dict[str, tuple[float, float]] = {
    "master_bed": (-3900.0, 200.0),
    "master_cloak": (-3900.0, -380.0),
    "master_bath": (-5250.0, -700.0),
    "north_bed": (-3500.0, -1100.0),
    "study": (-2100.0, -320.0),
    "guest_bath": (-1550.0, -1050.0),
    "balcony_s": (1500.0, 4800.0),
    "living": (1800.0, -150.0),
    "south_bed": (4800.0, 400.0),
    "entrance": (5200.0, -450.0),
    "dining": (1800.0, -750.0),
    "hallway": (-500.0, -350.0),
}

WEST_ROOMS = {"master_bed", "master_cloak", "master_bath", "north_bed", "study", "guest_bath", "hallway"}
EAST_ROOMS = {"balcony_s", "living", "south_bed", "entrance", "dining"}


def route_lighting_orthogonal(
    plan: ExtractedPlan,
    cab_pt: tuple[float, float] = (5300.0, -3900.0),
    bus_offset_y: float = 0.0,
) -> list[list[tuple[float, float]]]:
    """Route 2-zone (West + East) clean orthogonal lighting circuits (used for P004 220V and P005 DALI)."""
    all_lights = list(plan.spots_75) + list(plan.spots_55) + [(g[0], g[1]) for g in plan.grilles]
    by_room: dict[str, list[tuple[float, float]]] = {}
    for pt in all_lights:
        by_room.setdefault(_room_id(pt[0], pt[1]), []).append(pt)

    polylines: list[list[tuple[float, float]]] = []

    # Two parallel hallway trunks returning neatly to top of Smart Cabinet (zero collision!)
    y_west = -380.0 + bus_offset_y
    y_east = -220.0 + bus_offset_y
    cab_top_w = (cab_pt[0] - 220.0, cab_pt[1] + 1100.0)
    cab_top_e = (cab_pt[0] + 220.0, cab_pt[1] + 1100.0)

    # Trunk 1: West Wing (-5250, y_west) -> (cab_top_w.x, y_west) -> cab_top_w
    polylines.append([(-5250.0, y_west), (cab_top_w[0], y_west), cab_top_w])
    # Trunk 2: East Wing (1800, y_east) -> (cab_top_e.x, y_east) -> cab_top_e
    polylines.append([(1800.0, y_east), (cab_top_e[0], y_east), cab_top_e])

    for room, pts in by_room.items():
        hx, hy = ROOM_HUBS[room]
        trunk_y = y_west if room in WEST_ROOMS else y_east
        if room == "balcony_s":
            # Feed South Balcony cleanly up the living room right wall from East trunk!
            polylines.append([(3850.0, y_east), (3850.0, 4800.0), (hx, hy)])
        else:
            # Drop cleanly vertically from hallway trunk to room hub
            if abs(hy - trunk_y) > 5:
                polylines.append([(hx, trunk_y), (hx, hy)])
        polylines.extend(_build_zone_tree_orthogonal(pts, (hx, hy)))

    return polylines


def route_eib_orthogonal(
    plan: ExtractedPlan,
    cab_pt: tuple[float, float] = (5300.0, -3900.0),
) -> list[list[tuple[float, float]]]:
    """Route clean wall-hugging orthogonal daisy-chain EIB bus (2 loops: West + East) for P007."""
    all_devs = list(plan.panels) + list(plan.sensors) + list(plan.curtains_open) + list(plan.curtains_roller)
    by_room: dict[str, list[tuple[float, float]]] = {}
    for pt in all_devs:
        by_room.setdefault(_room_id(pt[0], pt[1]), []).append(pt)

    polylines: list[list[tuple[float, float]]] = []
    y_west = -460.0
    y_east = -280.0
    cab_top_w = (cab_pt[0] - 240.0, cab_pt[1] + 1100.0)
    cab_top_e = (cab_pt[0] + 240.0, cab_pt[1] + 1100.0)

    # Main hallway EIB bus spines (West loop + East loop into Smart Cabinet)
    polylines.append([(-6200.0, y_west), (cab_top_w[0], y_west), cab_top_w])
    polylines.append([(300.0, y_east), (cab_top_e[0], y_east), cab_top_e])

    # Route each room cleanly via nearest-neighbor orthogonal daisy-chain from its hallway entry
    for room, pts in by_room.items():
        hx, hy = ROOM_HUBS[room]
        trunk_y = y_west if room in WEST_ROOMS else y_east
        if room == "balcony_s":
            # Feed South Balcony curtains cleanly up the corridor/column shaft at x=3900
            polylines.append([(3900.0, y_east), (3900.0, 5600.0)])
            entry = (3900.0, 5600.0)
        elif room == "master_bed":
            # Feed Master Bedroom via left wall perimeter from hallway (matching human P007!)
            polylines.append([(-6200.0, y_west), (-6200.0, 950.0)])
            entry = (-6200.0, 950.0)
        elif room == "south_bed":
            polylines.append([(4600.0, y_east), (4600.0, 950.0)])
            entry = (4600.0, 950.0)
        elif room == "dining":
            polylines.append([(300.0, y_east), (300.0, -4500.0)])
            entry = (300.0, -4500.0)
        else:
            if abs(hy - trunk_y) > 5:
                polylines.append([(hx, trunk_y), (hx, hy)])
            entry = (hx, hy)

        # Daisy-chain devices inside the room cleanly (greedy nearest neighbor with wall-hugging L-bends)
        cur = entry
        rem = list(pts)
        while rem:
            nxt = min(rem, key=lambda p: abs(p[0] - cur[0]) + abs(p[1] - cur[1]))
            rem.remove(nxt)
            # Wall-hugging heuristic: go vertical first for master/south beds, horizontal first for horizontal edges
            hf = room in ("balcony_s", "entrance", "hallway", "dining")
            polylines.append(_ortho_path_2seg(cur, nxt, horiz_first=hf))
            cur = nxt

    return polylines


def _sample_bezier_curve(
    p0: tuple[float, float],
    p1: tuple[float, float],
    bend: float = 0.25,
    steps: int = 12,
) -> list[tuple[float, float]]:
    """Sample a graceful smooth quadratic Bézier curve between p0 and p1 for P006 LED wiring."""
    mx, my = (p0[0] + p1[0]) / 2.0, (p0[1] + p1[1]) / 2.0
    dx, dy = p1[0] - p0[0], p1[1] - p0[1]
    # Perpendicular normal
    nx, ny = -dy * bend, dx * bend
    cx, cy = mx + nx, my + ny
    out = []
    for i in range(steps + 1):
        t = i / steps
        x = (1 - t) ** 2 * p0[0] + 2 * (1 - t) * t * cx + t ** 2 * p1[0]
        y = (1 - t) ** 2 * p0[1] + 2 * (1 - t) * t * cy + t ** 2 * p1[1]
        out.append((round(x, 1), round(y, 1)))
    return out


def route_led_curves(plan: ExtractedPlan) -> list[list[tuple[float, float]]]:
    """Generate graceful smooth curved LED wiring (P006) connecting all 50 LED strips to room driver hubs."""
    all_leds = plan.leds_high + plan.leds_mid + plan.leds_low + plan.leds_wood
    # Room driver / ceiling inspection hatch hubs (where 24V dimming drivers live, matching human P006!)
    driver_hubs: dict[str, tuple[float, float]] = {
        "master_bed": (-4100.0, 420.0),
        "master_cloak": (-4100.0, 420.0),
        "master_bath": (-5800.0, -780.0),
        "north_bed": (-3500.0, -1250.0),
        "study": (-850.0, 420.0),
        "guest_bath": (-1550.0, -780.0),
        "balcony_s": (50.0, 4550.0),
        "living": (3850.0, 4550.0),
        "south_bed": (4600.0, 750.0),
        "entrance": (5500.0, -450.0),
        "dining": (1800.0, -900.0),
        "hallway": (-850.0, 420.0),
    }

    curves: list[list[tuple[float, float]]] = []
    for idx, (kind, x0, y0, x1, y1) in enumerate(all_leds):
        mx, my = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        room = _room_id(mx, my)
        hub = driver_hubs[room]
        # Pick the closest point on the LED strip (endpoint or rect edge midpoint) to the driver hub
        if kind == "RECT":
            cands = [(mx, y0), (mx, y1), (x0, my), (x1, my)]
        else:
            cands = [(x0, y0), (x1, y1), (mx, my)]
        tap = min(cands, key=lambda p: math.hypot(p[0] - hub[0], p[1] - hub[1]))
        if math.hypot(tap[0] - hub[0], tap[1] - hub[1]) < 80:
            continue
        # Alternate bend sign slightly so multiple strips fanning into one hub look like graceful hand-drawn arcs!
        bend = 0.22 if (idx % 2 == 0) else -0.18
        curves.append(_sample_bezier_curve(tap, hub, bend=bend, steps=12))

    # Connect balcony/living hubs gracefully across top to master/study hubs (like human P006!)
    curves.append(_sample_bezier_curve((-4100.0, 420.0), (-850.0, 420.0), bend=0.15, steps=14))
    curves.append(_sample_bezier_curve((-850.0, 420.0), (50.0, 4550.0), bend=-0.16, steps=14))
    curves.append(_sample_bezier_curve((50.0, 4550.0), (3850.0, 4550.0), bend=-0.12, steps=14))
    curves.append(_sample_bezier_curve((3850.0, 4550.0), (4600.0, 750.0), bend=-0.18, steps=14))
    curves.append(_sample_bezier_curve((4600.0, 750.0), (5500.0, -450.0), bend=-0.20, steps=12))
    curves.append(_sample_bezier_curve((1800.0, -900.0), (5500.0, -450.0), bend=0.14, steps=14))
    curves.append(_sample_bezier_curve((-1550.0, -780.0), (-850.0, 420.0), bend=0.18, steps=12))
    curves.append(_sample_bezier_curve((-3500.0, -1250.0), (-4100.0, 420.0), bend=-0.18, steps=12))
    curves.append(_sample_bezier_curve((-5800.0, -780.0), (-4100.0, 420.0), bend=-0.18, steps=12))
    return curves

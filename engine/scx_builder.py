"""Reusable Rigvon 沈晨笑标准版 (Shen Chenxiao Edition v4.0) CAD Drawing Engine.

Provides high-level, clean, zero-offset APIs built on top of:
  - templates/rigvon_scx_standard.dwg (49 1:1 centered SCX_* blocks + authentic complex linetypes)
  - engine/cad_engine.py (RigvonCadSession)
  - v2.1 Human-Review-Validated Routing Primitives:
      * simplify_ortho_polyline
      * offset_ortho_polyline (true geometric miter CAD OFFSET — zero diagonal corner crossings)
      * trim_polyline_endpoints (stops cleanly on device symbol outer borders, never pierces icons)
      * route_edge_to_edge (clean hand-in-hand orthogonal segments between devices)

Designed for BOTH:
  1. 1:1 exact replication of the reviewed reference sheet
  2. All future Rigvon IntelliCasa smart home construction drawing projects.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Iterable

from cad_engine import RigvonCadSession, _lsp_str

ROOT = Path(__file__).resolve().parent.parent
SCX_TEMPLATE = ROOT / "templates" / "rigvon_scx_standard.dwg"
SCX_BLOCKS_JSON = ROOT / "templates" / "scx_native_blocks.json"

DEFAULT_CONTACT = "沈15858237221"
SHEET_W = 27181.9
SHEET_H = 19221.5
SHEET_PITCH_X = 32000.0  # Clean horizontal spacing between sheets starting at X=0
SHEET_PITCH_Y = 24000.0  # Clean vertical spacing between rows in 2D villa matrix layout


def dimension_factor(plan_s: float) -> float:
    """One millimetre must remain distinguishable at the sheet coordinate precision."""
    if not (0 < plan_s <= 1) or not math.isfinite(1 / plan_s) or plan_s < math.ulp(SHEET_PITCH_X * 12):
        raise ValueError("[F05] plan_scale must preserve millimetres and cannot exceed 1:1")
    return 1.0 / plan_s


def load_scx_blocks_meta(catalog=None, *, include_villa: bool = False) -> dict[str, dict]:
    if catalog is not None or SCX_BLOCKS_JSON.exists():
        from scx_template import LEGACY_BOX, LOGO, LOGO_BOX, dimensions, read_catalog
        blocks = (read_catalog(ROOT) if catalog is None else catalog)["blocks"].copy()
        if blocks[LOGO]["local_bbox"] == LEGACY_BOX:
            w, h = dimensions(LOGO, LOGO_BOX)
            blocks[LOGO] = dict(blocks[LOGO], local_bbox=list(LOGO_BOX), trim_body=list(LOGO_BOX), width=w, height=h)
        if include_villa:
            from scx_custom_symbols import VILLA_EXTENSION_BLOCKS_META
            for k, v in VILLA_EXTENSION_BLOCKS_META.items():
                blocks.setdefault(k, dict(v))
        return blocks
    return {}


def compute_block_plan_box(
    block_name: str,
    sx: float,
    plan_s: float = 0.96,
    rot: float = 0.0,
    tuck: float = 1.5,
    meta: dict[str, dict] | None = None,
) -> tuple[float, float, float, float]:
    """Compute exact 4-way (left, bottom, right, top) plan-relative half-extents directly from measured AutoCAD block geometry.

    Eliminates manual guesswork & 7-36mm zoom gaps forever!
    """
    m = meta if meta is not None else load_scx_blocks_meta()
    info = m.get(block_name, {})
    body = info.get("trim_body") or info.get("local_bbox")
    if not body or len(body) != 4:
        w = float(info.get("width", 200.0))
        h = float(info.get("height", 200.0))
        body = [-0.5 * w, -0.5 * h, 0.5 * w, 0.5 * h]
    x1, y1, x2, y2 = map(float, body)
    # Rotate the 4 corners by `rot` radians to handle 90/180/270 deg placements accurately
    c, s = math.cos(rot), math.sin(rot)
    corners = [(x * c - y * s, x * s + y * c) for x in (x1, x2) for y in (y1, y2)]
    r_xmin = min(px for px, _ in corners)
    r_xmax = max(px for px, _ in corners)
    r_ymin = min(py for _, py in corners)
    r_ymax = max(py for _, py in corners)
    k = float(sx) / float(plan_s)
    return (
        max(1.0, abs(r_xmin) * k - tuck),
        max(1.0, abs(r_ymin) * k - tuck),
        max(1.0, abs(r_xmax) * k - tuck),
        max(1.0, abs(r_ymax) * k - tuck),
    )


# ----------------------------------------------------------------------
# v2.1 Geometric Orthogonal Routing Helpers (Human-Review Verified!)
# ----------------------------------------------------------------------
def simplify_ortho_polyline(pts: list[tuple[float, float]], eps: float = 1.0) -> list[tuple[float, float]]:
    """Remove duplicate consecutive vertices and collinear redundant midpoints."""
    dedup: list[tuple[float, float]] = []
    for x, y in pts:
        if not dedup or math.hypot(x - dedup[-1][0], y - dedup[-1][1]) > eps:
            dedup.append((float(x), float(y)))
    if len(dedup) <= 2:
        return dedup
    out = [dedup[0]]
    for i in range(1, len(dedup) - 1):
        ax, ay = out[-1]
        bx, by = dedup[i]
        cx, cy = dedup[i + 1]
        # Skip collinear middle vertex if same direction (preserve 180-deg hairpins only if needed)
        v1x, v1y = bx - ax, by - ay
        v2x, v2y = cx - bx, cy - by
        cross = abs(v1x * v2y - v1y * v2x)
        dot = v1x * v2x + v1y * v2y
        if cross < eps * max(1.0, math.hypot(v1x, v1y), math.hypot(v2x, v2y)) and dot >= 0:
            continue
        out.append((bx, by))
    out.append(dedup[-1])
    return out


def offset_ortho_polyline(pts: list[tuple[float, float]], dist: float) -> list[tuple[float, float]]:
    """True geometric parallel miter offset (CAD OFFSET) for an orthogonal polyline.

    Unlike naive diagonal translation (x+dx, y+dy), every segment shifts strictly
    along its perpendicular normal by `dist` (+dist = left of travel, -dist = right),
    and every 90-degree corner intersects cleanly with ZERO self-crossing!
    """
    clean = simplify_ortho_polyline(pts)
    if len(clean) < 2 or abs(dist) < 1e-6:
        return clean

    # Build shifted segment lines: ((p1x, p1y), (p2x, p2y), (ux, uy))
    segs: list[tuple[tuple[float, float], tuple[float, float], tuple[float, float]]] = []
    for (x1, y1), (x2, y2) in zip(clean, clean[1:]):
        dx, dy = x2 - x1, y2 - y1
        ln = math.hypot(dx, dy)
        if ln < 1e-6:
            continue
        ux, uy = dx / ln, dy / ln
        # Left unit normal (-uy, ux)
        nx, ny = -uy * dist, ux * dist
        segs.append(((x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (ux, uy)))

    if not segs:
        return clean

    out: list[tuple[float, float]] = [segs[0][0]]
    for i in range(len(segs) - 1):
        (a1, a2, (u1x, u1y)) = segs[i]
        (b1, b2, (u2x, u2y)) = segs[i + 1]
        denom = u1x * u2y - u1y * u2x
        if abs(denom) > 1e-6:
            # Exact miter intersection of line (a1 + t*u1) and line (b1 + s*u2)
            rx, ry = b1[0] - a1[0], b1[1] - a1[1]
            t = (rx * u2y - ry * u2x) / denom
            ix, iy = a1[0] + t * u1x, a1[1] + t * u1y
            # Safety guard against extreme non-orthogonal spikes
            if math.hypot(ix - a2[0], iy - a2[1]) <= abs(dist) * 3.5:
                out.append((ix, iy))
            else:
                out.append(a2)
                out.append(b1)
        else:
            # 180-degree hairpin reversal or parallel continuation
            out.append(a2)
            out.append(b1)
    out.append(segs[-1][1])
    return simplify_ortho_polyline(out)


def _unpack_box(box: tuple[float, ...]) -> tuple[float, float, float, float]:
    """Normalize (hw, hh) or (left, bottom, right, top) positive half-extents into 4-tuple (lx, by, rx, ty)."""
    if len(box) == 4:
        return (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
    return (float(box[0]), float(box[1]), float(box[0]), float(box[1]))


def _trim_first_point_to_box(
    pts: list[tuple[float, float]],
    box: tuple[float, ...],
    margin: float = 0.0,
    box_center: tuple[float, float] | None = None,
) -> list[tuple[float, float]]:
    """Trim the beginning of a polyline so it starts cleanly FLUSH on the exact box boundary around box_center (default pts[0])."""
    lx, by, rx, ty = _unpack_box(box)
    if len(pts) < 2 or (lx <= 0 and by <= 0 and rx <= 0 and ty <= 0):
        return pts
    cx, cy = box_center if box_center is not None else pts[0]
    xmin, xmax = cx - lx - margin, cx + rx + margin
    ymin, ymax = cy - by - margin, cy + ty + margin
    # If first vertex is already outside the box, do NOT cut it shorter!
    if pts[0][0] < xmin - 1e-3 or pts[0][0] > xmax + 1e-3 or pts[0][1] < ymin - 1e-3 or pts[0][1] > ymax + 1e-3:
        return pts
    # Find first vertex outside the box
    for idx in range(1, len(pts)):
        x2, y2 = pts[idx]
        if x2 < xmin or x2 > xmax or y2 < ymin or y2 > ymax:
            x1, y1 = pts[idx - 1]
            dx, dy = x2 - x1, y2 - y1
            t_candidates = []
            if abs(dx) > 1e-6:
                for edge_x in (xmin, xmax):
                    t = (edge_x - x1) / dx
                    if 0.0 <= t <= 1.0:
                        yy = y1 + t * dy
                        if ymin - 1e-3 <= yy <= ymax + 1e-3:
                            t_candidates.append(t)
            if abs(dy) > 1e-6:
                for edge_y in (ymin, ymax):
                    t = (edge_y - y1) / dy
                    if 0.0 <= t <= 1.0:
                        xx = x1 + t * dx
                        if xmin - 1e-3 <= xx <= xmax + 1e-3:
                            t_candidates.append(t)
            if t_candidates:
                t_exit = max(t_candidates)
                entry_pt = (x1 + t_exit * dx, y1 + t_exit * dy)
                return simplify_ortho_polyline([entry_pt] + pts[idx:])
            break
    return pts


def trim_polyline_endpoints(
    pts: list[tuple[float, float]],
    start_half: tuple[float, ...] = (0.0, 0.0),
    end_half: tuple[float, ...] = (0.0, 0.0),
    margin: float = 0.0,
    start_center: tuple[float, float] | None = None,
    end_center: tuple[float, float] | None = None,
) -> list[tuple[float, float]]:
    """Trim both endpoints of an orthogonal polyline to stop cleanly FLUSH on exact device symbol outer borders.

    Supports both symmetric (hw, hh) and exact asymmetric (left, bottom, right, top) half-extents.
    Pass explicit `start_center` / `end_center` whenever a staggered lane approaches a symbol
    off-center (e.g. multiple parallel loops entering K1..K4), so the wire ALWAYS terminates
    exactly on the symbol's real border with 0.0mm gap!
    """
    res = simplify_ortho_polyline(pts)
    slx, sby, srx, sty = _unpack_box(start_half)
    if slx > 0 or sby > 0 or srx > 0 or sty > 0:
        res = _trim_first_point_to_box(res, (slx, sby, srx, sty), margin=margin, box_center=start_center)
    elx, eby, erx, ety = _unpack_box(end_half)
    if elx > 0 or eby > 0 or erx > 0 or ety > 0:
        rev = _trim_first_point_to_box(list(reversed(res)), (elx, eby, erx, ety), margin=margin, box_center=end_center)
        res = list(reversed(rev))
    return simplify_ortho_polyline(res)


def route_edge_to_edge(
    p1: tuple[float, float],
    p2: tuple[float, float],
    box1: tuple[float, ...],
    box2: tuple[float, ...],
    horiz_first: bool = True,
    via_x: float | None = None,
    via_y: float | None = None,
    margin: float = 0.0,
) -> list[tuple[float, float]]:
    """Build a crisp hand-in-hand orthogonal path from p1 to p2 stopping cleanly FLUSH on both symbol borders."""
    if via_x is not None:
        raw = [p1, (via_x, p1[1]), (via_x, p2[1]), p2]
    elif via_y is not None:
        raw = [p1, (p1[0], via_y), (p2[0], via_y), p2]
    elif abs(p1[0] - p2[0]) < 1.0 or abs(p1[1] - p2[1]) < 1.0:
        raw = [p1, p2]
    else:
        mid = (p2[0], p1[1]) if horiz_first else (p1[0], p2[1])
        raw = [p1, mid, p2]
    return trim_polyline_endpoints(raw, start_half=box1, end_half=box2, margin=margin, start_center=p1, end_center=p2)


def _seg_intersects_rect(
    x1: float, y1: float, x2: float, y2: float,
    xmin: float, ymin: float, xmax: float, ymax: float,
) -> bool:
    """Exact orthogonal/general segment vs axis-aligned rectangle intersection test (Liang-Barsky)."""
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p, q in ((-dx, x1 - xmin), (dx, xmax - x1), (-dy, y1 - ymin), (dy, ymax - y1)):
        if abs(p) < 1e-9:
            if q < 0.0:
                return False
        else:
            r = q / p
            if p < 0.0:
                if r > t1:
                    return False
                if r > t0:
                    t0 = r
            else:
                if r < t0:
                    return False
                if r < t1:
                    t1 = r
    return t0 <= t1


def _pt_dist_to_rect(px: float, py: float, xmin: float, ymin: float, xmax: float, ymax: float) -> float:
    """Signed-free Euclidean distance from point (px, py) to the PERIMETER of [xmin, xmax] x [ymin, ymax]."""
    if xmin <= px <= xmax and ymin <= py <= ymax:
        return min(px - xmin, xmax - px, py - ymin, ymax - py)
    dx = max(xmin - px, 0.0, px - xmax)
    dy = max(ymin - py, 0.0, py - ymax)
    return math.hypot(dx, dy)


def find_wire_device_overlaps(
    named_paths: list[tuple[str, list[tuple[float, float]]]],
    devices: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    clearance: float = 35.0,
    endpoint_tol: float = 18.0,
    targets: dict[str, tuple[str | None, str | None]] | None = None,
) -> list[tuple[str, str, str, float, float]]:
    """Detect ANY wire segment overlapping, piercing, or grazing any non-target device symbol.

    Returns list of (wire_name, device_name, reason, hit_x, hit_y):
      - 'OVERLAP_NON_TARGET': wire passes within `clearance` mm of a device it does NOT terminate at.
      - 'PIERCE_TARGET': wire pierces deep (>15mm) inside even a target device instead of stopping at its border.
    """
    hits: list[tuple[str, str, str, float, float]] = []
    for wname, pts in named_paths:
        clean = simplify_ortho_polyline(pts)
        if len(clean) < 2:
            continue
        p_start, p_end = clean[0], clean[-1]
        for dname, (cx, cy), dbox in devices:
            lx, by, rx, ty = _unpack_box(dbox)
            xmin, xmax = cx - lx, cx + rx
            ymin, ymax = cy - by, cy + ty
            is_start_target = _pt_dist_to_rect(p_start[0], p_start[1], xmin, ymin, xmax, ymax) <= endpoint_tol
            is_end_target = _pt_dist_to_rect(p_end[0], p_end[1], xmin, ymin, xmax, ymax) <= endpoint_tol
            if targets is not None:
                source, target = targets[wname]
                is_start_target = source == dname and is_start_target
                is_end_target = target == dname and is_end_target
            if is_start_target or is_end_target:
                # Target device: still flag if ANY segment pierces deep (>18mm) inside the box interior!
                in_xmin, in_xmax = xmin + 18.0, xmax - 18.0
                in_ymin, in_ymax = ymin + 18.0, ymax - 18.0
                if in_xmin < in_xmax and in_ymin < in_ymax:
                    for (ax, ay), (bx, by2) in zip(clean, clean[1:]):
                        if _seg_intersects_rect(ax, ay, bx, by2, in_xmin, in_ymin, in_xmax, in_ymax):
                            hits.append((wname, dname, "PIERCE_TARGET", cx, cy))
                            break
                continue
            # Non-target device: MUST stay outside [xmin-clearance, xmax+clearance] x [ymin-clearance, ymax+clearance]!
            c_xmin, c_xmax = xmin - clearance, xmax + clearance
            c_ymin, c_ymax = ymin - clearance, ymax + clearance
            for (ax, ay), (bx, by2) in zip(clean, clean[1:]):
                if _seg_intersects_rect(ax, ay, bx, by2, c_xmin, c_ymin, c_xmax, c_ymax):
                    hits.append((wname, dname, "OVERLAP_NON_TARGET", 0.5 * (ax + bx), 0.5 * (ay + by2)))
                    break
    return hits


def find_endpoint_gaps(
    checks: list[tuple[str, tuple[float, float], str, tuple[float, float], tuple[float, ...]]],
    max_gap: float = 4.0,
) -> list[tuple[str, str, float]]:
    """Verify every wire endpoint touches its target device outer border within <= max_gap mm (0mm flush QA gate)."""
    bad: list[tuple[str, str, float]] = []
    for wname, (px, py), dname, (cx, cy), dbox in checks:
        lx, by, rx, ty = _unpack_box(dbox)
        dist = _pt_dist_to_rect(px, py, cx - lx, cy - by, cx + rx, cy + ty)
        if dist > max_gap:
            bad.append((wname, dname, dist))
    return bad


def find_ortho_crossings(named_paths: list[tuple[str, list[tuple[float, float]]]], tol: float = 5.0) -> list[tuple[str, str, float, float]]:
    """Detect all interior orthogonal crossings AND single-polyline 180-deg collinear self-overlaps."""
    segs: list[tuple[str, float, float, float, float]] = []
    hits: list[tuple[str, str, float, float]] = []

    for name, pts in named_paths:
        # Check raw vertices BEFORE simplify_ortho_polyline collapses a 180-deg backtrack!
        raw_clean: list[tuple[float, float]] = []
        for p in pts:
            if not raw_clean or math.hypot(p[0] - raw_clean[-1][0], p[1] - raw_clean[-1][1]) > 0.5:
                raw_clean.append(p)
        for k in range(len(raw_clean) - 2):
            x0, y0 = raw_clean[k]
            x1, y1 = raw_clean[k + 1]
            x2, y2 = raw_clean[k + 2]
            dx1, dy1 = x1 - x0, y1 - y0
            dx2, dy2 = x2 - x1, y2 - y1
            l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
            if l1 > tol and l2 > tol:
                dot = (dx1 * dx2 + dy1 * dy2) / (l1 * l2)
                if dot < -0.995:  # Exact 180-degree collinear backtrack overlap!
                    hits.append((name, f"{name}[SELF_180]", x1, y1))

        clean = simplify_ortho_polyline(pts)
        for (x1, y1), (x2, y2) in zip(clean, clean[1:]):
            if math.hypot(x2 - x1, y2 - y1) > tol:
                segs.append((name, x1, y1, x2, y2))

    n = len(segs)
    for i in range(n):
        n1, ax1, ay1, ax2, ay2 = segs[i]
        h1 = abs(ay1 - ay2) < 1.0
        v1 = abs(ax1 - ax2) < 1.0
        for j in range(i + 1, n):
            n2, bx1, by1, bx2, by2 = segs[j]
            h2 = abs(by1 - by2) < 1.0
            v2 = abs(bx1 - bx2) < 1.0
            # Perpendicular crossing (H vs V)
            if h1 and v2:
                x_min, x_max = min(ax1, ax2), max(ax1, ax2)
                y_min, y_max = min(by1, by2), max(by1, by2)
                if x_min + tol < bx1 < x_max - tol and y_min + tol < ay1 < y_max - tol:
                    hits.append((n1, n2, bx1, ay1))
            elif v1 and h2:
                x_min, x_max = min(bx1, bx2), max(bx1, bx2)
                y_min, y_max = min(ay1, ay2), max(ay1, ay2)
                if x_min + tol < ax1 < x_max - tol and y_min + tol < by1 < y_max - tol:
                    hits.append((n1, n2, ax1, by1))
            elif h1 and h2 and abs(ay1 - by1) < tol:
                ov = min(max(ax1, ax2), max(bx1, bx2)) - max(min(ax1, ax2), min(bx1, bx2))
                if ov > tol * 2:
                    cx = 0.5 * (max(min(ax1, ax2), min(bx1, bx2)) + min(max(ax1, ax2), max(bx1, bx2)))
                    tag2 = f"{n2}[SELF_OV]" if n1 == n2 else n2
                    hits.append((n1, tag2, cx, ay1))
            elif v1 and v2 and abs(ax1 - bx1) < tol:
                ov = min(max(ay1, ay2), max(by1, by2)) - max(min(ay1, ay2), min(by1, by2))
                if ov > tol * 2:
                    cy = 0.5 * (max(min(ay1, ay2), min(by1, by2)) + min(max(ay1, ay2), max(by1, by2)))
                    tag2 = f"{n2}[SELF_OV]" if n1 == n2 else n2
                    hits.append((n1, tag2, ax1, cy))
    return hits


def find_terminal_doglegs(
    named_paths: list[tuple[str, list[tuple[float, float]]]],
    max_dogleg: float = 85.0,
    min_dogleg: float = 2.0,
) -> list[tuple[str, float, float, float]]:
    """Detect ugly short stair-step S-jogs (3mm..85mm doglegs) along orthogonal routes."""
    doglegs: list[tuple[str, float, float, float]] = []
    for name, pts in named_paths:
        clean = simplify_ortho_polyline(pts)
        if len(clean) < 4:
            continue
        for k in range(len(clean) - 3):
            p0, p1, p2, p3 = clean[k], clean[k + 1], clean[k + 2], clean[k + 3]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = p2[0] - p1[0], p2[1] - p1[1]
            dx3, dy3 = p3[0] - p2[0], p3[1] - p2[1]
            l2 = math.hypot(dx2, dy2)
            if not (min_dogleg <= l2 < max_dogleg):
                continue
            # S-jog: segment 1 and segment 3 move in the SAME axis & direction with a short perpendicular step in between
            h_s = abs(dy1) < 1.0 and abs(dx2) < 1.0 and abs(dy3) < 1.0 and (dx1 * dx3 > 0)
            v_s = abs(dx1) < 1.0 and abs(dy2) < 1.0 and abs(dx3) < 1.0 and (dy1 * dy3 > 0)
            if h_s or v_s:
                doglegs.append((name, l2, p1[0], p1[1]))
    return doglegs


class ScxDrawingBuilder:
    """High-level drawing builder for Rigvon 沈晨笑标准版 on a RigvonCadSession."""

    def __init__(self, session: RigvonCadSession) -> None:
        self.sess = session
        self.meta = load_scx_blocks_meta()

    # ------------------------------------------------------------------
    # Low-level primitives with exact AutoCAD DXF subclass ordering
    # ------------------------------------------------------------------
    def add_line(
        self,
        layer: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        color: int | None = None,
        ltype: str | None = None,
        ltscale: float | None = None,
        truecolor: int | None = None,
        lineweight: int | None = None,
    ) -> None:
        parts = ['\'(0 . "LINE")', '\'(100 . "AcDbEntity")', f'(cons 8 {_lsp_str(layer)})']
        if ltype:
            parts.append(f'(cons 6 {_lsp_str(ltype)})')
        if color is not None:
            parts.append(f'(cons 62 {int(color)})')
        if truecolor is not None and truecolor >= 0:
            parts.append(f'(cons 420 {int(truecolor)})')
        if ltscale is not None:
            parts.append(f'(cons 48 {float(ltscale):.4f})')
        if lineweight is not None:
            parts.append(f'(cons 370 {int(lineweight)})')
        parts.extend([
            '\'(100 . "AcDbLine")',
            f'(list 10 {x1:.3f} {y1:.3f} 0.0)',
            f'(list 11 {x2:.3f} {y2:.3f} 0.0)',
        ])
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def add_lwpoly(
        self,
        layer: str,
        pts: list[tuple[float, float]],
        closed: bool = False,
        color: int | None = None,
        ltype: str | None = None,
        ltscale: float | None = None,
        const_width: float = 0.0,
        truecolor: int | None = None,
        bulges: list[float] | None = None,
    ) -> None:
        if len(pts) < 2:
            return
        parts = ['\'(0 . "LWPOLYLINE")', '\'(100 . "AcDbEntity")', f'(cons 8 {_lsp_str(layer)})']
        if ltype:
            parts.append(f'(cons 6 {_lsp_str(ltype)})')
        if color is not None:
            parts.append(f'(cons 62 {int(color)})')
        if truecolor is not None and truecolor >= 0:
            parts.append(f'(cons 420 {int(truecolor)})')
        if ltscale is not None:
            parts.append(f'(cons 48 {float(ltscale):.4f})')
        # CRITICAL DXF RULE: (cons 43 const_width) MUST follow (100 . "AcDbPolyline") (90 . N) (70 . flag)!
        parts.extend([
            '\'(100 . "AcDbPolyline")',
            f'(cons 90 {len(pts)})',
            f'(cons 70 {1 if closed else 0})',
        ])
        if const_width > 0:
            parts.append(f'(cons 43 {float(const_width):.3f})')
        for idx, (x, y) in enumerate(pts):
            parts.append(f'(list 10 {x:.3f} {y:.3f})')
            if bulges and idx < len(bulges) and abs(bulges[idx]) > 1e-6:
                parts.append(f'(cons 42 {bulges[idx]:.6f})')
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def add_circle(
        self,
        layer: str,
        cx: float,
        cy: float,
        r: float,
        color: int | None = None,
        ltype: str | None = None,
        ltscale: float | None = None,
    ) -> None:
        parts = ['\'(0 . "CIRCLE")', '\'(100 . "AcDbEntity")', f'(cons 8 {_lsp_str(layer)})']
        if ltype:
            parts.append(f'(cons 6 {_lsp_str(ltype)})')
        if color is not None:
            parts.append(f'(cons 62 {int(color)})')
        if ltscale is not None:
            parts.append(f'(cons 48 {float(ltscale):.4f})')
        parts.extend([
            '\'(100 . "AcDbCircle")',
            f'(list 10 {cx:.3f} {cy:.3f} 0.0)',
            f'(cons 40 {r:.3f})',
        ])
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def add_arc(
        self,
        layer: str,
        cx: float,
        cy: float,
        r: float,
        a1: float,
        a2: float,
        color: int | None = None,
    ) -> None:
        parts = ['\'(0 . "ARC")', '\'(100 . "AcDbEntity")', f'(cons 8 {_lsp_str(layer)})']
        if color is not None:
            parts.append(f'(cons 62 {int(color)})')
        parts.extend([
            '\'(100 . "AcDbCircle")',
            f'(list 10 {cx:.3f} {cy:.3f} 0.0)',
            f'(cons 40 {r:.3f})',
            '\'(100 . "AcDbArc")',
            f'(cons 50 {a1:.6f})',
            f'(cons 51 {a2:.6f})',
        ])
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def add_solid_rect(
        self,
        layer: str,
        x1: float,
        y1: float,
        x2: float,
        y2: float,
        color: int = 7,
    ) -> None:
        """Draw a filled rectangle using a crisp AcDbTrace SOLID (never fails on Mac)."""
        parts = [
            '\'(0 . "SOLID")',
            '\'(100 . "AcDbEntity")',
            f'(cons 8 {_lsp_str(layer)})',
            f'(cons 62 {int(color)})',
            '\'(100 . "AcDbTrace")',
            f'(list 10 {x1:.3f} {y1:.3f} 0.0)',
            f'(list 11 {x2:.3f} {y1:.3f} 0.0)',
            f'(list 12 {x1:.3f} {y2:.3f} 0.0)',
            f'(list 13 {x2:.3f} {y2:.3f} 0.0)',
        ]
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def add_mtext(
        self,
        layer: str,
        x: float,
        y: float,
        text: str,
        height: float = 180.0,
        width: float = 0.0,
        attach: int = 1,
        color: int = 7,
        font: str = "Arial Unicode MS",
        bold: bool = False,
        style: str = "Standard",
        rot: float = 0.0,
        raw_mtext: bool = False,
    ) -> None:
        text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", r"\P")
        if raw_mtext:
            body = text
        else:
            b = 1 if bold else 0
            body = f"{{\\f{font}|b{b}|i0|c134|p0;{text}}}"
        # DXF continuation groups must precede one final group 1, even at
        # exact multiples of 240. Split the logical text before Lisp escaping.
        chunks = [body[i:i+240] for i in range(0, len(body), 240)] or [""]
        parts = [
            '\'(0 . "MTEXT")',
            '\'(100 . "AcDbEntity")',
            f'(cons 8 {_lsp_str(layer)})',
            f'(cons 62 {int(color)})',
            '\'(100 . "AcDbMText")',
            f'(list 10 {x:.3f} {y:.3f} 0.0)',
            f'(cons 40 {float(height):.3f})',
            f'(cons 41 {float(width):.3f})',
            f'(cons 71 {int(attach)})',
            '\'(72 . 5)',
            f'(cons 7 {_lsp_str(style)})',
            *(f'(cons 3 {_lsp_str(chunk)})' for chunk in chunks[:-1]),
            f'(cons 1 {_lsp_str(chunks[-1])})',
            f'(cons 50 {float(rot):.6f})',
        ]
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def add_text(
        self,
        layer: str,
        x: float,
        y: float,
        text: str,
        height: float = 140.0,
        color: int = 7,
        style: str = "Standard",
        rot: float = 0.0,
        halign: int = 0,
        valign: int = 0,
        width_factor: float = 0.85,
    ) -> None:
        parts = [
            '\'(0 . "TEXT")',
            '\'(100 . "AcDbEntity")',
            f'(cons 8 {_lsp_str(layer)})',
            f'(cons 62 {int(color)})',
            '\'(100 . "AcDbText")',
            f'(list 10 {x:.3f} {y:.3f} 0.0)',
            f'(cons 40 {float(height):.3f})',
            f'(cons 1 {_lsp_str(text)})',
            f'(cons 50 {float(rot):.6f})',
            f'(cons 41 {float(width_factor):.3f})',
            f'(cons 7 {_lsp_str(style)})',
            f'(cons 72 {int(halign)})',
            f'(list 11 {x:.3f} {y:.3f} 0.0)',
            '\'(100 . "AcDbText")',
            f'(cons 73 {int(valign)})',
        ]
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    def ensure_dimstyle_rigvon(
        self,
        plan_s: float = 1.0,
        style_name: str = "睿光标注",
        layer: str = "SCX-标注-灯具定位",
        color: int = 220,
    ) -> None:
        """Create/update native AutoCAD DIMSTYLE '睿光标注' (human-calibrated ACI 220 magenta,
        fixed short extension lines DIMFXLON=1, 45-deg _ArchTick, bold 165mm print-readable text,
        and exact DIMLFAC = 1.0 / plan_s so native DLI ALWAYS displays true 1:1 real-world mm!)."""
        lfac = dimension_factor(float(plan_s))
        ly_s = _lsp_str(layer)
        st_s = _lsp_str(style_name)
        self.sess._forms.extend([
            f'(if (tblsearch "LAYER" {ly_s}) (command "_.-LAYER" "_C" "{int(color)}" {ly_s} "") (command "_.-LAYER" "_M" {ly_s} "_C" "{int(color)}" {ly_s} ""))',
            '(setvar "DIMSCALE" 30.0)',
            '(setvar "DIMTXT" 5.5)',
            '(setvar "DIMASZ" 1.6)',
            '(setvar "DIMEXO" 2.0)',
            '(setvar "DIMDLI" 3.75)',
            '(setvar "DIMEXE" 1.5)',
            '(setvar "DIMFXLON" 1)',
            '(setvar "DIMFXL" 4.0)',
            '(setvar "DIMGAP" 1.0)',
            '(setvar "DIMTIH" 0)',
            '(setvar "DIMTOH" 0)',
            '(setvar "DIMTAD" 1)',
            '(setvar "DIMZIN" 8)',
            # The master inherits a 5 mm increment. DIMDEC alone still shows
            # 1 mm as 0 and 2033 mm as 2035 in the native dimension block.
            '(setvar "DIMRND" 0.0)',
            '(setvar "DIMDEC" 0)',
            '(setvar "DIMTDEC" 0)',
            '(setvar "DIMTOFL" 1)',
            '(setvar "DIMTMOVE" 2)',
            f'(setvar "DIMLFAC" {lfac:.12f})',
            f'(setvar "DIMCLRD" {int(color)})',
            f'(setvar "DIMCLRE" {int(color)})',
            f'(setvar "DIMCLRT" {int(color)})',
            '(setvar "DIMTXSTY" "Standard")',
            '(setvar "DIMBLK" "_ArchTick")',
            # Under EXPERT=5, _.-DIMSTYLE _S silently creates or overwrites without Y/N prompt!
            f'(command "_.-DIMSTYLE" "_S" {st_s})',
            f'(command "_.-DIMSTYLE" "_R" {st_s})',
        ])

    def add_linear_dim(
        self,
        layer: str,
        p1: tuple[float, float],
        p2: tuple[float, float],
        line_pt: tuple[float, float],
        orient: str = "H",
        text_pt: tuple[float, float] | None = None,
    ) -> None:
        """Emit a native editable AutoCAD linear DIMENSION (_.DIMLINEAR) + optional _.DIMTEDIT stagger."""
        flag = '"_H"' if orient.upper() == "H" else '"_V"'
        self.sess._forms.append(
            f'(command "_.DIMLINEAR" (list {p1[0]:.12f} {p1[1]:.12f}) (list {p2[0]:.12f} {p2[1]:.12f}) '
            f'{flag} (list {line_pt[0]:.12f} {line_pt[1]:.12f}))'
        )
        if text_pt is not None:
            self.sess._forms.append(
                f'(command "_.DIMTEDIT" (entlast) (list {text_pt[0]:.12f} {text_pt[1]:.12f}))'
            )

    def place_block(
        self,
        block_name: str,
        x: float,
        y: float,
        sx: float = 1.0,
        sy: float | None = None,
        rot: float = 0.0,
        layer: str = "SCX-设备-智能点位",
        color: int | None = None,
    ) -> None:
        """Insert a normalized (0,0)-centered SCX_* block with strict DXF subclass order (NEVER appends ltscale!)."""
        if sy is None:
            sy = sx
        sz = abs(sx)
        parts = [
            '\'(0 . "INSERT")',
            '\'(100 . "AcDbEntity")',
            f'(cons 8 {_lsp_str(layer)})',
        ]
        if color is not None:
            parts.append(f'(cons 62 {int(color)})')
        parts.extend([
            '\'(100 . "AcDbBlockReference")',
            f'(cons 2 {_lsp_str(block_name)})',
            f'(list 10 {x:.12f} {y:.12f} 0.0)',
            f'(cons 41 {sx:.12f})',
            f'(cons 42 {sy:.12f})',
            f'(cons 43 {sz:.12f})',
            f'(cons 50 {rot:.6f})',
        ])
        self.sess._forms.append(f'(entmake (list {" ".join(parts)}))')

    # ------------------------------------------------------------------
    # High-level SCX Standard Sheet Builders
    # ------------------------------------------------------------------
    def draw_cover_sheet(
        self,
        ox: float,
        oy: float,
        project_name: str,
        designer: str = "沈晨笑",
        reviewer: str = "徐月华",
        draw_date: str = "2026.10.23",
        phone: str = DEFAULT_CONTACT,
        brand_title: str = "睿光 全宅智能",
    ) -> None:
        """Draw the authentic 沈晨笑版 Cover sheet (P000) in clean local A3 coordinates."""
        w, h = 27131.65, 19185.95
        # Outer thin border (color 250) + inner border (color 8, inset 170)
        self.add_lwpoly("SCX-图框", [(ox, oy), (ox + w, oy), (ox + w, oy + h), (ox, oy + h)], closed=True, color=250)
        m = 170.3
        self.add_lwpoly(
            "SCX-图框",
            [(ox + m, oy + m), (ox + w - m, oy + m), (ox + w - m, oy + h - m), (ox + m, oy + h - m)],
            closed=True,
            color=8,
        )
        # Top-right official KNX Logo
        self.place_block("SCX_KNX_LOGO", ox + 23050.0, oy + 15750.0, sx=0.95, layer="SCX-图框")
        # Center-left RIGVON vector logo + "睿光 全宅智能"
        self.place_block("SCX_RIGVON_LOGO", ox + 9080.0, oy + 14030.0, sx=1.076, layer="SCX-图框", color=7)
        self.add_mtext(
            "SCX-图例与文字",
            ox + 11520.0,
            oy + 14520.0,
            brand_title,
            height=806.85,
            width=12000.0,
            attach=1,
            color=7,
            font="Arial Unicode MS",
            bold=True,
        )
        # Solid thick black horizontal divider bar (exact original bbox: x=6563..21182, y=12862..12955)
        self.add_solid_rect("SCX-图框", ox + 6563.4, oy + 12861.7, ox + 21182.5, oy + 12955.0, color=7)
        # Project name centered under bar
        self.add_mtext(
            "SCX-图例与文字",
            ox + 13870.0,
            oy + 12220.0,
            project_name,
            height=537.9,
            width=14000.0,
            attach=2,
            color=7,
            font="Arial Unicode MS",
        )
        # Designer / Reviewer / Date block
        meta_txt = f"制  图：{designer}\\P审  核：{reviewer}\\P日  期：{draw_date}"
        self.add_mtext(
            "SCX-图例与文字",
            ox + 11925.0,
            oy + 6280.0,
            meta_txt,
            height=268.3,
            width=5500.0,
            attach=1,
            color=7,
            font="Arial Unicode MS",
            bold=True,
        )
        # Bottom-right contact phone
        self.add_mtext(
            "SCX-图例与文字",
            ox + 21292.0,
            oy + 2425.0,
            f"联系电话：{phone}",
            height=268.3,
            width=5500.0,
            attach=1,
            color=7,
            font="Arial Unicode MS",
        )

    def draw_sheet_frame(
        self,
        ox: float,
        oy: float,
        project_name: str,
        sheet_title: str,
        sheet_no: str,
        draw_date: str = "2026-10-23",
        designer: str = "沈晨笑",
        reviewer: str = "徐月华",
    ) -> None:
        """Insert SCX_FRAME_A3 at (ox, oy) and fill dynamic right-titleblock fields cleanly."""
        self.place_block("SCX_FRAME_A3", ox, oy, sx=1.0, layer="SCX-图框")
        # Exact right-titleblock cell coordinates relative to SCX_FRAME_A3 bottom-left (0,0):
        # Right column runs from x ≈ 23740 to x ≈ 26990 (center ≈ 25365).
        # Project Name value (below "项 目 名 称 ：" at y=14122)
        self.add_mtext(
            "SCX-图例与文字",
            ox + 25365.0,
            oy + 13680.0,
            project_name,
            height=179.0,
            width=3000.0,
            attach=5,
            color=7,
            bold=True,
        )
        # Sheet Title value (below "图 纸 名 称 ：" at y=12664)
        self.add_mtext(
            "SCX-图例与文字",
            ox + 25365.0,
            oy + 12210.0,
            sheet_title,
            height=179.0,
            width=3000.0,
            attach=5,
            color=7,
            bold=True,
        )
        # Designer & Reviewer (matching original rows at y ≈ 7427 and y ≈ 6242)
        self.add_mtext(
            "SCX-图例与文字",
            ox + 23900.0,
            oy + 7480.0,
            f"设计师：{designer}",
            height=175.0,
            width=2900.0,
            attach=4,
            color=7,
        )
        self.add_mtext(
            "SCX-图例与文字",
            ox + 23900.0,
            oy + 6300.0,
            f"审  核：{reviewer}",
            height=175.0,
            width=2900.0,
            attach=4,
            color=7,
        )
        # Sheet No (next to "图纸编号：" at y ≈ 3140)
        self.add_mtext(
            "SCX-图例与文字",
            ox + 25220.0,
            oy + 3240.0,
            sheet_no,
            height=150.0,
            width=1400.0,
            attach=4,
            color=7,
        )
        # Draw Date (next to "制图日期：" at y ≈ 2250)
        self.add_mtext(
            "SCX-图例与文字",
            ox + 25180.0,
            oy + 2340.0,
            draw_date,
            height=145.0,
            width=1500.0,
            attach=4,
            color=7,
        )

    def draw_left_legend(
        self,
        ox: float,
        oy: float,
        items: list[dict],
        icon_cx: float = 1710.0,
        text_x: float = 2475.0,
        text_h: float = 255.0,
    ) -> None:
        """Render Shen Chenxiao style clean left-side vertical legend items.

        Each item dict:
          - {"kind": "block", "block": "SCX_...", "scale": 1.866, "rot": 0.0, "y": 13310.0, "label": "空调检修口", "color": None}
          - {"kind": "wire", "layer": "SCX-布线-...", "color": 100, "ltype": "EIB", "ltscale": 0.2, "width": 20.0, "y": 2790.0, "label": "KNX通讯线2*2*0.8"}
        """
        for it in items:
            ly = oy + float(it["y"])
            if it["kind"] == "block":
                self.place_block(
                    it["block"],
                    ox + float(it.get("icon_cx", icon_cx)),
                    ly,
                    sx=float(it.get("scale", 1.0)),
                    sy=float(it.get("scale_y", it.get("scale", 1.0))),
                    rot=float(it.get("rot", 0.0)),
                    layer=it.get("layer", "SCX-图例与文字"),
                    color=it.get("color"),
                )
            elif it["kind"] == "wire":
                x_start = ox + float(it.get("line_x1", 986.0))
                x_end = ox + float(it.get("line_x2", 2320.0))
                self.add_lwpoly(
                    it.get("layer", "SCX-图例与文字"),
                    [(x_start, ly), (x_end, ly)],
                    color=it.get("color"),
                    ltype=it.get("ltype"),
                    ltscale=it.get("ltscale"),
                    const_width=float(it.get("width", 20.0)),
                )
            self.add_mtext(
                "SCX-图例与文字",
                ox + float(it.get("text_x", text_x)),
                ly + text_h * 0.55,
                it["label"],
                height=float(it.get("text_h", text_h)),
                width=4500.0,
                attach=1,
                color=7,
                font="Arial Unicode MS",
            )

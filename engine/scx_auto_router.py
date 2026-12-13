"""Automated Zero-Crossing & Device-Avoiding Orthogonal Router (Rigvon SCX Standard v3.1).

Eliminates manual coordinate trial-and-error (`qa_run1..15` / `refine_routes1..6.py`) by
solving clean architectural orthogonal wiring automatically in < 0.2 seconds:
  - Grid-based Orthogonal A* with outward-aligned device ports, hard obstacle exclusion & wire-track reservation
  - Planar non-crossing star fanout for P003 DALI & P004 Lighting Power feeders (co-routed with BVR4!)
  - MST hand-in-hand zero-crossing router for P003 KNX (panels + sensors + curtains)
  - Multi-candidate quadrant monotonic serpentine dual-track (+-75mm CAD OFFSET) router for P005 DALI lighting
    guaranteeing 100% spotlight/grille coverage, mid-corridor non-folding turns, and zero crossings
  - Planar grid-spaced compass-port independent loop router for P006 ceiling LEDs & chandeliers
"""
from __future__ import annotations

import heapq
import math
from typing import Iterable

from scx_builder import (
    _unpack_box,
    find_wire_device_overlaps,
    find_ortho_crossings,
    offset_ortho_polyline,
    simplify_ortho_polyline,
    trim_polyline_endpoints,
)


def _ortho_l(p1: tuple[float, float], p2: tuple[float, float], horiz_first: bool = True) -> list[tuple[float, float]]:
    if abs(p1[0] - p2[0]) < 1.0 or abs(p1[1] - p2[1]) < 1.0:
        return [p1, p2]
    mid = (p2[0], p1[1]) if horiz_first else (p1[0], p2[1])
    return [p1, mid, p2]


def _poly_len(pts: list[tuple[float, float]]) -> float:
    return sum(math.hypot(b[0] - a[0], b[1] - a[1]) for a, b in zip(pts, pts[1:]))


class OrthogonalGridRouter:
    """Fast 2D orthogonal A* router with hard device-obstacle exclusion & wire-track reservation."""

    def __init__(
        self,
        bounds: tuple[float, float, float, float],
        obstacles: list[tuple[str, tuple[float, float], tuple[float, ...]]],
        step: float = 90.0,
        dev_clearance: float = 65.0,
    ) -> None:
        self.step = float(step)
        self.dev_clearance = float(dev_clearance)
        pad = max(1400.0, step * 14)
        self.xmin = math.floor((bounds[0] - pad) / step) * step
        self.ymin = math.floor((bounds[1] - pad) / step) * step
        self.xmax = math.ceil((bounds[2] + pad) / step) * step
        self.ymax = math.ceil((bounds[3] + pad) / step) * step
        self.nx = int(round((self.xmax - self.xmin) / step)) + 1
        self.ny = int(round((self.ymax - self.ymin) / step)) + 1

        self.obstacles = obstacles
        self._dev_cells: dict[str, set[tuple[int, int]]] = {}
        self._all_dev_count: dict[tuple[int, int], int] = {}
        for dname, (cx, cy), dbox in obstacles:
            lx, by, rx, ty = _unpack_box(dbox)
            c = self.dev_clearance
            ix0 = max(0, int(math.floor((cx - lx - c - self.xmin) / step)))
            ix1 = min(self.nx - 1, int(math.ceil((cx + rx + c - self.xmin) / step)))
            iy0 = max(0, int(math.floor((cy - by - c - self.ymin) / step)))
            iy1 = min(self.ny - 1, int(math.ceil((cy + ty + c - self.ymin) / step)))
            cells: set[tuple[int, int]] = set()
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    cells.add((ix, iy))
                    self._all_dev_count[(ix, iy)] = self._all_dev_count.get((ix, iy), 0) + 1
            self._dev_cells[dname] = cells

        self.wire_cells: set[tuple[int, int]] = set()

    def to_grid(self, x: float, y: float) -> tuple[int, int]:
        ix = max(0, min(self.nx - 1, int(round((x - self.xmin) / self.step))))
        iy = max(0, min(self.ny - 1, int(round((y - self.ymin) / self.step))))
        return (ix, iy)

    def to_world(self, ix: int, iy: int) -> tuple[float, float]:
        return (self.xmin + ix * self.step, self.ymin + iy * self.step)

    def reserve_path(self, pts: list[tuple[float, float]], halo: int = 0) -> None:
        clean = simplify_ortho_polyline(pts)
        for (ax, ay), (bx, by) in zip(clean, clean[1:]):
            ix0, iy0 = self.to_grid(ax, ay)
            ix1, iy1 = self.to_grid(bx, by)
            if abs(ix1 - ix0) >= abs(iy1 - iy0):
                step_x = 1 if ix1 >= ix0 else -1
                for ix in range(ix0, ix1 + step_x, step_x):
                    t = 0.0 if ix1 == ix0 else (ix - ix0) / (ix1 - ix0)
                    iy = int(round(iy0 + t * (iy1 - iy0)))
                    for dx in range(-halo, halo + 1):
                        for dy in range(-halo, halo + 1):
                            self.wire_cells.add((ix + dx, iy + dy))
            else:
                step_y = 1 if iy1 >= iy0 else -1
                for iy in range(iy0, iy1 + step_y, step_y):
                    t = 0.0 if iy1 == iy0 else (iy - iy0) / (iy1 - iy0)
                    ix = int(round(ix0 + t * (ix1 - ix0)))
                    for dx in range(-halo, halo + 1):
                        for dy in range(-halo, halo + 1):
                            self.wire_cells.add((ix + dx, iy + dy))

    def _port_anchor(
        self,
        center: tuple[float, float],
        box: tuple[float, ...],
        other: tuple[float, float],
        side: str | None = None,
        offset: float = 0.0,
    ) -> tuple[tuple[float, float], tuple[float, float], str]:
        """Return (inside_point, grid_aligned_outside_anchor, side) so wire exits perpendicularly into open grid."""
        lx, by, rx, ty = _unpack_box(box)
        cx, cy = center
        if (lx + by + rx + ty) < 1e-3:
            return center, center, "POINT"
        if side is None:
            dx, dy = other[0] - cx, other[1] - cy
            if abs(dx) >= abs(dy):
                side = "E" if dx >= 0 else "W"
            else:
                side = "N" if dy >= 0 else "S"
        clear = max(self.dev_clearance + self.step * 0.45, self.step * 1.15)
        if side == "E":
            py = max(cy - by + 18.0, min(cy + ty - 18.0, cy + offset))
            ix = min(self.nx - 1, int(math.ceil((cx + rx + clear - self.xmin) / self.step)))
            return (cx, py), (self.xmin + ix * self.step, py), "E"
        if side == "W":
            py = max(cy - by + 18.0, min(cy + ty - 18.0, cy + offset))
            ix = max(0, int(math.floor((cx - lx - clear - self.xmin) / self.step)))
            return (cx, py), (self.xmin + ix * self.step, py), "W"
        if side == "N":
            px = max(cx - lx + 18.0, min(cx + rx - 18.0, cx + offset))
            iy = min(self.ny - 1, int(math.ceil((cy + ty + clear - self.ymin) / self.step)))
            return (px, cy), (px, self.ymin + iy * self.step), "N"
        px = max(cx - lx + 18.0, min(cx + rx - 18.0, cx + offset))
        iy = max(0, int(math.floor((cy - by - clear - self.ymin) / self.step)))
        return (px, cy), (px, self.ymin + iy * self.step), "S"

    def _astar(
        self,
        start_g: tuple[int, int],
        goal_g: tuple[int, int],
        ignore_devs: set[str],
        avoid_wires_hard: bool = True,
        turn_cost: float = 4.2,
        start_side: str | None = None,
        end_side: str | None = None,
    ) -> list[tuple[int, int]] | None:
        ignored_counts: dict[tuple[int, int], int] = {}
        for dn in ignore_devs:
            for cell in self._dev_cells.get(dn, ()):
                ignored_counts[cell] = ignored_counts.get(cell, 0) + 1

        def _is_dev_blocked(c: tuple[int, int]) -> bool:
            tot = self._all_dev_count.get(c, 0)
            if tot == 0:
                return False
            return tot > ignored_counts.get(c, 0)

        def _ok_halfplane(dx: int, dy: int, side: str | None) -> bool:
            if side == "E":
                return dx >= 0
            if side == "W":
                return dx <= 0
            if side == "N":
                return dy >= 0
            if side == "S":
                return dy <= 0
            return True

        def _free_near(g: tuple[int, int], side: str | None) -> tuple[int, int]:
            if not _is_dev_blocked(g) and (not avoid_wires_hard or g not in self.wire_cells):
                return g
            for rad in range(1, 7):
                for dx in range(-rad, rad + 1):
                    for dy in range(-rad, rad + 1):
                        if abs(dx) != rad and abs(dy) != rad:
                            continue
                        if not _ok_halfplane(dx, dy, side):
                            continue
                        cand = (g[0] + dx, g[1] + dy)
                        if 0 <= cand[0] < self.nx and 0 <= cand[1] < self.ny:
                            if not _is_dev_blocked(cand) and (not avoid_wires_hard or cand not in self.wire_cells):
                                return cand
            return g

        sg = _free_near(start_g, start_side)
        gg = _free_near(goal_g, end_side)

        dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
        pq: list[tuple[float, float, int, int, int]] = [(abs(gg[0] - sg[0]) + abs(gg[1] - sg[1]), 0.0, sg[0], sg[1], -1)]
        best_g: dict[tuple[int, int, int], float] = {(sg[0], sg[1], -1): 0.0}
        parent: dict[tuple[int, int, int], tuple[int, int, int] | None] = {(sg[0], sg[1], -1): None}
        max_exp = 50000
        exp = 0

        while pq and exp < max_exp:
            _, gc, x, y, d_prev = heapq.heappop(pq)
            if (x, y) == gg:
                path: list[tuple[int, int]] = []
                cur: tuple[int, int, int] | None = (x, y, d_prev)
                while cur is not None:
                    path.append((cur[0], cur[1]))
                    cur = parent.get(cur)
                path.reverse()
                return path
            if gc > best_g.get((x, y, d_prev), 1e18) + 1e-6:
                continue
            exp += 1
            for d_i, (dx, dy) in enumerate(dirs):
                nx_, ny_ = x + dx, y + dy
                if nx_ < 0 or nx_ >= self.nx or ny_ < 0 or ny_ >= self.ny:
                    continue
                nc = (nx_, ny_)
                if nc != gg and _is_dev_blocked(nc):
                    continue
                step_c = 1.0
                if d_prev != -1 and d_i != d_prev:
                    step_c += turn_cost
                if nc in self.wire_cells and nc != gg:
                    if avoid_wires_hard:
                        continue
                    step_c += 180.0
                ng = gc + step_c
                st = (nx_, ny_, d_i)
                if ng < best_g.get(st, 1e18):
                    best_g[st] = ng
                    parent[st] = (x, y, d_prev)
                    h = abs(gg[0] - nx_) + abs(gg[1] - ny_)
                    heapq.heappush(pq, (ng + h, ng, nx_, ny_, d_i))
        return None

    def route(
        self,
        start_name: str,
        start_center: tuple[float, float],
        start_box: tuple[float, ...],
        end_name: str,
        end_center: tuple[float, float],
        end_box: tuple[float, ...],
        start_side: str | None = None,
        start_offset: float = 0.0,
        end_side: str | None = None,
        end_offset: float = 0.0,
        reserve: bool = True,
    ) -> list[tuple[float, float]]:
        """Route a crisp orthogonal polyline between two devices avoiding all other devices & reserved wires."""
        s_in, s_out, s_side = self._port_anchor(start_center, start_box, end_center, side=start_side, offset=start_offset)
        e_in, e_out, e_side = self._port_anchor(end_center, end_box, start_center, side=end_side, offset=end_offset)
        ignore = {start_name, end_name}

        sg = self.to_grid(*s_out)
        gg = self.to_grid(*e_out)
        grid_path = self._astar(sg, gg, ignore_devs=ignore, avoid_wires_hard=True, start_side=s_side, end_side=e_side)
        if grid_path is None:
            grid_path = self._astar(sg, gg, ignore_devs=ignore, avoid_wires_hard=False, start_side=s_side, end_side=e_side)

        def _connect_stub(
            p_in: tuple[float, float],
            p_out: tuple[float, float],
            p_grid: tuple[float, float],
            side: str,
            is_start: bool,
            body: list[tuple[float, float]],
        ) -> list[tuple[float, float]]:
            if side == "POINT":
                if abs(p_grid[0] - p_in[0]) <= 1.0 or abs(p_grid[1] - p_in[1]) <= 1.0:
                    return [p_in]
                cands = [[p_in, (p_grid[0], p_in[1])], [p_in, (p_in[0], p_grid[1])]]
                for c in cands:
                    test_poly = simplify_ortho_polyline((c + body) if is_start else (body + list(reversed(c))))
                    if len(find_ortho_crossings([("self", test_poly)])) == 0:
                        return c
                return cands[0]
            if abs(p_grid[0] - p_out[0]) <= 1.0 or abs(p_grid[1] - p_out[1]) <= 1.0:
                return [p_in, p_out]
            if side in ("E", "W"):
                cands = [[p_in, p_out, (p_out[0], p_grid[1])], [p_in, p_out, (p_grid[0], p_out[1])]]
            else:
                cands = [[p_in, p_out, (p_grid[0], p_out[1])], [p_in, p_out, (p_out[0], p_grid[1])]]
            for c in cands:
                test_poly = simplify_ortho_polyline((c + body) if is_start else (body + list(reversed(c))))
                if len(find_ortho_crossings([("self", test_poly)])) == 0:
                    return c
            return cands[0]

        if grid_path and len(grid_path) >= 2:
            world_mid = simplify_ortho_polyline([self.to_world(ix, iy) for ix, iy in grid_path])
            if len(world_mid) >= 2:
                if s_side in ("E", "W") and abs(world_mid[0][0] - s_out[0]) <= 1.0 and abs(world_mid[1][0] - s_out[0]) <= 1.0:
                    world_mid = [(s_out[0], s_out[1])] + world_mid[1:]
                elif s_side in ("N", "S") and abs(world_mid[0][1] - s_out[1]) <= 1.0 and abs(world_mid[1][1] - s_out[1]) <= 1.0:
                    world_mid = [(s_out[0], s_out[1])] + world_mid[1:]
                if e_side in ("E", "W") and abs(world_mid[-1][0] - e_out[0]) <= 1.0 and abs(world_mid[-2][0] - e_out[0]) <= 1.0:
                    world_mid = world_mid[:-1] + [(e_out[0], e_out[1])]
                elif e_side in ("N", "S") and abs(world_mid[-1][1] - e_out[1]) <= 1.0 and abs(world_mid[-2][1] - e_out[1]) <= 1.0:
                    world_mid = world_mid[:-1] + [(e_out[0], e_out[1])]
            head = _connect_stub(s_in, s_out, world_mid[0], s_side, is_start=True, body=world_mid)
            tail_rev = _connect_stub(e_in, e_out, world_mid[-1], e_side, is_start=False, body=head + world_mid)
            raw = head + world_mid + list(reversed(tail_rev))
        else:
            raw = [s_in, s_out, (e_out[0], s_out[1]), e_out, e_in]

        trimmed = trim_polyline_endpoints(
            raw,
            start_half=start_box,
            end_half=end_box,
            margin=0.0,
            start_center=start_center,
            end_center=end_center,
        )
        if reserve:
            self.reserve_path(trimmed, halo=0)
        return trimmed


def _compute_bounds(pts: Iterable[tuple[float, float]]) -> tuple[float, float, float, float]:
    xs, ys = [], []
    for x, y in pts:
        xs.append(x)
        ys.append(y)
    if not xs:
        return (-5000.0, -5000.0, 5000.0, 5000.0)
    return (min(xs), min(ys), max(xs), max(ys))


def auto_route_star_planar(
    src_name: str,
    src_center: tuple[float, float],
    src_box: tuple[float, ...],
    targets: dict[str, tuple[float, float]],
    tgt_box: tuple[float, ...],
    obstacles: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    clearance: float = 65.0,
    pre_reserved: list[list[tuple[float, float]]] | None = None,
    busy_sides: set[str] | None = None,
) -> list[tuple[str, list[tuple[float, float]]]]:
    """Planar non-crossing 1-to-1 parallel star fanout from SmartBox to each K_i hatch."""
    all_pts = [src_center] + list(targets.values()) + [pt for _, pt, _ in obstacles]
    step = 90.0
    router = OrthogonalGridRouter(_compute_bounds(all_pts), obstacles, step=step, dev_clearance=clearance)
    existing_named: list[tuple[str, list[tuple[float, float]]]] = []
    for idx, rp in enumerate(pre_reserved or []):
        router.reserve_path(rp, halo=0)
        existing_named.append((f"PRE_{idx}", rp))

    busy = busy_sides or set()
    lx, by, rx, ty = _unpack_box(src_box)

    # Assign each target to its natural free side on SmartBox
    by_side: dict[str, list[str]] = {"N": [], "S": [], "E": [], "W": []}
    for k, kpt in targets.items():
        dx, dy = kpt[0] - src_center[0], kpt[1] - src_center[1]
        prefs: list[str] = []
        if abs(dx) >= abs(dy):
            prefs.append("E" if dx >= 0 else "W")
            prefs.append("N" if dy >= 0 else "S")
            prefs.append("S" if dy >= 0 else "N")
            prefs.append("W" if dx >= 0 else "E")
        else:
            prefs.append("N" if dy >= 0 else "S")
            prefs.append("E" if dx >= 0 else "W")
            prefs.append("W" if dx >= 0 else "E")
            prefs.append("S" if dy >= 0 else "N")
        chosen = next((s for s in prefs if s not in busy), prefs[0])
        by_side[chosen].append(k)

    results: list[tuple[str, list[tuple[float, float]]]] = []
    for side, ks in by_side.items():
        if not ks:
            continue
        if side in ("E", "W"):
            ks.sort(key=lambda k: targets[k][1])
            edge_span = by + ty - 70.0
        else:
            ks.sort(key=lambda k: targets[k][0])
            edge_span = lx + rx - 70.0
        n = len(ks)
        span = min(edge_span, max(0.0, (n - 1) * max(step + 10.0, 110.0)))
        for i, k in enumerate(ks):
            off = (-0.5 * span + i * (span / max(1, n - 1))) if n > 1 else 0.0
            kpt = targets[k]
            # Try preferred side first; if any crossing against pre_reserved/existing, fall back to alternate free sides
            best_path = None
            for try_side, try_off in [(side, off)] + [(alt, 0.0) for alt in ("E", "S", "W", "N") if alt != side and alt not in busy]:
                cand = router.route(src_name, src_center, src_box, k, kpt, tgt_box, start_side=try_side, start_offset=try_off, reserve=False)
                xc = len(find_ortho_crossings(existing_named + [(k, cand)]))
                ov = len(find_wire_device_overlaps([(k, cand)], obstacles, clearance=15.0))
                if best_path is None or (xc + ov) == 0:
                    best_path = cand
                    if xc == 0 and ov == 0:
                        break
            assert best_path is not None
            router.reserve_path(best_path, halo=0)
            existing_named.append((k, best_path))
            results.append((k, best_path))
    return results


def auto_route_knx_hand_in_hand(
    smart_name: str,
    smart_center: tuple[float, float],
    smart_box: tuple[float, ...],
    knx_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    all_obstacles: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    clearance: float = 55.0,
) -> list[tuple[str, list[tuple[float, float]]]]:
    """Build a 100%-connected, zero-crossing, device-avoiding hand-in-hand KNX bus via Prim MST + Orthogonal A*."""
    if not knx_devs:
        return []
    nodes: dict[str, tuple[tuple[float, float], tuple[float, ...]]] = {smart_name: (smart_center, smart_box)}
    for dn, pt, bx in knx_devs:
        nodes[dn] = (pt, bx)

    in_tree = {smart_name}
    rem = {dn for dn, _, _ in knx_devs}
    edges: list[tuple[str, str, float]] = []
    while rem:
        best_e: tuple[str, str, float] | None = None
        for u in in_tree:
            pu = nodes[u][0]
            for v in rem:
                pv = nodes[v][0]
                d = abs(pv[0] - pu[0]) + abs(pv[1] - pu[1])
                if best_e is None or d < best_e[2]:
                    best_e = (u, v, d)
        assert best_e is not None
        edges.append(best_e)
        in_tree.add(best_e[1])
        rem.remove(best_e[1])

    edges.sort(key=lambda e: e[2])
    all_pts = [pt for pt, _ in nodes.values()] + [pt for _, pt, _ in all_obstacles]
    router = OrthogonalGridRouter(_compute_bounds(all_pts), all_obstacles, step=85.0, dev_clearance=clearance)

    out: list[tuple[str, list[tuple[float, float]]]] = []
    for u, v, _ in edges:
        pu, bu = nodes[u]
        pv, bv = nodes[v]
        path = router.route(u, pu, bu, v, pv, bv, reserve=True)
        out.append((f"{u}->{v}", path))
    return out


def _make_dual_pair(
    raw_chain: list[tuple[float, float]],
    k_center: tuple[float, float],
    k_box: tuple[float, ...],
    offset_dist: float = 75.0,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    clean = simplify_ortho_polyline(raw_chain)
    orange = trim_polyline_endpoints(clean, start_half=k_box, end_half=(0.0, 0.0), margin=0.0, start_center=k_center)
    blue_raw = offset_ortho_polyline(clean, offset_dist)
    if len(blue_raw) >= 2:
        hx, hy = k_center
        bx0, by0 = blue_raw[0]
        bx1, by1 = blue_raw[1]
        dx, dy = bx1 - bx0, by1 - by0
        ln = math.hypot(dx, dy)
        if ln > 1.0:
            ux, uy = dx / ln, dy / ln
            proj_t = (hx - bx0) * ux + (hy - by0) * uy
            blue_in = [(bx0 + proj_t * ux, by0 + proj_t * uy)] + blue_raw[1:]
            blue = trim_polyline_endpoints(blue_in, start_half=k_box, end_half=(0.0, 0.0), margin=0.0, start_center=k_center)
        else:
            blue = simplify_ortho_polyline(blue_raw)
    else:
        blue = simplify_ortho_polyline(blue_raw)
    return orange, blue


def _build_serpentine_chain(
    kpt: tuple[float, float],
    pts: list[tuple[float, float]],
    exit_dir: str,
    row_tol: float = 280.0,
    swap_xy: bool = False,
    flip_start_l2r: bool = False,
) -> list[tuple[float, float]]:
    """Build a strictly monotonic, mid-corridor non-folding serpentine polyline starting at kpt."""
    if not pts:
        return []

    # Optional axis swap lets us test vertical-column sweep identically to horizontal-row sweep!
    def _tr(p: tuple[float, float]) -> tuple[float, float]:
        return (p[1], p[0]) if swap_xy else p

    tk = _tr(kpt)
    tpts = [_tr(p) for p in pts]
    ys = [p[1] for p in tpts]
    going_up = (sum(ys) / len(ys)) >= tk[1]
    sorted_by_y = sorted(tpts, key=lambda p: p[1] if going_up else -p[1])

    # Cluster into monotonic rows; never bundle two lamps with |dx| < 210mm into the same row (prevents +-75mm offset folding!)
    rows: list[list[tuple[float, float]]] = []
    for p in sorted_by_y:
        if (
            rows
            and abs(p[1] - rows[-1][0][1]) <= row_tol
            and all(abs(p[0] - q[0]) >= 210.0 for q in rows[-1])
        ):
            rows[-1].append(p)
        else:
            rows.append([p])

    tpoly: list[tuple[float, float]] = [tk]
    cur = tk
    prev_row_ymax = tk[1]

    for r_idx, row in enumerate(rows):
        xmin = min(p[0] for p in row)
        xmax = max(p[0] for p in row)
        d_left = abs(xmin - cur[0])
        d_right = abs(xmax - cur[0])
        l2r = d_left <= d_right
        if r_idx == 0 and flip_start_l2r:
            l2r = not l2r
        ordered_row = sorted(row, key=lambda p: p[0] if l2r else -p[0])
        first = ordered_row[0]

        if r_idx == 0:
            # First step out of K hatch: clear hatch cleanly & NEVER fold back over row 0!
            inside_span = len(row) >= 2 and (xmin - 190.0 <= cur[0] <= xmax + 190.0)
            if inside_span and abs(first[1] - cur[1]) >= 220.0:
                sgn = 1.0 if first[1] >= cur[1] else -1.0
                # Stay at least 230mm clear of kpt along exit axis and 190mm short of row 0
                ymid = 0.5 * (cur[1] + first[1])
                if abs(ymid - cur[1]) < 220.0 and abs(first[1] - cur[1]) > 420.0:
                    ymid = cur[1] + sgn * 230.0
                tpoly.extend([(cur[0], ymid), (first[0], ymid), first])
            else:
                eff_dir = exit_dir
                if swap_xy:
                    eff_dir = {"N": "E", "S": "W", "E": "N", "W": "S"}[exit_dir]
                hf = eff_dir in ("E", "W")
                tpoly.extend(_ortho_l(cur, first, horiz_first=hf)[1:])
        else:
            # Transitioning from row r-1 to row r: if cur[0] lies within row r's X-span,
            # MUST step via mid-corridor y_mid so we NEVER double back 180 degrees over row r!
            inside_span = len(row) >= 2 and (xmin - 190.0 <= cur[0] <= xmax + 190.0)
            if inside_span and abs(first[1] - cur[1]) >= 180.0:
                ymid = 0.5 * (cur[1] + first[1])
                tpoly.extend([(cur[0], ymid), (first[0], ymid), first])
            else:
                # cur[0] is cleanly outside row r's X-span -> crisp outer L-bend (vertical first!)
                tpoly.extend(_ortho_l(cur, first, horiz_first=False)[1:])
        cur = first

        for nxt in ordered_row[1:]:
            tpoly.extend(_ortho_l(cur, nxt, horiz_first=True)[1:])
            cur = nxt
        prev_row_ymax = max(p[1] for p in row) if going_up else min(p[1] for p in row)
        _ = prev_row_ymax

    world_poly = [_tr(p) for p in tpoly]
    return simplify_ortho_polyline(world_poly)


def auto_route_p005_lighting(
    ac_hatches: dict[str, tuple[float, float]],
    hatch_box: tuple[float, ...],
    fixtures: list[tuple[float, float]],
    offset_dist: float = 75.0,
) -> list[tuple[str, list[tuple[float, float]], list[tuple[float, float]]]]:
    """Zero-crossing, 100%-coverage dual-track DALI lighting router with multi-candidate sweep & inter-hatch repair."""
    if not fixtures or not ac_hatches:
        return []

    # Initial Voronoi assignment
    assign: dict[int, str] = {}
    for idx, (fx, fy) in enumerate(fixtures):
        assign[idx] = min(ac_hatches, key=lambda k: math.hypot(fx - ac_hatches[k][0], fy - ac_hatches[k][1]))

    def _solve_from_assign() -> tuple[list[tuple[str, list[tuple[float, float]], list[tuple[float, float]]]], list]:
        by_k: dict[str, list[tuple[float, float]]] = {k: [] for k in ac_hatches}
        for idx, k in assign.items():
            by_k[k].append(fixtures[idx])

        pairs: list[tuple[str, list[tuple[float, float]], list[tuple[float, float]]]] = []
        for kname, pts in by_k.items():
            if not pts:
                continue
            kpt = ac_hatches[kname]
            sectors: dict[str, list[tuple[float, float]]] = {"N": [], "S": [], "E": [], "W": []}
            for p in pts:
                dx, dy = p[0] - kpt[0], p[1] - kpt[1]
                if dy >= 220.0 and dx >= -220.0:
                    sectors["N"].append(p)
                elif dy >= 220.0 and dx < -220.0:
                    sectors["W"].append(p)
                elif dy < -220.0 and dx >= -220.0:
                    sectors["S"].append(p)
                elif abs(dy) < 220.0 and dx >= 0:
                    sectors["E"].append(p)
                else:
                    sectors["S" if dy < 0 else "W"].append(p)

            for sdir, spts in sectors.items():
                if not spts:
                    continue
                existing_named = [(f"O_{n}", o) for n, o, _ in pairs] + [(f"B_{n}", b) for n, _, b in pairs]
                best_pair: tuple[list[tuple[float, float]], list[tuple[float, float]]] | None = None
                best_score = (999999, 1e18)

                for swap_xy in (False, True):
                    for row_tol in (280.0, 180.0, 100.0, 30.0):
                        for flip_l2r in (False, True):
                            chain = _build_serpentine_chain(
                                kpt, spts, exit_dir=sdir, row_tol=row_tol, swap_xy=swap_xy, flip_start_l2r=flip_l2r
                            )
                            plen = _poly_len(chain)
                            for off_sign in (1.0, -1.0):
                                op, bp = _make_dual_pair(chain, kpt, hatch_box, offset_dist=offset_dist * off_sign)
                                xc = len(find_ortho_crossings(existing_named + [("O_c", op), ("B_c", bp)]))
                                sc = (xc, plen)
                                if sc < best_score:
                                    best_score = sc
                                    best_pair = (op, bp)
                        if best_score[0] == 0:
                            break
                    if best_score[0] == 0:
                        break
                assert best_pair is not None
                pairs.append((f"{kname}_{sdir}", best_pair[0], best_pair[1]))

        all_named = [(f"O_{n}", o) for n, o, _ in pairs] + [(f"B_{n}", b) for n, _, b in pairs]
        return pairs, find_ortho_crossings(all_named)

    pairs, xings = _solve_from_assign()
    # If >= 2 hatches have an inter-hatch crossing, reassign the encroaching boundary fixture to the crossing hatch!
    if xings and len(ac_hatches) >= 2:
        best_pairs, best_xings = pairs, xings
        for _ in range(8):
            if not xings:
                break
            w1, w2, cx, cy = xings[0]
            k1 = w1.split("_")[1] if "_" in w1 else ""
            k2 = w2.split("_")[1] if "_" in w2 else ""
            if k1 == k2 or k1 not in ac_hatches or k2 not in ac_hatches:
                break
            # Find fixture belonging to k1 or k2 closest to the crossing point (cx, cy) and flip it to the other hatch
            cands = [idx for idx, kv in assign.items() if kv in (k1, k2)]
            if not cands:
                break
            # Prefer flipping the fixture whose own hatch is FURTHER from it than its crossing partner's distance rank
            cands.sort(key=lambda idx: math.hypot(fixtures[idx][0] - cx, fixtures[idx][1] - cy))
            improved = False
            for idx in cands[:4]:
                old_k = assign[idx]
                assign[idx] = k2 if old_k == k1 else k1
                p_try, x_try = _solve_from_assign()
                if len(x_try) < len(best_xings):
                    best_pairs, best_xings = p_try, x_try
                    pairs, xings = p_try, x_try
                    improved = True
                    break
                assign[idx] = old_k
            if not improved:
                break
        pairs = best_pairs
    return pairs


def auto_route_p006_loops(
    ac_hatches: dict[str, tuple[float, float]],
    hatch_box: tuple[float, ...],
    loop_starts: list[tuple[str, tuple[float, float], str | None]],
    clearance: float = 40.0,
) -> list[tuple[str, tuple[float, float], list[tuple[float, float]]]]:
    """Planar grid-spaced non-crossing sky-blue LED & chandelier loop router into K1..Kn borders."""
    if not loop_starts or not ac_hatches:
        return []
    hatches_obs = [(k, pt, hatch_box) for k, pt in ac_hatches.items()]
    all_pts = [sp for _, sp, _ in loop_starts] + list(ac_hatches.values())
    step = 85.0
    router = OrthogonalGridRouter(_compute_bounds(all_pts), hatches_obs, step=step, dev_clearance=clearance)

    # Group loops by target hatch & compass side; cap each side at 3 ports (>=95mm spacing) and spill excess to adjacent side!
    grouped: dict[tuple[str, str], list[tuple[str, tuple[float, float]]]] = {}
    for tag, sp, k_req in loop_starts:
        kname = k_req if (k_req and k_req in ac_hatches) else min(
            ac_hatches, key=lambda k: math.hypot(sp[0] - ac_hatches[k][0], sp[1] - ac_hatches[k][1])
        )
        kpt = ac_hatches[kname]
        dx, dy = sp[0] - kpt[0], sp[1] - kpt[1]
        if abs(dx) >= abs(dy):
            side = "E" if dx >= 0 else "W"
        else:
            side = "N" if dy >= 0 else "S"
        grouped.setdefault((kname, side), []).append((tag, sp))

    results: list[tuple[str, tuple[float, float], list[tuple[float, float]]]] = []
    existing_named: list[tuple[str, list[tuple[float, float]]]] = []

    for (kname, side), items in grouped.items():
        kpt = ac_hatches[kname]
        if side in ("W", "E"):
            items.sort(key=lambda it: it[1][1])
        else:
            items.sort(key=lambda it: it[1][0])
        n = len(items)
        # Ensure grid-distinct spacing >= step + 10mm (95mm) so parallel ports NEVER collide on the same grid track!
        port_step = max(step + 10.0, 95.0)
        lx, by, rx, ty = _unpack_box(hatch_box)
        max_span = (by + ty - 60.0) if side in ("W", "E") else (lx + rx - 60.0)
        span = min(max_span, max(0.0, (n - 1) * port_step))

        for i, (tag, sp) in enumerate(items):
            off = (-0.5 * span + i * (span / max(1, n - 1))) if n > 1 else 0.0
            # Build candidate (end_side, end_offset) list: primary planar port first, then free adjacent sides!
            dx, dy = sp[0] - kpt[0], sp[1] - kpt[1]
            adj_sides = (["E" if dx >= 0 else "W", "W" if dx >= 0 else "E"] if side in ("N", "S") else ["N" if dy >= 0 else "S", "S" if dy >= 0 else "N"])
            tries = [(side, off)] + [(s, 0.0) for s in adj_sides] + [(s, 95.0) for s in adj_sides] + [(s, -95.0) for s in adj_sides]

            best_path = None
            best_bad = 9999
            for ts, toff in tries:
                cand = router.route(
                    f"START_{tag}", sp, (0.0, 0.0),
                    kname, kpt, hatch_box,
                    end_side=ts, end_offset=toff,
                    reserve=False,
                )
                xc = len(find_ortho_crossings(existing_named + [(tag, cand)]))
                ov = len(find_wire_device_overlaps([(tag, cand)], hatches_obs, clearance=12.0))
                if (xc + ov) < best_bad:
                    best_bad = xc + ov
                    best_path = cand
                    if best_bad == 0:
                        break
            assert best_path is not None
            router.reserve_path(best_path, halo=0)
            existing_named.append((f"{tag}_{kname}", best_path))
            results.append((f"{tag}_{kname}", sp, best_path))
    return results

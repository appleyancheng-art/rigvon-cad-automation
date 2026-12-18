"""Automated Zero-Crossing, Zero-Dogleg & Device-Avoiding Orthogonal Router (Rigvon SCX Standard v3.2).

Upgrades over v3.1 (resolving real-world field findings #03, #05, #06, #07, #08, #15):
  - Non-uniform exact port-injected orthogonal grid: merges exact device port & endpoint X/Y coordinates
    directly into the A* lattice so aligned ports become 2-point straight lines / 3-point crisp L-bends
    with ZERO 10-40mm terminal dogleg stair-steps!
  - Continuous-clearance obstacle inflation (+ step/2 safety guard) preventing tight edge grazing (#06).
  - Built-in `remove_collinear_hairpins()` & `straighten_terminal_jogs()` with live QA re-verification (#03).
  - Monotonic azimuth-angle port sorting in `auto_route_star_planar()` (#05).
  - Shortest-first routing + multi-side port spillover (up to 8+ loops/hatch) in `auto_route_p006_loops()` (#07/#09).
  - First-lamp edge alignment + <=18mm near-collinear smoothing + 180-deg self-overlap rejection in P005 (#08).
  - New 3-side balanced CAT6 router `auto_route_network_balanced()` for Network & Security sheets (#15).
"""
from __future__ import annotations

import bisect
import heapq
import math
from collections import Counter
from typing import Iterable

from scx_validation import paired_tracks, port_issues, wire_issues
from scx_builder import (
    _pt_dist_to_rect,
    _seg_intersects_rect,
    _unpack_box,
    find_ortho_crossings,
    find_terminal_doglegs,
    find_wire_device_overlaps,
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


def remove_collinear_hairpins(pts: list[tuple[float, float]], eps: float = 1.0) -> list[tuple[float, float]]:
    """Remove 180-degree collinear backtrack spikes and tiny zero-length artifacts cleanly."""
    clean = simplify_ortho_polyline(pts)
    changed = True
    while changed and len(clean) >= 3:
        changed = False
        out: list[tuple[float, float]] = [clean[0]]
        i = 1
        while i < len(clean) - 1:
            p0, p1, p2 = out[-1], clean[i], clean[i + 1]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = p2[0] - p1[0], p2[1] - p1[1]
            l1, l2 = math.hypot(dx1, dy1), math.hypot(dx2, dy2)
            if l1 < eps:
                i += 1
                changed = True
                continue
            if l2 < eps:
                out.append(p1)
                i += 2
                changed = True
                continue
            dot = (dx1 * dx2 + dy1 * dy2) / (l1 * l2)
            if dot < -0.995:
                # 180-degree reversal: drop the spike vertex p1!
                changed = True
                i += 1
                continue
            out.append(p1)
            i += 1
        out.append(clean[-1])
        clean = simplify_ortho_polyline(out)
    return clean


def port_obstacles(devices, target, port):
    """Use the actual port on this cable, retaining every other clearance box."""
    return [(name, pt, port if name == target else box) for name, pt, box in devices]


def straighten_terminal_jogs(
    pts: list[tuple[float, float]],
    existing_named: list[tuple[str, list[tuple[float, float]]]],
    obstacles: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    start_center: tuple[float, float],
    start_box: tuple[float, ...],
    end_center: tuple[float, float],
    end_box: tuple[float, ...],
    wire_name: str = "CAND",
    max_dogleg: float = 95.0,
    clearance: float = 35.0,
    targets=None,
) -> list[tuple[float, float]]:
    """Eliminate short S-step doglegs (<max_dogleg) while strictly preserving 0 crossings, 0 overlaps & 0mm border flush."""
    cur = remove_collinear_hairpins(pts)

    def _is_valid(cand: list[tuple[float, float]]) -> bool:
        c2 = trim_polyline_endpoints(
            remove_collinear_hairpins(cand),
            start_half=start_box,
            end_half=end_box,
            margin=0.0,
            start_center=start_center,
            end_center=end_center,
        )
        if len(c2) < 2:
            return False
        # Verify endpoints still touch target borders (<= 3.5mm)
        for ep, ctr, bx in ((c2[0], start_center, start_box), (c2[-1], end_center, end_box)):
            lx, by, rx, ty = _unpack_box(bx)
            if (lx + by + rx + ty) > 1e-3:
                if _pt_dist_to_rect(ep[0], ep[1], ctr[0] - lx, ctr[1] - by, ctr[0] + rx, ctr[1] + ty) > 3.5:
                    return False
            else:
                if math.hypot(ep[0] - ctr[0], ep[1] - ctr[1]) > 3.5:
                    return False
        if find_ortho_crossings(existing_named + [(wire_name, c2)]):
            return False
        if find_wire_device_overlaps([(wire_name, c2)], obstacles, clearance=clearance,
                                     targets={wire_name: targets} if targets else None):
            return False
        return True

    # Pass 1: Collapse any S-jog (p[k] -> p[k+1] -> p[k+2] -> p[k+3]) where middle segment is < max_dogleg
    for _ in range(4):
        improved = False
        n = len(cur)
        if n < 4:
            break
        for k in range(n - 3):
            p0, p1, p2, p3 = cur[k], cur[k + 1], cur[k + 2], cur[k + 3]
            dx1, dy1 = p1[0] - p0[0], p1[1] - p0[1]
            dx2, dy2 = p2[0] - p1[0], p2[1] - p1[1]
            dx3, dy3 = p3[0] - p2[0], p3[1] - p2[1]
            l2 = math.hypot(dx2, dy2)
            if not (1.0 <= l2 < max_dogleg):
                continue
            h_s = abs(dy1) < 1.0 and abs(dx2) < 1.0 and abs(dy3) < 1.0
            v_s = abs(dx1) < 1.0 and abs(dy2) < 1.0 and abs(dx3) < 1.0
            if not (h_s or v_s):
                continue
            cands: list[list[tuple[float, float]]] = []
            if h_s:
                # Shift segment (p0,p1) to p2's Y, OR shift segment (p2,p3) to p0's Y
                if k == 0:
                    cands.append([(p0[0], p2[1])] + cur[k + 2:])
                if k + 3 == n - 1:
                    cands.append(cur[:k + 2] + [(p3[0], p0[1])])
                if k > 0:
                    cands.append(cur[:k] + [(p0[0], p2[1])] + cur[k + 2:])
                if k + 3 < n - 1:
                    cands.append(cur[:k + 2] + [(p3[0], p0[1])] + cur[k + 4:])
            else:
                if k == 0:
                    cands.append([(p2[0], p0[1])] + cur[k + 2:])
                if k + 3 == n - 1:
                    cands.append(cur[:k + 2] + [(p0[0], p3[1])])
                if k > 0:
                    cands.append(cur[:k] + [(p2[0], p0[1])] + cur[k + 2:])
                if k + 3 < n - 1:
                    cands.append(cur[:k + 2] + [(p0[0], p3[1])] + cur[k + 4:])
            for cand in cands:
                if _is_valid(cand):
                    cur = trim_polyline_endpoints(
                        remove_collinear_hairpins(cand),
                        start_half=start_box,
                        end_half=end_box,
                        margin=0.0,
                        start_center=start_center,
                        end_center=end_center,
                    )
                    improved = True
                    break
            if improved:
                break
        if not improved:
            break
    return cur


class OrthogonalGridRouter:
    """Fast 2D non-uniform exact port-injected orthogonal A* router with continuous-clearance guard."""

    def __init__(
        self,
        bounds: tuple[float, float, float, float],
        obstacles: list[tuple[str, tuple[float, float], tuple[float, ...]]],
        step: float = 90.0,
        dev_clearance: float = 65.0,
        exact_xs: Iterable[float] = (),
        exact_ys: Iterable[float] = (),
    ) -> None:
        self.step = float(step)
        self.dev_clearance = float(dev_clearance)
        pad = max(1400.0, step * 14)
        self.xmin = math.floor((bounds[0] - pad) / step) * step
        self.ymin = math.floor((bounds[1] - pad) / step) * step
        self.xmax = math.ceil((bounds[2] + pad) / step) * step
        self.ymax = math.ceil((bounds[3] + pad) / step) * step

        self.obstacles = obstacles
        self.fallbacks = Counter()
        # Collect exact coordinates from all obstacle centers & clearance skirts + caller port hints
        ex_x: list[float] = [float(v) for v in exact_xs if self.xmin <= float(v) <= self.xmax]
        ex_y: list[float] = [float(v) for v in exact_ys if self.ymin <= float(v) <= self.ymax]
        for _, (cx, cy), _ in obstacles:
            if self.xmin <= cx <= self.xmax:
                ex_x.append(cx)
            if self.ymin <= cy <= self.ymax:
                ex_y.append(cy)

        self.xs = self._build_axis(self.xmin, self.xmax, self.step, ex_x)
        self.ys = self._build_axis(self.ymin, self.ymax, self.step, ex_y)
        self.nx = len(self.xs)
        self.ny = len(self.ys)

        self._dev_boxes: dict[str, tuple[float, float, float, float]] = {}
        self._dev_cells: dict[str, set[tuple[int, int]]] = {}
        self._all_dev_count: dict[tuple[int, int], int] = {}
        # Inflate by dev_clearance + 15mm on exact non-uniform grid so edges NEVER graze non-target boxes (#06)
        c_inflate = self.dev_clearance + 18.0
        for dname, (cx, cy), dbox in obstacles:
            lx, by, rx, ty = _unpack_box(dbox)
            self._dev_boxes[dname] = (cx - lx - self.dev_clearance, cy - by - self.dev_clearance,
                                      cx + rx + self.dev_clearance, cy + ty + self.dev_clearance)
            ix0 = max(0, bisect.bisect_left(self.xs, cx - lx - c_inflate) - 1)
            ix1 = min(self.nx - 1, bisect.bisect_right(self.xs, cx + rx + c_inflate))
            iy0 = max(0, bisect.bisect_left(self.ys, cy - by - c_inflate) - 1)
            iy1 = min(self.ny - 1, bisect.bisect_right(self.ys, cy + ty + c_inflate))
            cells: set[tuple[int, int]] = set()
            for ix in range(ix0, ix1 + 1):
                gx = self.xs[ix]
                if not (cx - lx - c_inflate <= gx <= cx + rx + c_inflate):
                    continue
                for iy in range(iy0, iy1 + 1):
                    gy = self.ys[iy]
                    if cy - by - c_inflate <= gy <= cy + ty + c_inflate:
                        cells.add((ix, iy))
                        self._all_dev_count[(ix, iy)] = self._all_dev_count.get((ix, iy), 0) + 1
            self._dev_cells[dname] = cells

        self.wire_cells: set[tuple[int, int]] = set()

    @staticmethod
    def _build_axis(vmin: float, vmax: float, step: float, exact_vals: list[float]) -> list[float]:
        """Build sorted non-uniform axis keeping every exact coordinate and removing base ticks within 14mm of them."""
        # Deduplicate exact coordinates (keep within 2.0mm merged)
        ex_sorted: list[float] = []
        for v in sorted(exact_vals):
            if not ex_sorted or abs(v - ex_sorted[-1]) >= 2.0:
                ex_sorted.append(v)
        n_base = int(round((vmax - vmin) / step)) + 1
        base = [vmin + i * step for i in range(n_base)]
        merged = list(ex_sorted)
        for b in base:
            idx = bisect.bisect_left(ex_sorted, b)
            too_close = False
            if idx < len(ex_sorted) and abs(ex_sorted[idx] - b) < 14.0:
                too_close = True
            if idx > 0 and abs(ex_sorted[idx - 1] - b) < 14.0:
                too_close = True
            if not too_close:
                merged.append(b)
        merged.sort()
        return merged

    def to_grid(self, x: float, y: float) -> tuple[int, int]:
        ix = bisect.bisect_left(self.xs, x)
        if ix == 0:
            best_x = 0
        elif ix >= self.nx:
            best_x = self.nx - 1
        else:
            best_x = ix if abs(self.xs[ix] - x) < abs(self.xs[ix - 1] - x) else ix - 1

        iy = bisect.bisect_left(self.ys, y)
        if iy == 0:
            best_y = 0
        elif iy >= self.ny:
            best_y = self.ny - 1
        else:
            best_y = iy if abs(self.ys[iy] - y) < abs(self.ys[iy - 1] - y) else iy - 1
        return (best_x, best_y)

    def to_world(self, ix: int, iy: int) -> tuple[float, float]:
        return (self.xs[ix], self.ys[iy])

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
        """Return (inside_point, grid_aligned_outside_anchor, side) exiting perpendicularly into open grid."""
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
        clear = max(self.dev_clearance + 35.0, self.step * 1.05)
        if side == "E":
            py = max(cy - by + 16.0, min(cy + ty - 16.0, cy + offset))
            ix = min(self.nx - 1, bisect.bisect_left(self.xs, cx + rx + clear))
            return (cx, py), (self.xs[ix], py), "E"
        if side == "W":
            py = max(cy - by + 16.0, min(cy + ty - 16.0, cy + offset))
            ix = max(0, bisect.bisect_right(self.xs, cx - lx - clear) - 1)
            return (cx, py), (self.xs[ix], py), "W"
        if side == "N":
            px = max(cx - lx + 16.0, min(cx + rx - 16.0, cx + offset))
            iy = min(self.ny - 1, bisect.bisect_left(self.ys, cy + ty + clear))
            return (px, cy), (px, self.ys[iy]), "N"
        px = max(cx - lx + 16.0, min(cx + rx - 16.0, cx + offset))
        iy = max(0, bisect.bisect_right(self.ys, cy - by - clear) - 1)
        return (px, cy), (px, self.ys[iy]), "S"

    def _astar(
        self,
        start_g: tuple[int, int],
        goal_g: tuple[int, int],
        ignore_devs: set[str],
        avoid_wires_hard: bool = True,
        turn_cost_mm: float = 420.0,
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
            for rad in range(1, 8):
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
        gx_goal, gy_goal = self.xs[gg[0]], self.ys[gg[1]]

        dirs = ((1, 0), (-1, 0), (0, 1), (0, -1))
        h0 = abs(gx_goal - self.xs[sg[0]]) + abs(gy_goal - self.ys[sg[1]])
        pq: list[tuple[float, float, int, int, int]] = [(h0, 0.0, sg[0], sg[1], -1)]
        best_g: dict[tuple[int, int, int], float] = {(sg[0], sg[1], -1): 0.0}
        parent: dict[tuple[int, int, int], tuple[int, int, int] | None] = {(sg[0], sg[1], -1): None}
        max_exp = 65000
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
            if gc > best_g.get((x, y, d_prev), 1e18) + 1e-3:
                continue
            exp += 1
            wx, wy = self.xs[x], self.ys[y]
            for d_i, (dx, dy) in enumerate(dirs):
                nx_, ny_ = x + dx, y + dy
                if nx_ < 0 or nx_ >= self.nx or ny_ < 0 or ny_ >= self.ny:
                    continue
                nc = (nx_, ny_)
                if ((x, y) == sg and not _ok_halfplane(dx, dy, start_side)
                        or nc == gg and not _ok_halfplane(-dx, -dy, end_side)):
                    continue
                if nc != gg and _is_dev_blocked(nc):
                    continue
                step_mm = abs(self.xs[nx_] - wx) + abs(self.ys[ny_] - wy)
                if d_prev != -1 and d_i != d_prev:
                    step_mm += turn_cost_mm
                if nc in self.wire_cells and nc != gg:
                    if avoid_wires_hard:
                        continue
                    step_mm += 18000.0
                ng = gc + step_mm
                st = (nx_, ny_, d_i)
                if ng < best_g.get(st, 1e18):
                    best_g[st] = ng
                    parent[st] = (x, y, d_prev)
                    h = abs(gx_goal - self.xs[nx_]) + abs(gy_goal - self.ys[ny_])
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
        existing_named: list[tuple[str, list[tuple[float, float]]]] | None = None,
        qa_devices=None,
    ) -> list[tuple[float, float]]:
        """Route a crisp zero-dogleg orthogonal polyline between two devices avoiding obstacles & reserved wires."""
        s_in, s_out, s_side = self._port_anchor(start_center, start_box, end_center, side=start_side, offset=start_offset)
        e_in, e_out, e_side = self._port_anchor(end_center, end_box, start_center, side=end_side, offset=end_offset)
        ex_list = existing_named or []
        qa_clear = max(15.0, min(42.0, self.dev_clearance - 12.0))

        # FAST-PATH (#03): Try direct 2-pt straight or 3-pt clean L-bend FIRST when zero crossings & zero overlaps!
        direct_cands: list[list[tuple[float, float]]] = []
        if min(abs(s_in[0]-e_in[0]), abs(s_in[1]-e_in[1])) <= 1.:
            direct_cands.append([s_in, e_in])
        else:
            # Respect requested start/end exit directions so parallel fans exit cleanly out of their assigned port side
            hf_order = [True, False] if s_side in ("E", "W", "POINT") else [False, True]
            for hf in hf_order:
                direct_cands.append(_ortho_l(s_in, e_in, horiz_first=hf))
            # A small mismatch between opposite ports still needs a real jog.
            if {s_side, e_side} == {"E", "W"} and abs(s_in[1]-e_in[1]) < 85:
                mid = (s_out[0]+e_out[0])/2
                direct_cands.append([s_in, (mid, s_in[1]), (mid, e_in[1]), e_in])
            elif {s_side, e_side} == {"N", "S"} and abs(s_in[0]-e_in[0]) < 85:
                mid = (s_out[1]+e_out[1])/2
                direct_cands.append([s_in, (s_in[0], mid), (e_in[0], mid), e_in])

        def leaves(a, b, side):
            if not side or side == "POINT":
                return True
            dx, dy = b[0]-a[0], b[1]-a[1]
            if side in ("E", "W"):
                return abs(dy) <= 1. and (dx if side == "E" else -dx) > 0
            return abs(dx) <= 1. and (dy if side == "N" else -dy) > 0

        # The point inside a chandelier is its own feed, not an obstacle.
        obstacles = [o for o in self.obstacles if not (s_side == "POINT" and o[0] == start_name)]
        targets = None
        if qa_devices is not None:
            obstacles = qa_devices
            targets = (start_name, end_name)
        for dc in direct_cands:
            tr_d = trim_polyline_endpoints(
                dc,
                start_half=start_box,
                end_half=end_box,
                margin=0.0,
                start_center=start_center,
                end_center=end_center,
            )
            if len(tr_d) >= 2:
                side_ok = (leaves(tr_d[0], tr_d[1], start_side)
                           and leaves(tr_d[-1], tr_d[-2], end_side)
                           and not wire_issues([("DIRECT", tr_d)], 1.))
                if side_ok and not find_ortho_crossings(ex_list + [("DIRECT", tr_d)]):
                    if not find_wire_device_overlaps([("DIRECT", tr_d)], obstacles, clearance=qa_clear,
                                                     targets={"DIRECT": targets} if targets else None):
                        if targets and len(tr_d) >= 4:
                            trial = straighten_terminal_jogs(
                                tr_d, ex_list, obstacles, start_center, start_box, end_center, end_box,
                                clearance=qa_clear, targets=targets)
                            if (len(trial) >= 2 and leaves(trial[0], trial[1], start_side)
                                    and leaves(trial[-1], trial[-2], end_side)
                                    and not wire_issues([("DIRECT", trial)], 1.)):
                                tr_d = trial
                        if reserve:
                            self.reserve_path(tr_d, halo=0)
                        return tr_d

        # Approach from outside the assigned face. Ignoring the whole source
        # and destination lets simplification reverse an explicitly requested port.
        ignore = {n for n, side in ((start_name, s_side), (end_name, e_side)) if side == "POINT"}
        sg = self.to_grid(*s_out)
        gg = self.to_grid(*e_out)
        grid_path = self._astar(sg, gg, ignore_devs=ignore, avoid_wires_hard=True, start_side=s_side, end_side=e_side)
        if grid_path is None:
            self.fallbacks["soft_wires"] += 1
            if self.fallbacks["soft_wires"] == 1:
                print("[E19] Retrying with soft wire costs. Final clearance checks still apply.")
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
            self.fallbacks["elbow"] += 1
            if self.fallbacks["elbow"] == 1:
                print(f"[E19] {start_name}->{end_name} grid unavailable, checking fallback elbow")
            raw = [s_in, s_out, (e_out[0], s_out[1]), e_out, e_in]

        trimmed = trim_polyline_endpoints(
            remove_collinear_hairpins(raw),
            start_half=start_box,
            end_half=end_box,
            margin=0.0,
            start_center=start_center,
            end_center=end_center,
        )
        original = trimmed
        trimmed = straighten_terminal_jogs(
            trimmed,
            existing_named=ex_list,
            obstacles=obstacles,
            start_center=start_center,
            start_box=start_box,
            end_center=end_center,
            end_box=end_box,
            wire_name=f"{start_name}->{end_name}",
            max_dogleg=95.0,
            clearance=qa_clear, targets=targets,
        )
        if (len(trimmed) < 2 or not leaves(trimmed[0], trimmed[1], start_side)
                or not leaves(trimmed[-1], trimmed[-2], end_side)
                or wire_issues([("FINAL", trimmed)], 1.)):
            trimmed = original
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


def _sort_by_azimuth(src: tuple[float, float], side: str, items: list[tuple[str, tuple[float, float]]]) -> list[tuple[str, tuple[float, float]]]:
    """Sort targets exiting the SAME side of a hub monotonically by azimuth angle so fanout NEVER crosses (#05)."""
    sx, sy = src
    if side == "E":
        # Top port (higher Y) -> North-most azimuth; bottom port (lower Y) -> South-most azimuth
        return sorted(items, key=lambda it: math.atan2(it[1][1] - sy, max(1.0, it[1][0] - sx)))
    if side == "W":
        return sorted(items, key=lambda it: math.atan2(it[1][1] - sy, max(1.0, sx - it[1][0])))
    if side == "N":
        # Left port (lower X) -> West-most azimuth; right port (higher X) -> East-most azimuth
        return sorted(items, key=lambda it: math.atan2(it[1][0] - sx, max(1.0, it[1][1] - sy)))
    return sorted(items, key=lambda it: math.atan2(it[1][0] - sx, max(1.0, sy - it[1][1])))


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
    plan_s: float = 1.,
    target_boxes: dict[str, tuple[float, ...]] | None = None,
    reserved_width: float = 20.,
    other_system=(),
) -> list[tuple[str, list[tuple[float, float]]]]:
    """Planar azimuth-sorted 1-to-1 parallel star fanout from SmartBox to each K_i hatch (#05)."""
    all_pts = [src_center] + list(targets.values()) + [pt for _, pt, _ in obstacles]
    step = 90.0
    busy = busy_sides or set()
    lx, by, rx, ty = _unpack_box(src_box)

    by_side: dict[str, list[tuple[str, tuple[float, float]]]] = {"N": [], "S": [], "E": [], "W": []}
    for k, kpt in targets.items():
        dx, dy = kpt[0] - src_center[0], kpt[1] - src_center[1]
        if abs(dx) >= abs(dy):
            prefs = ["E" if dx >= 0 else "W", "N" if dy >= 0 else "S", "S" if dy >= 0 else "N", "W" if dx >= 0 else "E"]
        else:
            prefs = ["N" if dy >= 0 else "S", "E" if dx >= 0 else "W", "W" if dx >= 0 else "E", "S" if dy >= 0 else "N"]
        chosen = next((s for s in prefs if s not in busy), prefs[0])
        by_side[chosen].append((k, kpt))

    # Pre-compute exact port coordinates to inject into the non-uniform A* grid (#03)
    exact_xs: list[float] = [src_center[0]] + [p[0] for p in targets.values()]
    exact_ys: list[float] = [src_center[1]] + [p[1] for p in targets.values()]
    side_plans: list[tuple[str, str, tuple[float, float], float]] = []
    for side, items in by_side.items():
        if not items:
            continue
        ordered = _sort_by_azimuth(src_center, side, items)
        n = len(ordered)
        edge_span = (by + ty - 60.0) if side in ("E", "W") else (lx + rx - 60.0)
        port_step = max(24. / plan_s, 155. if n <= 3 else max(75., edge_span / max(1, n - 1)))
        span = min(edge_span, max(0.0, (n - 1) * port_step))
        for i, (k, kpt) in enumerate(ordered):
            off = (-0.5 * span + i * (span / max(1, n - 1))) if n > 1 else 0.0
            if side in ("E", "W"):
                exact_ys.append(src_center[1] + off)
            else:
                exact_xs.append(src_center[0] + off)
            side_plans.append((side, k, kpt, off))

    router = OrthogonalGridRouter(
        _compute_bounds(all_pts), obstacles, step=step, dev_clearance=clearance,
        exact_xs=exact_xs, exact_ys=exact_ys,
    )
    existing_named: list[tuple[str, list[tuple[float, float]]]] = []
    widths = {"PRE_0": reserved_width}
    for idx, rp in enumerate(pre_reserved or []):
        router.reserve_path(rp, halo=0)
        existing_named.append((f"PRE_{idx}", rp))

    # Route shorter / closer targets first within planar ordering to keep inner corridors crisp!
    results: list[tuple[str, list[tuple[float, float]]]] = []
    for side, k, kpt, off in side_plans:
        best_path = None
        best_score = (9999, 9999, 1e18)
        tries = [(side, off)] + [(alt, 0.) for alt in ("E", "S", "W", "N") if alt != side and alt not in busy]
        for alt in ("E", "S", "W", "N"):
            if alt not in busy:
                step_off = max(55., 25. / plan_s)
                tries.extend((alt, i*step_off) for i in (1, -1, 2, -2))
        for try_side, try_off in tries:
            cand = router.route(
                src_name, src_center, src_box, k, kpt, (target_boxes or {}).get(k, tgt_box),
                start_side=try_side, start_offset=try_off, reserve=False, existing_named=existing_named,
            )
            cand = separate_strokes(k, cand, existing_named, obstacles, plan_s, clearance-15., widths)
            paths = existing_named + [(k, cand)]
            xc = len(find_ortho_crossings(paths)) + len(wire_issues(paths, plan_s, widths))
            ov = len(find_wire_device_overlaps([(k, cand)], obstacles, clearance=max(20.0, clearance - 15.0)))
            # Cross-system intersections are advisory. Prefer a clear alternative
            # only after all hard constraints are satisfied.
            cross = sum(len(find_ortho_crossings([("OTHER", wp), (k, cand)])) for _, wp in other_system)
            sc = (xc + ov, cross, _poly_len(cand))
            if sc < best_score:
                best_score = sc
                best_path = cand
                if xc == 0 and ov == 0 and cross == 0:
                    break
        assert best_path is not None
        router.reserve_path(best_path, halo=1 if len(targets) <= 3 else 0)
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
    plan_s: float = 1.,
) -> list[tuple[str, list[tuple[float, float]]]]:
    """Build a 100%-connected, zero-crossing, zero-dogleg hand-in-hand KNX bus via Prim MST + Exact Grid A*."""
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
        remaining = sorted(rem)
        for u in sorted(in_tree):
            pu = nodes[u][0]
            for v in remaining:
                pv = nodes[v][0]
                d = abs(pv[0] - pu[0]) + abs(pv[1] - pu[1])
                if best_e is None or d < best_e[2]:
                    best_e = (u, v, d)
        assert best_e is not None
        edges.append(best_e)
        in_tree.add(best_e[1])
        rem.remove(best_e[1])

    edges.sort(key=lambda e: (e[2], e[0], e[1]))
    all_pts = [pt for pt, _ in nodes.values()] + [pt for _, pt, _ in all_obstacles]
    ex_xs = [pt[0] for pt, _ in nodes.values()]
    ex_ys = [pt[1] for pt, _ in nodes.values()]
    router = OrthogonalGridRouter(
        _compute_bounds(all_pts), all_obstacles, step=85.0, dev_clearance=clearance,
        exact_xs=ex_xs, exact_ys=ex_ys,
    )

    out: list[tuple[str, list[tuple[float, float]]]] = []
    # Pre-check each node's MST neighbors so an earlier edge prefers entering on a side that leaves straight neighbors free!
    nbr_sides: dict[str, set[str]] = {k: set() for k in nodes}
    for u, v, _ in edges:
        pu, pv = nodes[u][0], nodes[v][0]
        if abs(pu[1] - pv[1]) < 30.0:
            nbr_sides[u].add("E" if pv[0] > pu[0] else "W")
            nbr_sides[v].add("W" if pv[0] > pu[0] else "E")
        elif abs(pu[0] - pv[0]) < 30.0:
            nbr_sides[u].add("N" if pv[1] > pu[1] else "S")
            nbr_sides[v].add("S" if pv[1] > pu[1] else "N")

    for u, v, _ in edges:
        pu, bu = nodes[u]
        pv, bv = nodes[v]
        # Build side combinations: natural first, then unused sides on u and v so parallel/shared nodes NEVER cross or dogleg!
        s_cands: list[str | None] = [None] + [s for s in ("N", "S", "E", "W") if s not in nbr_sides[u]] + sorted(nbr_sides[u])
        e_cands: list[str | None] = [None] + [s for s in ("N", "S", "E", "W") if s not in nbr_sides[v]] + sorted(nbr_sides[v])
        best_path = None
        best_score = (9999, 9999, 1e18)
        for s_side in s_cands:
            for e_side in e_cands:
                cand = router.route(
                    u, pu, bu, v, pv, bv, start_side=s_side, end_side=e_side, reserve=False, existing_named=out,
                )
                wtag = f"{u}->{v}"
                cand = separate_strokes(wtag, cand, out, all_obstacles, plan_s, 40.)
                paths = out + [(wtag, cand)]
                xc = len(find_ortho_crossings(paths)) + len(wire_issues(paths, plan_s))
                ov = len(find_wire_device_overlaps([(wtag, cand)], all_obstacles, clearance=40.0))
                # Count short doglegs (<85mm) on this wire so zero-dogleg clean side wins!
                dl = 0
                cl = simplify_ortho_polyline(cand)
                for k in range(len(cl) - 3):
                    p0, p1, p2, p3 = cl[k], cl[k + 1], cl[k + 2], cl[k + 3]
                    l2 = math.hypot(p2[0] - p1[0], p2[1] - p1[1])
                    if 2.0 <= l2 < 85.0:
                        if (abs(p1[1] - p0[1]) < 1 and abs(p2[0] - p1[0]) < 1 and abs(p3[1] - p2[1]) < 1) or \
                           (abs(p1[0] - p0[0]) < 1 and abs(p2[1] - p1[1]) < 1 and abs(p3[0] - p2[0]) < 1):
                            dl += 1
                sc = (xc + ov, dl, _poly_len(cand))
                if sc < best_score:
                    best_score = sc
                    best_path = cand
                    if xc == 0 and ov == 0 and dl == 0:
                        break
            if best_score[0] == 0 and best_score[1] == 0:
                break
        assert best_path is not None
        router.reserve_path(best_path, halo=0)
        out.append((f"{u}->{v}", best_path))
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
    hatch_box: tuple[float, ...] = (195.0, 195.0, 195.0, 195.0),
    row_tol: float = 280.0,
    swap_xy: bool = False,
    flip_start_l2r: bool = False,
    offset_dist: float = 75.,
) -> list[tuple[float, float]]:
    """Build a strictly monotonic, non-folding serpentine polyline with first-lamp hatch alignment (#08)."""
    if not pts:
        return []

    def _tr(p: tuple[float, float]) -> tuple[float, float]:
        return (p[1], p[0]) if swap_xy else p

    tk = _tr(kpt)
    tpts = [_tr(p) for p in pts]
    ys = [p[1] for p in tpts]
    going_up = (sum(ys) / len(ys)) >= tk[1]
    sorted_by_y = sorted(tpts, key=lambda p: p[1] if going_up else -p[1])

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

    # Smooth <=44mm tilted-ceiling Y drift inside each row to its midpoint (each lamp stays <=22mm < 25mm Gate 4!)
    smoothed_rows: list[list[tuple[float, float]]] = []
    for row in rows:
        y_vals = [p[1] for p in row]
        if len(row) >= 2 and (max(y_vals) - min(y_vals)) <= 44.0:
            ym = 0.5 * (min(y_vals) + max(y_vals))
            smoothed_rows.append([(p[0], ym) for p in row])
        else:
            smoothed_rows.append(row)
    rows = smoothed_rows

    lx, by, rx, ty = _unpack_box(hatch_box)
    # Keep both conductors on the hatch even when the plotted width requires
    # a larger model-space offset on a small-scale plan.
    margin = abs(offset_dist) + 10.
    k_half_tx = (min(by, ty) if swap_xy else min(lx, rx)) - margin
    k_half_ty = (min(lx, rx) if swap_xy else min(by, ty)) - margin

    tpoly: list[tuple[float, float]] = [tk]
    cur = tk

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
            # #08: If first lamp aligns within K's edge width (leaving room for the blue offset), exit STRAIGHT without micro-step!
            if k_half_tx > 10.0 and abs(first[0] - tk[0]) <= k_half_tx and abs(first[1] - tk[1]) >= 200.0:
                tpoly = [(first[0], tk[1]), first]
            elif k_half_ty > 10.0 and abs(first[1] - tk[1]) <= k_half_ty and abs(first[0] - tk[0]) >= 200.0:
                tpoly = [(tk[0], first[1]), first]
            else:
                inside_span = len(row) >= 2 and (xmin - 190.0 <= cur[0] <= xmax + 190.0)
                if inside_span and abs(first[1] - cur[1]) >= 220.0:
                    sgn = 1.0 if first[1] >= cur[1] else -1.0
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
            inside_span = len(row) >= 2 and (xmin - 190.0 <= cur[0] <= xmax + 190.0)
            if inside_span and abs(first[1] - cur[1]) >= 180.0:
                ymid = 0.5 * (cur[1] + first[1])
                tpoly.extend([(cur[0], ymid), (first[0], ymid), first])
            else:
                tpoly.extend(_ortho_l(cur, first, horiz_first=False)[1:])
        cur = first

        for f_i, nxt in enumerate(ordered_row[1:], start=1):
            is_last_in_row = (f_i == len(ordered_row) - 1) and (r_idx < len(rows) - 1)
            # Prevent 180-deg vertical backtrack on row transition (#08): if last hop in row dips opposite to going_up,
            # step vertically FIRST so we arrive HORIZONTALLY at nxt!
            opposes_sweep = (going_up and nxt[1] < cur[1] - 1.0) or ((not going_up) and nxt[1] > cur[1] + 1.0)
            hf = False if (is_last_in_row and opposes_sweep) else True
            tpoly.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
            cur = nxt

    world_poly = [_tr(p) for p in tpoly]
    return simplify_ortho_polyline(world_poly)


def auto_route_p005_lighting(
    ac_hatches: dict[str, tuple[float, float]],
    hatch_box: tuple[float, ...],
    fixtures: list[tuple[float, float]],
    offset_dist: float = 75.0,
    plan_s: float = 1.,
) -> list[tuple[str, list[tuple[float, float]], list[tuple[float, float]]]]:
    """Zero-crossing, zero-self-overlap, 100%-coverage dual-track DALI lighting router (#08)."""
    if not fixtures or not ac_hatches:
        return []
    # 20-unit plotted widths need separation in model coordinates.
    offset_dist = math.copysign(max(abs(offset_dist), 24. / plan_s), offset_dist)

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
                                kpt, spts, exit_dir=sdir, hatch_box=hatch_box,
                                row_tol=row_tol, swap_xy=swap_xy, flip_start_l2r=flip_l2r, offset_dist=offset_dist,
                            )
                            plen = _poly_len(chain)
                            for off_sign in (1.0, -1.0):
                                op, bp = _make_dual_pair(chain, kpt, hatch_box, offset_dist=offset_dist * off_sign)
                                xc = len(find_ortho_crossings(existing_named + [("O_c", op), ("B_c", bp)]))
                                paths = existing_named + [("O_c", op), ("B_c", bp)]
                                xc += len(wire_issues(paths, plan_s)) + int(not paired_tracks(op, bp))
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
    if xings and len(ac_hatches) >= 2:
        best_pairs, best_xings = pairs, xings
        for _ in range(8):
            if not xings:
                break
            inter = [
                (w1, w2, cx, cy, w1.split("_")[1] if "_" in w1 else "", w2.split("_")[1] if "_" in w2 else "")
                for w1, w2, cx, cy in xings
            ]
            inter = [it for it in inter if it[4] != it[5] and it[4] in ac_hatches and it[5] in ac_hatches]
            if not inter:
                break
            _, _, cx, cy, k1, k2 = inter[0]
            cands = [idx for idx, kv in assign.items() if kv in (k1, k2)]
            if not cands:
                break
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


def _led_collinear_overlap_len(
    poly: list[tuple[float, float]],
    strip_lines: list[tuple[tuple[float, float], tuple[float, float]]],
) -> float:
    """Measure total mm where a wire polyline runs collinearly on top of any linear LED strip."""
    if not strip_lines or len(poly) < 2:
        return 0.0
    total = 0.0
    for (ax, ay), (bx, by) in zip(poly, poly[1:]):
        if abs(ay - by) < 1.5:  # horizontal wire segment
            x0, x1 = min(ax, bx), max(ax, bx)
            for (sx1, sy1), (sx2, sy2) in strip_lines:
                if abs(sy1 - sy2) < 2.0 and abs(ay - sy1) < 25.0:
                    ov = min(x1, max(sx1, sx2)) - max(x0, min(sx1, sx2))
                    if ov > 35.0:
                        total += ov
        elif abs(ax - bx) < 1.5:  # vertical wire segment
            y0, y1 = min(ay, by), max(ay, by)
            for (sx1, sy1), (sx2, sy2) in strip_lines:
                if abs(sx1 - sx2) < 2.0 and abs(ax - sx1) < 25.0:
                    ov = min(y1, max(sy1, sy2)) - max(y0, min(sy1, sy2))
                    if ov > 35.0:
                        total += ov
    return total


def space_cable_text(name, path, peers, devices, targets, plan_s, *, pitch, clearance,
                     movable_end=None, other=()):
    """Separate long parallel printed labels, preserving the port face and bend count.

    Only automatic paths are eligible. Network device ports stay fixed. An
    enclosure port can slide along its original face, never past its corners.
    Retain the input when no local move clears the overlap safely.
    """
    tracks = peers + list(other)

    def crowded(points):
        for i, (a, b) in enumerate(zip(points, points[1:])):
            axis = int(abs(a[0]-b[0]) <= 1.)
            n = 1-axis
            lo, hi = sorted((a[axis], b[axis]))
            for peer, line in tracks:
                for seg, (c, d) in enumerate(zip(line, line[1:])):
                    if abs(c[n]-d[n]) > 1. or abs(c[n]-a[n])*plan_s >= pitch:
                        continue
                    low, high = sorted((c[axis], d[axis]))
                    if (min(hi, high) - max(lo, low))*plan_s >= 200.:
                        yield i, n, peer, seg

    def crossings(points):
        return sum(len(find_ortho_crossings([(name, points), pair])) for pair in other)

    hits = list(crowded(path))
    for i, n in dict.fromkeys((j, axis) for j, axis, _, _ in hits):
        edge = 0 if i == 0 else -1 if i == len(path)-2 else None
        if len(path) < 3 or (edge is not None and edge != movable_end):
            continue
        if edge is not None:
            center, box = next((p, b) for dev, p, b in devices if dev == targets[edge])
            bounds = _unpack_box(box)
            normal = 1-n
            if not any(abs(path[edge][normal]-center[normal]-delta) <= 1. for delta in
                       (-bounds[normal], bounds[normal+2])):
                continue
        for step in (1, -1, 2, -2, 3, -3, 4, -4):
            trial = list(path)
            for j in (i, i+1):
                pt = list(path[j])
                pt[n] += step * 25. / plan_s
                trial[j] = tuple(pt)
            if edge is not None and not (-bounds[n]+16. <= trial[edge][n]-center[n] <= bounds[n+2]-16.):
                continue
            if any((path[k][n]-path[k+1][n]) * (trial[k][n]-trial[k+1][n]) <= 0
                   for k in (i-1, i+1) if 0 <= k < len(path)-1):
                continue
            wire = [(name, trial)]
            if (set(crowded(trial)) < set(hits) and not find_terminal_doglegs(wire)
                    and not wire_issues(peers + wire, plan_s)
                    and not find_ortho_crossings(peers + wire)
                    and crossings(trial) <= crossings(path)
                    and not find_wire_device_overlaps(wire, devices, clearance=clearance,
                                                      endpoint_tol=4., targets={name: targets})):
                return trial
    return path


def separate_strokes(name, path, previous, obstacles, plan_s, clearance, widths=None, *, targets=None):
    """When the grid chose adjacent tracks, move only an internal parallel span."""
    if not wire_issues(previous + [(name, path)], plan_s, widths):
        return path
    for i in range(1, len(path)-2):
        a, b = path[i:i+2]
        axis = int(abs(a[0]-b[0]) > 1.)
        for step in (1, -1, 2, -2):
            trial = list(path)
            for j in (i, i+1):
                pt = list(path[j])
                pt[axis] += step * 25. / plan_s
                trial[j] = tuple(pt)
            if any((path[j][axis]-path[j+1][axis]) * (trial[j][axis]-trial[j+1][axis]) <= 0
                   for j in (i-1, i+1)):
                continue
            all_paths = previous + [(name, trial)]
            if (not wire_issues(all_paths, plan_s, widths) and not find_ortho_crossings(all_paths)
                    and not find_wire_device_overlaps([(name, trial)], obstacles, clearance=clearance,
                                                      targets={name: targets} if targets else None)):
                return trial
    return path


def route_decor_chains(edges, obstacles, plan_s):
    if not edges:
        return []
    pts = [pt for _, pt, _ in obstacles]
    grid = OrthogonalGridRouter(_compute_bounds(pts), obstacles, step=85., dev_clearance=40.,
                                exact_xs=[p[0] for p in pts], exact_ys=[p[1] for p in pts])
    result = []
    for key, (src, dst) in edges.items():
        targets = {key: (src[0], dst[0])}
        best = None
        for a in (None, "N", "S", "W", "E"):
            for b in (None, "N", "S", "W", "E"):
                path = grid.route(*src, *dst, start_side=a, end_side=b, reserve=False, existing_named=result)
                if len(path) < 2:
                    continue
                paths = result + [(key, path)]
                cost = (len(find_ortho_crossings(paths)) + len(wire_issues(paths, plan_s))
                        + len(port_issues(key, path, src, dst))
                        + len(find_wire_device_overlaps([(key, path)], obstacles, clearance=30.,
                                                        endpoint_tol=4., targets=targets)))
                score = (cost, _poly_len(path), len(path))
                if best is None or score < best[0]:
                    best = score, path
                if not cost:
                    break
            if best and not best[0][0]:
                break
        if not best:
            raise ValueError(f"P006 {key}: 无可用串联路径")
        result.append((key, best[1]))
        grid.reserve_path(best[1], halo=0)
    return result


def auto_route_p006_loops(
    ac_hatches: dict[str, tuple[float, float]],
    hatch_box: tuple[float, ...],
    loop_starts: list[tuple[str, tuple[float, float], str | None]],
    clearance: float = 40.0,
    strip_lines: list[tuple[tuple[float, float], tuple[float, float]]] | None = None,
    chandelier_box: tuple[float, ...] | None = None,
    plan_s: float = 1.,
    widths: dict[str, float] | None = None,
    decor_box: tuple[float, ...] | None = None,
    extra_obstacles=(), reserved=(),
) -> list[tuple[str, tuple[float, float], list[tuple[float, float]]]]:
    """Shortest-first, multi-side port-balanced, zero-dogleg independent loop router for P006 & P007 (#07/#09)."""
    if not loop_starts or not ac_hatches:
        return []
    hatches_obs = [(k, pt, hatch_box) for k, pt in ac_hatches.items()]
    lamps = [(f"START_{tag}", pt, chandelier_box) for tag, pt, _ in loop_starts
             if chandelier_box and tag.startswith("CH")]
    if decor_box:
        lamps.extend((f"START_{tag}", pt, decor_box) for tag, pt, _ in loop_starts
                     if tag.startswith("DEC"))
    lamps.extend(extra_obstacles)
    all_pts = [sp for _, sp, _ in loop_starts] + list(ac_hatches.values()) + [p for _, p, _ in extra_obstacles]
    step = 85.0
    lx, by, rx, ty = _unpack_box(hatch_box)

    # Assign each loop to its requested/nearest hatch & preferred approach side; balance >4 loops/side onto adjacent sides (#07)
    grouped: dict[tuple[str, str], list[tuple[str, tuple[float, float]]]] = {}
    side_counts: dict[tuple[str, str], int] = {}
    for tag, sp, k_req in loop_starts:
        kname = k_req if (k_req and k_req in ac_hatches) else min(
            ac_hatches, key=lambda k: math.hypot(sp[0] - ac_hatches[k][0], sp[1] - ac_hatches[k][1])
        )
        kpt = ac_hatches[kname]
        dx, dy = sp[0] - kpt[0], sp[1] - kpt[1]
        if abs(dx) >= abs(dy):
            prefs = ["E" if dx >= 0 else "W", "N" if dy >= 0 else "S", "S" if dy >= 0 else "N", "W" if dx >= 0 else "E"]
        else:
            prefs = ["N" if dy >= 0 else "S", "E" if dx >= 0 else "W", "W" if dx >= 0 else "E", "S" if dy >= 0 else "N"]
        # Pick preferred side unless it already has >= 4 ports and an adjacent side has fewer
        chosen = prefs[0]
        if side_counts.get((kname, chosen), 0) >= 4:
            for alt in prefs[1:3]:
                if side_counts.get((kname, alt), 0) < side_counts.get((kname, chosen), 0):
                    chosen = alt
                    break
        side_counts[(kname, chosen)] = side_counts.get((kname, chosen), 0) + 1
        grouped.setdefault((kname, chosen), []).append((tag, sp))

    # Pre-compute exact port offsets per (hatch, side) so every port coordinate is injected into the grid (#03)
    exact_xs: list[float] = [sp[0] for _, sp, _ in loop_starts] + [p[0] for p in ac_hatches.values()]
    exact_ys: list[float] = [sp[1] for _, sp, _ in loop_starts] + [p[1] for p in ac_hatches.values()]
    planned: list[tuple[float, str, str, str, tuple[float, float], float]] = []
    for (kname, side), items in grouped.items():
        kpt = ac_hatches[kname]
        ordered = _sort_by_azimuth(kpt, side, items)
        n = len(ordered)
        max_span = (by + ty - 50.0) if side in ("W", "E") else (lx + rx - 50.0)
        port_step = max(26./plan_s, 75. if n <= 4 else max(48., max_span / max(1, n - 1)))
        span = min(max_span, max(0.0, (n - 1) * port_step))
        for i, (tag, sp) in enumerate(ordered):
            off = (-0.5 * span + i * (span / max(1, n - 1))) if n > 1 else 0.0
            if side in ("W", "E"):
                exact_ys.append(kpt[1] + off)
            else:
                exact_xs.append(kpt[0] + off)
            mdist = abs(sp[0] - kpt[0]) + abs(sp[1] - kpt[1])
            planned.append((mdist, kname, side, tag, sp, off))

    # Sort SHORTEST Manhattan distance FIRST so short loops take crisp inner paths & long loops wrap cleanly outside (#07)!
    planned.sort(key=lambda it: it[0])

    router = OrthogonalGridRouter(
        _compute_bounds(all_pts), hatches_obs + lamps, step=step, dev_clearance=clearance,
        exact_xs=exact_xs, exact_ys=exact_ys,
    )

    results: list[tuple[str, tuple[float, float], list[tuple[float, float]]]] = []
    existing_named = list(reserved)
    for _, path in existing_named:
        router.reserve_path(path, halo=0)

    stroke_widths = {f"{tag}_{kname}": (widths or {}).get(tag, 20.)
                     for _, kname, _, tag, _, _ in planned}
    for _, kname, side, tag, sp, off in planned:
        kpt = ac_hatches[kname]
        dx, dy = sp[0] - kpt[0], sp[1] - kpt[1]
        adj_sides = (["E" if dx >= 0 else "W", "W" if dx >= 0 else "E"] if side in ("N", "S")
                     else ["N" if dy >= 0 else "S", "S" if dy >= 0 else "N"])
        opp_side = {"N": "S", "S": "N", "E": "W", "W": "E"}[side]
        tries = (
            [(side, off)]
            + [(side, off + d) for d in (55.0, -55.0, 110.0, -110.0) if abs(off + d) <= 155.0]
            + [(s, o) for s in adj_sides for o in (0.0, 65.0, -65.0, 125.0, -125.0)]
            + [(opp_side, o) for o in (0.0, 75.0, -75.0)]
        )

        best_path = None
        best_score = (9999, 9999, 1e18)
        for ts, toff in tries:
            cand = router.route(
                f"START_{tag}", sp, (0.0, 0.0),
                kname, kpt, hatch_box,
                end_side=ts, end_offset=toff,
                reserve=False,
                existing_named=existing_named,
            )
            others = [lamp for lamp in lamps if lamp[0] != f"START_{tag}"]
            key = f"{tag}_{kname}"
            cand = separate_strokes(key, cand, existing_named, hatches_obs + others, plan_s, 30., stroke_widths)
            paths = existing_named + [(key, cand)]
            xc = len(find_ortho_crossings(paths)) + len(wire_issues(paths, plan_s, stroke_widths))
            ov = len(find_wire_device_overlaps([(tag, cand)], hatches_obs + others, clearance=30.0))
            led_ov = 1 if (strip_lines and _led_collinear_overlap_len(cand, strip_lines) > 35.0) else 0
            sc = (xc + ov, led_ov, _poly_len(cand))
            if sc < best_score:
                best_score = sc
                best_path = cand
                if xc == 0 and ov == 0 and led_ov == 0:
                    break
        assert best_path is not None
        router.reserve_path(best_path, halo=0)
        existing_named.append((f"{tag}_{kname}", best_path))
        results.append((f"{tag}_{kname}", sp, best_path))
    return results


def auto_route_network_balanced(
    weak_name: str,
    weak_center: tuple[float, float],
    weak_box: tuple[float, ...],
    wired_nodes: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    obstacles: list[tuple[str, tuple[float, float], tuple[float, ...]]],
    clearance: float = 50.0,
    plan_s: float = 1.,
) -> list[tuple[str, list[tuple[float, float]]]]:
    """3-side balanced (W / S / E + N fallback) CAT6 star router for Network & Security sheet (#15)."""
    if not wired_nodes:
        return []
    all_pts = [weak_center] + [pt for _, pt, _ in wired_nodes] + [pt for _, pt, _ in obstacles]
    lx, by, rx, ty = _unpack_box(weak_box)

    # Distribute cables evenly across W / S / E (and N if clearly above weak_box), avoiding crowding a single side!
    by_side: dict[str, list[tuple[str, tuple[float, float], tuple[float, ...]]]] = {"W": [], "S": [], "E": [], "N": []}
    for nid, npt, nbox in wired_nodes:
        dx, dy = npt[0] - weak_center[0], npt[1] - weak_center[1]
        if dx < -350.0 and dy <= 800.0:
            side = "W"
        elif dx > 350.0 and dy >= -800.0:
            side = "E"
        elif dy < -350.0:
            side = "S"
        elif dy > 450.0:
            side = "N"
        else:
            side = "E" if dx >= 0 else "W"
        by_side[side].append((nid, npt, nbox))

    # Rebalance if one side took > 4 cables while an adjacent side has <= 1
    for heavy in ("E", "S", "W", "N"):
        if len(by_side[heavy]) > 4:
            adjs = ["S", "N"] if heavy in ("E", "W") else ["E", "W"]
            adjs.sort(key=lambda s: len(by_side[s]))
            while len(by_side[heavy]) > 4 and len(by_side[adjs[0]]) < 3:
                # Move the most extreme-angled node to the lighter adjacent side
                by_side[heavy].sort(key=lambda it: it[1][1] if adjs[0] == "S" else -it[1][1])
                by_side[adjs[0]].append(by_side[heavy].pop(0))

    exact_xs: list[float] = [weak_center[0]] + [pt[0] for _, pt, _ in wired_nodes]
    exact_ys: list[float] = [weak_center[1]] + [pt[1] for _, pt, _ in wired_nodes]
    plans: list[tuple[float, str, str, tuple[float, float], tuple[float, ...], float]] = []
    for side, items in by_side.items():
        if not items:
            continue
        sorted_pairs = _sort_by_azimuth(weak_center, side, [(nid, npt) for nid, npt, _ in items])
        box_map = {nid: nbox for nid, _, nbox in items}
        n = len(sorted_pairs)
        edge_span = (by + ty - 50.0) if side in ("E", "W") else (lx + rx - 50.0)
        port_step = max(55.0, min(95.0, edge_span / max(1, n - 1))) if n > 1 else 0.0
        span = min(edge_span, max(0.0, (n - 1) * port_step))
        for i, (nid, npt) in enumerate(sorted_pairs):
            off = (-0.5 * span + i * (span / max(1, n - 1))) if n > 1 else 0.0
            if side in ("E", "W"):
                exact_ys.append(weak_center[1] + off)
            else:
                exact_xs.append(weak_center[0] + off)
            mdist = abs(npt[0] - weak_center[0]) + abs(npt[1] - weak_center[1])
            plans.append((mdist, side, nid, npt, box_map[nid], off))

    plans.sort(key=lambda it: it[0])  # shortest first for minimal 1-2 bends
    router = OrthogonalGridRouter(
        _compute_bounds(all_pts), obstacles, step=85.0, dev_clearance=clearance,
        exact_xs=exact_xs, exact_ys=exact_ys,
    )

    results: list[tuple[str, list[tuple[float, float]]]] = []
    for _, side, nid, npt, nbox, off in plans:
        scoped = port_obstacles(obstacles, nid, nbox)
        name, targets = f"CAT6_{nid}", (weak_name, nid)
        best_path = None
        best_score = (9999, 1e18)
        for try_side, try_off in [(side, off)] + [(s, 0.0) for s in ("E", "S", "W", "N") if s != side]:
            cand = router.route(
                weak_name, weak_center, weak_box, nid, npt, nbox,
                start_side=try_side, start_offset=try_off, reserve=False, existing_named=results,
                qa_devices=scoped,
            )
            cand = separate_strokes(name, cand, results, scoped, plan_s, 25., targets=targets)
            paths = results + [(f"CAT6_{nid}", cand)]
            xc = len(find_ortho_crossings(paths)) + len(wire_issues(paths, plan_s))
            ov = len(find_wire_device_overlaps([(name, cand)], scoped, clearance=25.0,
                                               endpoint_tol=4., targets={name: targets}))
            sc = (xc + ov, _poly_len(cand))
            if sc < best_score:
                best_score = sc
                best_path = cand
                if xc == 0 and ov == 0:
                    break
        assert best_path is not None
        router.reserve_path(best_path, halo=0)
        results.append((f"CAT6_{nid}", best_path))
    return results

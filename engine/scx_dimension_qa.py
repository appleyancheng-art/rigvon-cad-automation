"""Offline evidence for P008. Read the emitted measurements, never the layout flags."""
from __future__ import annotations

from collections import defaultdict
from math import atan2, dist, floor

# Millimetres. Snap only coincident drafting seams, never extrapolate a missing side.
JOIN_MM = 1.0
VISUAL_MM = 34.0
COVE_MIN_Y = 350.0
COVE_TIER_MM = 180.0
WALL_RETURN_MM = 650.0


class BaseSegments(list):
    """Keep exact minor arc curvature alongside the topology approximation."""
    def __init__(self, data):
        super().__init__(tuple(map(float, s)) for s in data.get("segments", []))
        self.curves = {}
        for i, bulge in data.get("arc_bulges", {}).items():
            a, b, c, d = self[int(i)]
            self.curves[(a, b), (c, d)] = bulge
            self.curves[(c, d), (a, b)] = -bulge


class _CurvedFace(list):
    def __init__(self, face, curves):
        super().__init__(face)
        self.caps = [(a, b, curves[a, b]) for a, b in face if (a, b) in curves]


def _ceiling_only(plan, ceiling):
    """Subtract shared collinear intervals, independent of endpoint order or segmentation."""
    # Index horizontal/vertical strokes by their transverse coordinate. This
    # avoids scanning the full plan for every wall on a typical floor drawing.
    axis_lines = defaultdict(list)
    sloped = []
    for a, b, c, d in plan:
        if (a, b) == (c, d):
            continue
        if abs(a-c) <= JOIN_MM or abs(b-d) <= JOIN_MM:
            k = int(abs(a-c) > abs(b-d))
            axis_lines[k, floor((a if k == 0 else b) / JOIN_MM)].append((a, b, c, d))
        else:
            sloped.append((a, b, c, d))
    for x, y, a, b in ceiling:
        length = dist((x, y), (a, b))
        if length <= JOIN_MM:
            continue
        u, v = (a-x)/length, (b-y)/length
        if abs(x-a) <= JOIN_MM or abs(y-b) <= JOIN_MM:
            k = int(abs(x-a) > abs(y-b))
            i = floor((x if k == 0 else y) / JOIN_MM)
            near = [s for j in range(i-2, i+3) for s in axis_lines.get((k, j), ())]
            near.extend(sloped)
        else:
            near = plan
        remove = []
        for x1, y1, x2, y2 in near:
            # Compare only the shared interval. Extending a slightly tilted short
            # segment to the far end of a long wall amplifies drafting noise.
            first, last = (x1-x)*u + (y1-y)*v, (x2-x)*u + (y2-y)*v
            lo, hi = max(0., min(first, last)), min(length, max(first, last))
            if hi-lo <= JOIN_MM:
                continue
            d1, d2 = (x1-x)*v - (y1-y)*u, (x2-x)*v - (y2-y)*u
            slope = (d2-d1)/(last-first)
            if abs(d1+(lo-first)*slope) <= JOIN_MM and abs(d1+(hi-first)*slope) <= JOIN_MM:
                remove.append((lo, hi))
        cursor = 0.
        for lo, hi in sorted(remove):
            if lo-cursor > JOIN_MM:
                yield (x+u*cursor, y+v*cursor), (x+u*lo, y+v*lo)
            cursor = max(cursor, hi)
        if length-cursor > JOIN_MM:
            yield (x+u*cursor, y+v*cursor), (a, b)


def _ceiling_graph(plan, ceiling):
    """Preserve small corner returns and chamfers, including at branching vertices."""
    segments = {tuple(sorted(pair)) for pair in _ceiling_only(plan, ceiling)}

    # A single representative per joint avoids transitive snapping across a gap.
    bins = defaultdict(list)
    snapped = {}
    for p in sorted({p for pair in segments for p in pair}):
        i, j = (floor(v / JOIN_MM) for v in p)
        candidates = [(dist(p, q), q) for x in (i-1, i, i+1) for y in (j-1, j, j+1)
                      for q in bins.get((x, y), ())]
        if candidates and min(candidates)[0] <= JOIN_MM:
            snapped[p] = min(candidates)[1]
        else:
            snapped[p] = p
            bins[i, j].append(p)

    edges = defaultdict(set)
    for a, b in segments:
        p, q = snapped[a], snapped[b]
        if p != q:
            edges[p].add(q)
            edges[q].add(p)
    return edges


def _intersects(first, second):
    """Include touching edges, so touching or crossing contours cannot be nested."""
    (ax, ay), (bx, by) = first
    (cx, cy), (dx, dy) = second
    if (min(ax, bx) > max(cx, dx) or min(cx, dx) > max(ax, bx)
            or min(ay, by) > max(cy, dy) or min(cy, dy) > max(ay, by)):
        return False

    def side(p, q, r):
        return (q[0]-p[0])*(r[1]-p[1]) - (q[1]-p[1])*(r[0]-p[0])

    a, b = first
    c, d = second
    return side(a, b, c)*side(a, b, d) <= 0 and side(c, d, a)*side(c, d, b) <= 0


def _simple_face(vertices):
    if len(vertices) < 3:
        return None
    sides = list(zip(vertices, vertices[1:] + vertices[:1]))
    if sum(x*d-y*c for (x, y), (c, d) in sides) <= 0:
        return None
    for i, edge in enumerate(sides):
        for j in range(i+2, len(sides)):
            if i == 0 and j == len(sides)-1:
                continue
            if _intersects(edge, sides[j]):
                return None
    return sides


def _closed_trays(cove_h, cove_v, plan, ceiling):
    """Follow the bounded faces of a branched drawing, excluding its outer walk."""
    if not plan or not cove_h or not cove_v:
        return
    edges = _ceiling_graph(plan, ceiling)
    # Each directed edge has one successor, the clockwise predecessor of
    # its reverse. The bounded face stays on the left at every junction.
    turns = {}
    for p, neighbours in edges.items():
        ordered = sorted(neighbours, key=lambda q: (atan2(q[1]-p[1], q[0]-p[0]), q))
        for i, q in enumerate(ordered):
            turns[q, p] = ordered[i-1]
    while turns:
        a, b = next(iter(turns))
        stack, positions = [a], {a: 0}
        while (a, b) in turns:
            a, b = b, turns.pop((a, b))
            if a in positions:
                # An out-and-back spur is only two vertices. A repeated joint
                # splits a walk into rings, so a hanging branch cannot close a gap.
                start = positions[a]
                if face := _simple_face(stack[start:]):
                    curves = getattr(ceiling, "curves", {})
                    yield _CurvedFace(face, curves) if curves else face
                for vertex in stack[start+1:]:
                    del positions[vertex]
                del stack[start+1:]
            else:
                positions[a] = len(stack)
                stack.append(a)


def _contains(ring, fixture):
    x, y = fixture
    inside = sum((b > y) != (d > y) and x < a + (y-b)*(c-a)/(d-b)
               for (a, b), (c, d) in ring) % 2 == 1
    # The symmetric difference between an arc and its chord is a circular
    # segment. Test its true radius near the edge, regardless of winding.
    for (a, b), (c, d), bulge in getattr(ring, "caps", ()):
        length = dist((a, b), (c, d))
        if not length or not bulge:
            continue
        u, v = (c-a)/length, (d-b)/length
        along = (x-a)*u + (y-b)*v
        normal = (y-b)*u - (x-a)*v
        if not 0 <= along <= length or abs(normal) > abs(bulge)*length/2 + 1e-6:
            continue
        error = along*(along-length) + normal*(normal - length*(1/bulge-bulge)/2)
        if abs(error) <= 1e-7:
            return False
        if abs(normal) < 1e-8:
            inside = bulge > 0
        elif normal*bulge < 0 and error < 0:
            inside = not inside
    return inside


def structural_corners(walls, axis):
    """Actual returns of tagged walls. Both perpendicular source strokes
    must end at the same point. Do not extrapolate a side from a loose jamb.
    """
    ends = set()
    for s in walls:
        if abs(s[axis]-s[axis+2]) < 8 and abs(s[1-axis]-s[3-axis]) >= 8:
            ends.update((tuple(s[:2]), tuple(s[2:])))
    for s in walls:
        if abs(s[axis]-s[axis+2]) >= 240 and abs(s[1-axis]-s[3-axis]) < 8:
            a, b = tuple(s[:2]), tuple(s[2:])
            for corner, other in ((a, b), (b, a)):
                if corner in ends:
                    yield corner, other


def wall_caps(walls, axis):
    """A short face is measurable only when it joins two long returns."""
    corners = {p: other for p, other in structural_corners(walls, axis)}
    for s in walls:
        p, q = tuple(s[:2]), tuple(s[2:])
        if (p in corners and q in corners and abs(p[axis]-q[axis]) < 8
                and 120 <= abs(p[1-axis]-q[1-axis]) < 240
                and (corners[p][axis]-p[axis]) * (corners[q][axis]-q[axis]) > 0):
            yield s


def merge_colinear_walls(walls, axis):
    """Merge exactly colinear touching wall segments along `axis` (0=vertical, 1=horizontal).

    AutoCAD plans frequently split one continuous structural wall into touching
    sub-segments (e.g. 155 + 200 + 400 mm). Only segments sharing the exact same
    transverse coordinate (<= 0.01 mm) and touching within JOIN_MM (1.0 mm) are
    merged; non-touching or slightly tilted segments keep their exact endpoints.
    """
    out = []
    candidates = []
    for seg in walls:
        a, b = seg[axis], seg[axis + 2]
        if abs(a - b) > 0.01:
            if abs(a - b) < 8:
                out.append(seg)
            continue
        lo, hi = sorted((seg[1 - axis], seg[3 - axis]))
        if hi - lo < 1e-3:
            continue
        c = 0.5 * (a + b)
        candidates.append((c, lo, hi))
    # Bound the whole cluster by its first coordinate, not by the last
    # neighbour (which would admit arbitrarily large cumulative drift).
    groups = []
    for item in sorted(candidates):
        if not groups or item[0] > groups[-1][0][0] + .01 + 1e-9:
            groups.append([])
        groups[-1].append(item)
    for items in groups:
        items.sort(key=lambda t: (t[1], t[2]))
        cur_c, cur_lo, cur_hi = items[0]
        for c, lo, hi in items[1:]:
            if lo <= cur_hi + JOIN_MM:
                cur_hi = max(cur_hi, hi)
            else:
                out.append((cur_c, cur_lo, cur_c, cur_hi) if axis == 0 else (cur_lo, cur_c, cur_hi, cur_c))
                cur_c, cur_lo, cur_hi = c, lo, hi
        out.append((cur_c, cur_lo, cur_c, cur_hi) if axis == 0 else (cur_lo, cur_c, cur_hi, cur_c))
    return sorted(out, key=tuple)


def _on_wall(axis, point, walls, *, min_length=240):
    """The layout uses either a source endpoint or the median of a near-axis line."""
    for seg in walls:
        a, b = seg[axis], seg[axis+2]
        lo, hi = sorted((seg[1-axis], seg[3-axis]))
        if (abs(a-b) < 8 and hi-lo >= min_length and lo - 1e-6 <= point[1-axis] <= hi + 1e-6
                and abs(point[axis] - (a+b)/2) <= abs(a-b)/2 + 1e-6):
            return True
    return False


def confirmed_partitions(partitions, plan):
    """Separate the four-line overlap from nearby clipped ceiling endpoints."""
    runs, ends = set(), set()
    for axis in (0, 1):
        def spans(lines):
            for s in lines:
                a, b = s[axis], s[axis+2]
                lo, hi = sorted((s[1-axis], s[3-axis]))
                if abs(a-b) < 8 and hi-lo >= 1000:
                    yield (a+b)/2, lo, hi, s

        plan_edges = list(spans(plan))
        paired = []
        for pos, lo, hi, seg in spans(partitions):
            for p, a, b, _ in plan_edges:
                if abs(pos-p) <= 18 and min(hi, b)-max(lo, a) >= 800:
                    paired.append((pos, max(lo, a), min(hi, b), seg))
        for x, a, b, seg in paired:
            for y, c, d, other in paired:
                lo, hi = max(a, c), min(b, d)
                if not (60 <= abs(x-y) <= 280 and hi-lo >= 800):
                    continue
                runs.add((x, lo, x, hi) if axis == 0 else (lo, x, hi, x))
                # The layout can clamp to the tip of the continuous double
                # line. Only that endpoint may be reviewed, never the whole
                # extension, a lone line or a distant part of another room.
                low, high = sorted((other[1-axis], other[3-axis]))
                for p in (tuple(seg[:2]), tuple(seg[2:])):
                    t = p[1-axis]
                    if low <= t <= high and 0 < max(lo-t, t-hi) <= WALL_RETURN_MM:
                        ends.add((axis, p))
    return runs, ends


def _on_tray(ring, anchor):
    x, y = anchor
    return any(abs(b-d) < 8 and abs(y-(b+d)/2) <= JOIN_MM
               and min(a, c)-JOIN_MM <= x <= max(a, c)+JOIN_MM
               for (a, b), (c, d) in ring)


def _encloses(ring, points):
    """All vertices and the connecting segments must lie strictly inside."""
    return (all(_contains(ring, p) for p in points)
            and not any(_intersects(edge, interval) for interval in zip(points, points[1:])
                        for edge in ring))


def _nested(inner, outer):
    return _encloses(outer, [a for a, b in inner] + [inner[0][0]])


def _band_pair(rings, chain, lower, upper):
    """Check for two closed trim strips within a single enclosing tray.

    A strip on its own, two detached lines or a broken parent cannot establish
    this secondary reference. The emitted endpoints must lie on the real strips.
    """
    def strip_span(ring):
        xs, ys = zip(*(a for a, _ in ring))
        if (len(ring) == 4 and max(ys) - min(ys) <= COVE_TIER_MM
                and all(abs(x-a) < 8 or abs(y-b) < 8 for (x, y), (a, b) in ring)):
            return min(xs), max(xs)

    points = [p for _, p in chain]
    for bottom in lower:
        low = rings[bottom]
        span = strip_span(low)
        if not span or max(a[1] for a, b in low) >= points[0][1]:
            continue
        for top in upper:
            high = rings[top]
            other = strip_span(high)
            if (not other or any(abs(x-y) > JOIN_MM for x, y in zip(span, other))
                    or min(a[1] for a, b in high) <= points[-1][1]):
                continue
            for k, parent in enumerate(rings):
                if (_encloses(parent, points) and _nested(low, parent) and _nested(high, parent)):
                    return (bottom, top, k)
    return None


def _transition(chain, left, right, rings):
    """Classify secondary references separately, never as exact closures."""
    points = [p for _, p in chain]
    if "wall" in left or "wall" in right:
        # A lamp just outside a cove may use only its wall-side datum. The
        # placement algorithm itself omits cove edges within COVE_MIN_Y.
        ordered = points if "wall" in left else points[::-1]
        x, y = ordered[0]
        for k in (right if "wall" in left else left):
            if k == "wall":
                continue
            ring = rings[k]
            if (not _contains(ring, ordered[0]) and _encloses(ring, ordered[1:])
                    and any(abs(b-d) < 8 and min(a, c) <= x <= max(a, c)
                            and abs(y-(b+d)/2) < COVE_MIN_Y
                            and _intersects(((a, b), (c, d)), ordered[:2])
                            for (a, b), (c, d) in ring)):
                return "mixed_reference"
    else:
        for i in left:
            for j in right:
                a, b = rings[i], rings[j]
                if (_encloses(a, points) and _encloses(b, points)
                        and (_nested(a, b) or _nested(b, a))):
                    return "nested_tray"
    return None


def _assess_axis(nodes, chains, intervals, anchors, rings, exact):
    """Check that each lamp reaches an anchor and each interval is present."""
    graph = defaultdict(set)
    measured = {frozenset((exact[i], exact[j])) for i, j in intervals}

    def has_spacing(i, j):
        if nodes[i] == nodes[j]:
            return exact[i] == exact[j] or frozenset((exact[i], exact[j])) in measured
        return nodes[j] in graph[nodes[i]]

    lower, upper = defaultdict(set), defaultdict(set)
    for i, j in intervals:
        graph[nodes[i]].add(nodes[j])
        graph[nodes[j]].add(nodes[i])
    for i, below, boundaries in anchors:
        (lower if below else upper)[nodes[i]].update(boundaries)
    reached = set(lower) | set(upper)
    pending = list(reached)
    while pending:
        for neighbour in graph[pending.pop()] - reached:
            reached.add(neighbour)
            pending.append(neighbour)
    missing = [i for i in range(len(nodes)) if nodes[i] not in reached]
    broken, review = [], defaultdict(list)
    for chain in chains:
        if len(chain) < 2:
            continue
        ids = [i for i, _ in chain]
        seq = [nodes[i] for i in ids]
        left, right = lower[seq[0]], upper[seq[-1]]
        shared = left & right
        points = [p for _, p in chain]
        # Only a genuinely identical projection has no measurable interval.
        # A short nonzero span still needs its own dimension even in a visual row.
        if not all(has_spacing(i, j) for i, j in zip(ids, ids[1:])):
            broken.append(ids)
        elif "wall" in shared:
            continue
        elif any(isinstance(k, tuple) and _encloses(rings[k[2]], points) for k in shared):
            review["paired_bands"].append(ids)
        elif any(isinstance(k, tuple) for k in left | right):
            broken.append(ids)
        elif any(_encloses(rings[k], points) for k in shared):
            continue
        elif not left or not right:
            side = left | right
            if "wall" in side or any(_encloses(rings[k], points) for k in side):
                review["single_side"].append(ids)
            else:
                broken.append(ids)
        elif reason := _transition(chain, left, right, rings):
            review[reason].append(ids)
        else:
            broken.append(ids)
    return missing, broken, review


def tray_datums(chain, bottom, top, rings, cove_h, crosses):
    """Pick two measured edges of one proven enclosure, never repair a broken tray.

    Both original end references have to be real. A wall and a tray may
    switch to wall-to-wall only for the verified edge-lamp transition.
    """
    points = [p for _, p in chain]
    def candidates(end, height):
        if height is None:
            return set()
        return {k for k, ring in enumerate(rings) if _on_tray(ring, (end[0], height))}

    lo, hi = points[0], points[-1]
    lower, upper = candidates(lo, bottom), candidates(hi, top)
    if not lower or not upper:
        # A cosmetic trim may share one edge with the floor plan. Prefer an
        # actual nearby edge on the opposite end's *same* complete enclosure.
        # Never borrow another room's ring, bridge a gap or extrapolate a line.
        if bottom is not None and top is not None and (lower or upper):
            option = []
            point, old, sign = (lo, bottom, -1) if not lower else (hi, top, 1)
            x, y = point
            for k in lower | upper:
                if not _encloses(rings[k], points):
                    continue
                for a, h, b, _ in cove_h:
                    if (a <= x <= b and COVE_MIN_Y <= sign*(h-y) <= 2600
                            and abs(h-old) <= COVE_TIER_MM and _on_tray(rings[k], (x, h))
                            and not crosses(h, y, x, include_doors=True)):
                        option.append((abs(h-old), h))
            if option:
                new = min(option)[1]
                return (new, top) if not lower else (bottom, new)
        if (bottom is None) != (top is None):
            ends = (lower if bottom is not None else {"wall"}, upper if top is not None else {"wall"})
            if _transition(chain, *ends, rings) == "mixed_reference":
                return None, None
        return bottom, top
    if any(_encloses(rings[k], points) for k in lower & upper):
        return bottom, top

    # Only a nested pair or matching narrow trims within a closed parent
    # may change tiers. Unrelated or incomplete frames retain their errors.
    allowed = set()
    for i in lower:
        for j in upper:
            if (_encloses(rings[i], points) and _encloses(rings[j], points)
                    and (_nested(rings[i], rings[j]) or _nested(rings[j], rings[i]))):
                allowed.update((i, j))
    if not allowed:
        pair = _band_pair(rings, chain, lower, upper)
        if pair:
            allowed.add(pair[2])
    choices = []
    for k in allowed:
        def edges(p, sign):
            x, y = p
            for a, h, b, _ in cove_h:
                if (a <= x <= b and COVE_MIN_Y <= sign*(h-y) <= 2600
                        and _on_tray(rings[k], (x, h)) and not crosses(h, y, x, include_doors=True)):
                    yield h
        for b in edges(lo, -1):
            for t in edges(hi, 1):
                choices.append((t-b, b, t))
    return min(choices)[1:] if choices else (bottom, top)


def dimension_evidence(fixtures, dims, h_chains, v_chains, walls,
                       cove_h, cove_v, plan, ceiling, wall_source, partitions=()):
    """Keep exact diagnostics alongside Wave 1.1's separate visual-alignment review."""
    index = {tuple(point): i for i, point in enumerate(fixtures)}
    rings = list(_closed_trays(cove_h, cove_v, plan, ceiling))
    partitions, tips = confirmed_partitions(partitions, plan) if walls and partitions else ((), ())
    stats = {"anchors": [], "unverified": [], "partition_end": []}
    stats["duplicates"] = [i for i, p in enumerate(fixtures) if index[tuple(p)] != i]
    for axis, orient, chains, transverse in ((0, "H", h_chains, v_chains),
                                             (1, "V", v_chains, h_chains)):
        intervals, anchors, bands = [], [], {}
        corners = set(structural_corners(walls, axis))
        caps = list(wall_caps(walls, axis))
        merged_walls = merge_colinear_walls(walls, axis)
        for number, dim in enumerate(dims):
            if dim["orient"] != orient:
                continue
            a, b = (dim["x1"], dim["y1"]), (dim["x2"], dim["y2"])
            if not dim["is_wall"]:
                intervals.append((index[a], index[b]))
                continue
            matches = [p for p in (a, b) if p in index]
            if len(matches) != 1:
                dim["anchor_source"] = "ambiguous"
                stats["unverified"].append(number)
                continue
            lamp = matches[0]
            anchor = b if lamp == a else a
            if _on_wall(axis, anchor, walls) or _on_wall(axis, anchor, merged_walls):
                source, boundaries = wall_source, {"wall"}
            elif _on_wall(axis, anchor, caps, min_length=120) and anchor[1-axis] == lamp[1-axis]:
                source, boundaries = "structural_cap", {"wall"}
            elif any(anchor == corner and min(corner[axis], other[axis]) <= lamp[axis] <= max(corner[axis], other[axis])
                     and abs(anchor[axis] - lamp[axis]) <= 2600
                     and abs(anchor[1-axis] - lamp[1-axis]) <= 1150
                     for corner, other in corners):
                source, boundaries = "structural_corner", {"wall"}
            elif walls and _on_wall(axis, anchor, partitions):
                source, boundaries = "shared_partition", {"wall"}
            elif (axis, anchor) in tips:
                source, boundaries = "shared_partition", {"wall"}
                stats["partition_end"].append(number)
            else:
                source = "closed_tray"
                on_edge = {i for i, ring in enumerate(rings) if _on_tray(ring, anchor)} \
                    if axis == 1 and _on_wall(axis, anchor, cove_h) else set()
                boundaries = {i for i in on_edge if _contains(rings[i], lamp)}
                if not boundaries and on_edge:
                    bands[index[lamp], anchor[axis] < lamp[axis]] = (number, on_edge)
                    continue
            if not boundaries:
                dim["anchor_source"] = "unverified"
                stats["unverified"].append(number)
                continue
            dim["anchor_source"] = source
            stats["anchors"].append((number, source))
            anchors.append((index[lamp], anchor[axis] < lamp[axis], boundaries))

        for chain in chains:
            if not bands or len(chain) < 2:
                continue
            lo, hi = (chain[0][0], True), (chain[-1][0], False)
            if lo not in bands or hi not in bands:
                continue
            pair = _band_pair(rings, chain, bands[lo][1], bands[hi][1])
            if pair:
                for end in (lo, hi):
                    n, _ = bands.pop(end)
                    dims[n]["anchor_source"] = "closed_trim"
                    stats["anchors"].append((n, "closed_trim"))
                    anchors.append((*end, {pair}))
        for n, _ in bands.values():
            dims[n]["anchor_source"] = "unverified"
            stats["unverified"].append(n)
        # Only share within an actual perpendicular chain, already split at
        # walls and doorways. Never round fixture coordinates or alter the drawing.
        exact = {i: (col, p[axis]) for col, row in enumerate(transverse) for i, p in row}
        visual = {}
        for col, row in enumerate(transverse):
            values = [p[axis] for _, p in row]
            aligned = max(values) - min(values) <= VISUAL_MM
            for i, _ in row:
                visual[i] = col if aligned else exact[i]
        miss, broken, exact_review = _assess_axis(exact, chains, intervals, anchors, rings, exact)
        hard_miss, hard_broken, review = _assess_axis(visual, chains, intervals, anchors, rings, exact)
        suffix = "xy"[axis]
        stats["miss_" + suffix] = miss
        stats["unclosed_" + suffix] = broken + [ids for group in exact_review.values() for ids in group]
        projected = set(miss) - set(hard_miss)
        for ids in stats["unclosed_" + suffix]:
            if ids not in hard_broken and not any(ids in group for group in review.values()):
                projected.update(ids)
        stats["visual_" + suffix] = sorted(projected)
        stats["single_side_" + suffix] = review["single_side"]
        if axis == 1:
            for key in ("nested_tray", "mixed_reference", "paired_bands"):
                stats[key] = review[key]
        stats["hard_miss_" + suffix] = hard_miss
        stats["hard_unclosed_" + suffix] = hard_broken
    return stats

"""Generic Config-Driven Production Runner for Rigvon 沈晨笑标准版 (v3.0).

THE SINGLE MANDATORY ENTRYPOINT for generating ANY new client smart-home construction drawing set
(P000..P008 or P000..P009) on ANY Mac + AutoCAD 2024/2025/2026 by ANY AI Agent
(Antigravity / Codex / Claude Code / Doubao / Cursor).

Enforces ALL 沈晨笑标准版 v3.0 hard rules automatically:
  1. Clones the 39-block all-in-one zero-defect master template (templates/rigvon_scx_standard.dwg).
  2. Never allows freehand frames, legends, or hand-drawn rectangles/circles in place of SCX_* blocks.
  3. Automatically calculates exact 4-way block border trim boxes via compute_block_plan_box() (0.00mm gaps!).
  4. Runs ALL 3 automated geometric QA gates BEFORE touching AutoCAD:
       - find_ortho_crossings() == 0       (Zero intra-system wire crossings)
       - find_wire_device_overlaps() == 0  (Zero wires overlapping/grazing non-target devices)
       - find_endpoint_gaps() == 0         (Zero endpoints > 4mm from true block borders)
  5. Enforces 0.05mm thin greyscale PDF base lineweight ((370 . 5), LWDEFAULT=9) & METALMODE=1.
  6. Exports editable .dwg + single-call batch ISO A3 PDFs + bookmarked merged PDF + QA PNG renders.

Usage:
  # Step A — Mandatory 1-second offline preview & 3-gate QA check:
  uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 engine/scx_project_runner.py \\
      --spec ./work/project_spec.json --preview-only

  # Step B — Live AutoCAD 2026 build, PDF merge & automated QA render:
  uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 -u engine/scx_project_runner.py \\
      --spec ./work/project_spec.json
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
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from scx_builder import (  # noqa: E402
    SHEET_H,
    SHEET_PITCH_X,
    SHEET_W,
    ScxDrawingBuilder,
    _pt_dist_to_rect,
    _unpack_box,
    compute_block_plan_box,
    find_ortho_crossings,
    find_wire_device_overlaps,
    load_scx_blocks_meta,
    offset_ortho_polyline,
    route_edge_to_edge,
    simplify_ortho_polyline,
    trim_polyline_endpoints,
)
from scx_custom_symbols import build_all_custom_blocks_lisp  # noqa: E402
from qa_render import render_qa_from_pdf_dir  # noqa: E402

TPL_DWG = ROOT / "templates" / "rigvon_scx_standard.dwg"
LIN_FILE = ROOT / "templates" / "rigvon_scx.lin"
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)


def _ortho_l(p1: tuple[float, float], p2: tuple[float, float], horiz_first: bool = True) -> list[tuple[float, float]]:
    if abs(p1[0] - p2[0]) < 1.0 or abs(p1[1] - p2[1]) < 1.0:
        return [p1, p2]
    mid = (p2[0], p1[1]) if horiz_first else (p1[0], p2[1])
    return [p1, mid, p2]


def _nn_ortho_chain(start: tuple[float, float], pts: list[tuple[float, float]], prefer_first_horiz: bool | None = None) -> list[tuple[float, float]]:
    rem = list(pts)
    cur = start
    poly = [start]
    step = 0
    while rem:
        def _score(p: tuple[float, float]) -> float:
            dx, dy = abs(p[0] - cur[0]), abs(p[1] - cur[1])
            return (dx + dy) * (0.62 if (dx < 160 or dy < 160) else 1.0)
        nxt = min(rem, key=_score)
        rem.remove(nxt)
        hf = prefer_first_horiz if (step == 0 and prefer_first_horiz is not None) else (abs(nxt[0] - cur[0]) >= abs(nxt[1] - cur[1]))
        poly.extend(_ortho_l(cur, nxt, horiz_first=hf)[1:])
        cur = nxt
        step += 1
    return simplify_ortho_polyline(poly)


def _ensure_thin_base_lsp(src_lsp: Path, dst_lsp: Path, col_solid: int, col_dashed: int, lw_code: int) -> None:
    """Guarantee every entity in an architectural base LSP uses SCX-底图-灰阶 & explicit thin lineweight (0.05mm=5)."""
    raw = src_lsp.read_bytes()
    txt = None
    for enc in ("utf-8", "gb18030"):
        try:
            txt = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if txt is None:
        txt = raw.decode("utf-8", errors="replace")
    out: list[str] = []
    for ln in txt.splitlines():
        s = ln.replace("RIGVON-底图-平面+顶面（250）", "SCX-底图-灰阶")
        s = s.replace("(62 . 250)", f"(62 . {col_dashed})").replace("(62 . 0)", f"(62 . {col_solid})")
        s = s.replace("(43 . 1.0)", "(43 . 0.0)")
        if '(100 . "AcDbEntity")' in s and "(370 ." not in s:
            s = s.replace('(100 . "AcDbEntity")', f'(100 . "AcDbEntity") (370 . {lw_code})', 1)
        out.append(s)
    dst_lsp.write_text("\n".join(out) + "\n", encoding="utf-8")


class ScxProjectContext:
    """Parsed & validated project specification with auto-computed exact block trim boxes."""

    def __init__(self, spec_path: Path) -> None:
        self.spec_path = spec_path.resolve()
        self.spec_dir = self.spec_path.parent
        self.raw = json.loads(self.spec_path.read_text(encoding="utf-8"))
        self.meta = load_scx_blocks_meta()

        proj = self.raw["project"]
        self.project_name: str = proj["name"]
        self.designer: str = proj.get("designer", "沈晨笑")
        self.reviewer: str = proj.get("reviewer", "徐月华")
        self.draw_date: str = proj.get("draw_date", time.strftime("%Y-%m-%d"))
        self.cover_date: str = proj.get("cover_date", self.draw_date.replace("-", "."))
        self.phone: str = proj.get("phone", "徐13600558520")
        self.plan_s: float = float(proj.get("plan_scale", 0.96))
        self.plan_cx: float = float(proj.get("plan_cx", 14850.0))
        self.plan_cy: float = float(proj.get("plan_cy", 9650.0))

        # Output paths (relative to spec file dir if relative)
        out_cfg = self.raw.get("outputs", {})
        self.out_dir = self._res_path(out_cfg.get("dir", "./outputs"))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        safe_slug = proj.get("slug", "rigvon_scx_project")
        self.out_dwg = self.out_dir / f"{safe_slug}_KNX智能施工图_沈晨笑标准版.dwg"
        self.out_pdf_dir = self.out_dir / f"{safe_slug}_pdfs"
        self.out_pdf_dir.mkdir(parents=True, exist_ok=True)
        self.out_qa_dir = self.out_dir / f"{safe_slug}_qa"
        self.out_qa_dir.mkdir(parents=True, exist_ok=True)

        # Sheets enabled
        default_sheets = [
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
        if self.raw.get("sockets"):
            default_sheets.append(("P009", "插座布置图"))
        self.sheets: list[tuple[str, str]] = [
            (s[0], s[1]) for s in self.raw.get("sheets", default_sheets)
        ]
        self.out_merged_pdf = self.out_dir / f"{safe_slug}_KNX智能施工图_沈晨笑标准版_全{len(self.sheets)}页.pdf"

        # Hubs
        hubs = self.raw["hubs"]
        self.smart_box = tuple(map(float, hubs["smart_box"]["pt"]))
        self.smart_rot = float(hubs["smart_box"].get("rot", 0.0))
        self.power_box = tuple(map(float, hubs["power_box"]["pt"]))
        self.power_rot = float(hubs["power_box"].get("rot", math.pi / 2.0))
        self.weak_box = tuple(map(float, hubs["weak_box"]["pt"])) if hubs.get("weak_box") else None
        self.weak_rot = float(hubs["weak_box"].get("rot", math.pi / 2.0)) if hubs.get("weak_box") else 0.0
        self.ac_hatches: dict[str, tuple[float, float]] = {
            k: tuple(map(float, v)) for k, v in hubs["ac_hatches"].items()
        }

        # Exact AutoCAD-measured 4-way boxes for EVERY symbol at this project's PLAN_S!
        self.box_smart = compute_block_plan_box("SCX_SMART_BOX", 0.88, self.plan_s, rot=self.smart_rot, meta=self.meta)
        self.box_power = compute_block_plan_box("SCX_POWER_BOX", 0.95, self.plan_s, rot=self.power_rot, meta=self.meta)
        self.box_weak = compute_block_plan_box("SCX_WEAK_BOX", 0.88, self.plan_s, rot=self.weak_rot, meta=self.meta)
        self.box_hatch = compute_block_plan_box("SCX_AC_HATCH", 0.95, self.plan_s, rot=0.0, meta=self.meta)
        self.box_panel4 = compute_block_plan_box("SCX_KNX_PANEL", 2.05, self.plan_s, rot=0.0, meta=self.meta)
        self.box_sensor = compute_block_plan_box("SCX_PRESENCE_SENSOR", 0.95, self.plan_s, rot=0.0, meta=self.meta)

    def _res_path(self, p: str | Path) -> Path:
        pp = Path(p)
        return pp if pp.is_absolute() else (self.spec_dir / pp).resolve()

    def panel_box(self, panel: dict) -> tuple[float, float, float, float]:
        blk = "SCX_KNX_PANEL" if int(panel.get("keys", 8)) <= 4 else "SCX_KNX_PANEL_8"
        sc = 2.05 if blk == "SCX_KNX_PANEL" else 1.85
        return compute_block_plan_box(blk, sc, self.plan_s, rot=float(panel.get("rot", 0.0)), meta=self.meta)

    def curtain_box(self, cur: dict) -> tuple[float, float, float, float]:
        blk = "SCX_OPEN_CURTAIN_MOTOR" if cur.get("kind", "open") == "open" else "SCX_ROLLER_MOTOR"
        return compute_block_plan_box(blk, 1.05, self.plan_s, rot=float(cur.get("rot", 0.0)), meta=self.meta)

    def pt(self, ox: float, rx: float, ry: float) -> tuple[float, float]:
        return (ox + self.plan_cx + rx * self.plan_s, self.plan_cy + ry * self.plan_s)

    def pts(self, ox: float, rel_pts: list[tuple[float, float]]) -> list[tuple[float, float]]:
        return [self.pt(ox, rx, ry) for rx, ry in simplify_ortho_polyline(rel_pts)]

    def load_segments(self, key: str) -> list[tuple[float, float, float, float]]:
        binfo = self.raw.get("bases", {}).get(key, {})
        mpath = binfo.get("meta_json")
        if mpath:
            mp = self._res_path(mpath)
            if mp.exists():
                data = json.loads(mp.read_text(encoding="utf-8"))
                return [tuple(map(float, s)) for s in data.get("segments", [])]
        return []


def _plan_star_routes(
    src: tuple[float, float],
    src_box: tuple[float, float, float, float],
    targets: dict[str, tuple[float, float]],
    tgt_box: tuple[float, float, float, float],
    custom_routes: dict[str, list[list[float]]] | None = None,
) -> list[tuple[str, list[tuple[float, float]]]]:
    """Build planar non-crossing 1-to-1 parallel star routes from SmartBox to each K_i hatch."""
    custom_routes = custom_routes or {}
    # Split targets into above/right (top exit) vs left/below (bottom planar fanout)
    top_keys = [k for k, pt in targets.items() if pt[1] > src[1] + 200.0]
    bot_keys = [k for k in targets if k not in top_keys]
    # Sort bottom targets by Y descending (highest Y takes leftmost exit port -> zero crossings!)
    bot_keys.sort(key=lambda k: -targets[k][1])

    out: list[tuple[str, list[tuple[float, float]]]] = []
    # Top exits
    n_top = len(top_keys)
    for i, k in enumerate(sorted(top_keys, key=lambda kk: targets[kk][0])):
        kpt = targets[k]
        if k in custom_routes:
            raw = [tuple(map(float, p)) for p in custom_routes[k]]
        else:
            dx = (i - 0.5 * (n_top - 1)) * 160.0 if n_top > 1 else 0.0
            sx = src[0] + dx
            raw = [(sx, src[1]), (sx, kpt[1]), kpt]
        tr = trim_polyline_endpoints(raw, start_half=src_box, end_half=tgt_box, margin=0.0, start_center=src, end_center=kpt)
        out.append((k, tr))

    # Bottom planar exits
    n_bot = len(bot_keys)
    for i, k in enumerate(bot_keys):
        kpt = targets[k]
        if k in custom_routes:
            raw = [tuple(map(float, p)) for p in custom_routes[k]]
        else:
            span = min(560.0, max(160.0, (n_bot - 1) * 180.0))
            dx = (-0.5 * span + i * (span / max(1, n_bot - 1))) if n_bot > 1 else 0.0
            sx = src[0] + dx
            raw = [(sx, src[1]), (sx, kpt[1]), kpt]
        tr = trim_polyline_endpoints(raw, start_half=src_box, end_half=tgt_box, margin=0.0, start_center=src, end_center=kpt)
        out.append((k, tr))
    return out


def compute_all_routes(ctx: ScxProjectContext) -> dict:
    """Compute all P003, P004, P005, P006 routes with exact 0.00mm measured block-border trimming."""
    routes_cfg = ctx.raw.get("routes", {})

    # --- P003: CAT6 + DALI Star + Hand-in-Hand KNX ---
    cat6_routes: list[list[tuple[float, float]]] = []
    if ctx.weak_box:
        if routes_cfg.get("p003_cat6"):
            raw_c6 = [tuple(map(float, p)) for p in routes_cfg["p003_cat6"]]
        else:
            raw_c6 = [ctx.weak_box, (ctx.weak_box[0], ctx.smart_box[1]), ctx.smart_box]
        cat6_routes.append(
            trim_polyline_endpoints(raw_c6, start_half=ctx.box_weak, end_half=ctx.box_smart, margin=0.0, start_center=ctx.weak_box, end_center=ctx.smart_box)
        )

    p3_dali_named = _plan_star_routes(ctx.smart_box, ctx.box_smart, ctx.ac_hatches, ctx.box_hatch, routes_cfg.get("p003_dali"))

    # Build device lookup by ID for KNX hand-in-hand segments
    dev_map: dict[str, tuple[tuple[float, float], tuple[float, float, float, float]]] = {
        "smart_box": (ctx.smart_box, ctx.box_smart),
    }
    for p in ctx.raw.get("panels", []):
        dev_map[p["id"]] = (tuple(map(float, p["pt"])), ctx.panel_box(p))
    for s in ctx.raw.get("sensors", []):
        dev_map[s["id"]] = (tuple(map(float, s["pt"])), ctx.box_sensor)
    for c in ctx.raw.get("curtains", []):
        dev_map[c["id"]] = (tuple(map(float, c["pt"])), ctx.curtain_box(c))

    eib_routes: list[tuple[str, list[tuple[float, float]]]] = []
    if routes_cfg.get("p003_knx_segments"):
        for idx, seg in enumerate(routes_cfg["p003_knx_segments"]):
            a_id, b_id = seg["from"], seg["to"]
            pa, ba = dev_map[a_id]
            pb, bb = dev_map[b_id]
            if seg.get("pts"):
                raw = [tuple(map(float, pt)) for pt in seg["pts"]]
                path = trim_polyline_endpoints(raw, start_half=ba, end_half=bb, margin=0.0, start_center=pa, end_center=pb)
            else:
                path = route_edge_to_edge(
                    pa, pb, ba, bb,
                    horiz_first=bool(seg.get("horiz_first", True)),
                    via_x=seg.get("via_x"),
                    via_y=seg.get("via_y"),
                    margin=0.0,
                )
            eib_routes.append((f"{a_id}->{b_id}", path))
    else:
        # Automatic greedy hand-in-hand nearest-neighbor KNX chain from smart_box through all KNX devices
        rem = [k for k in dev_map if k != "smart_box"]
        cur_id = "smart_box"
        while rem:
            p_cur, b_cur = dev_map[cur_id]
            nxt_id = min(rem, key=lambda k: abs(dev_map[k][0][0] - p_cur[0]) + abs(dev_map[k][0][1] - p_cur[1]))
            rem.remove(nxt_id)
            p_nxt, b_nxt = dev_map[nxt_id]
            hf = abs(p_nxt[0] - p_cur[0]) >= abs(p_nxt[1] - p_cur[1])
            eib_routes.append((f"{cur_id}->{nxt_id}", route_edge_to_edge(p_cur, p_nxt, b_cur, b_nxt, horiz_first=hf, margin=0.0)))
            cur_id = nxt_id

    # --- P004: BVR 2*4 + Independent BV 2*2.5 Feeders ---
    if routes_cfg.get("p004_bvr4"):
        bvr4_raw = [tuple(map(float, p)) for p in routes_cfg["p004_bvr4"]]
    else:
        bvr4_raw = [ctx.power_box, (ctx.power_box[0], ctx.smart_box[1]), ctx.smart_box]
    bvr4 = trim_polyline_endpoints(bvr4_raw, start_half=ctx.box_power, end_half=ctx.box_smart, margin=0.0, start_center=ctx.power_box, end_center=ctx.smart_box)
    p4_feeders_named = _plan_star_routes(ctx.smart_box, ctx.box_smart, ctx.ac_hatches, ctx.box_hatch, routes_cfg.get("p004_feeders"))

    # --- P005: DALI Lighting Dual-Track (Orange BV 2*1.5 + True CAD OFFSET 75mm Blue RVVSP 2*0.75) ---
    def _make_p005_pair(raw_chain: list[tuple[float, float]], k_center: tuple[float, float], off: float = 75.0):
        clean = simplify_ortho_polyline(raw_chain)
        orange = trim_polyline_endpoints(clean, start_half=ctx.box_hatch, end_half=(0.0, 0.0), margin=0.0, start_center=k_center)
        blue_raw = offset_ortho_polyline(clean, off)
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
                blue = trim_polyline_endpoints(blue_in, start_half=ctx.box_hatch, end_half=(0.0, 0.0), margin=0.0, start_center=k_center)
            else:
                blue = simplify_ortho_polyline(blue_raw)
        else:
            blue = simplify_ortho_polyline(blue_raw)
        return orange, blue

    p5_pairs: list[tuple[str, list[tuple[float, float]], list[tuple[float, float]]]] = []
    if routes_cfg.get("p005_chains"):
        for idx, ch in enumerate(routes_cfg["p005_chains"]):
            kname = ch["hatch"]
            kpt = ctx.ac_hatches[kname]
            pts = [tuple(map(float, p)) for p in ch["pts"]]
            off = float(ch.get("offset", 75.0))
            op, bp = _make_p005_pair(pts, kpt, off=off)
            p5_pairs.append((f"{kname}_{idx}", op, bp))
    else:
        # Auto-group all DALI luminaires (spots_75 + spots_55 + grilles; chandeliers EXCLUDED!) by nearest AC hatch
        dali_fix = (
            [tuple(map(float, p)) for p in ctx.raw.get("spots_75", [])]
            + [tuple(map(float, p)) for p in ctx.raw.get("spots_55", [])]
            + [tuple(map(float, g["pt"])) for g in ctx.raw.get("grilles", [])]
        )
        by_k: dict[str, list[tuple[float, float]]] = {k: [] for k in ctx.ac_hatches}
        for fx, fy in dali_fix:
            nearest_k = min(ctx.ac_hatches, key=lambda k: math.hypot(fx - ctx.ac_hatches[k][0], fy - ctx.ac_hatches[k][1]))
            by_k[nearest_k].append((fx, fy))
        for kname, pts in by_k.items():
            if not pts:
                continue
            kpt = ctx.ac_hatches[kname]
            chain = _nn_ortho_chain(kpt, pts)
            op, bp = _make_p005_pair(chain, kpt, off=75.0)
            p5_pairs.append((kname, op, bp))

    # --- P006: Ceiling LED & Chandelier Sky-Blue (ACI 140) Independent Loops + SCX_LED_START_DOT ---
    p6_loops: list[tuple[str, tuple[float, float], list[tuple[float, float]]]] = []
    if routes_cfg.get("p006_loops"):
        for idx, lp in enumerate(routes_cfg["p006_loops"]):
            kname = lp["hatch"]
            kpt = ctx.ac_hatches[kname]
            raw = simplify_ortho_polyline([tuple(map(float, p)) for p in lp["pts"]])
            trimmed = trim_polyline_endpoints(raw, start_half=(0.0, 0.0), end_half=ctx.box_hatch, margin=0.0, end_center=kpt)
            p6_loops.append((f"L{idx}_{kname}", raw[0], trimmed))
    else:
        # Auto-route each ceiling LED strip + each chandelier independently into nearest hatch with staggered offsets
        starts: list[tuple[str, tuple[float, float]]] = []
        for idx, st in enumerate(ctx.raw.get("leds_ceiling", [])):
            sp = tuple(map(float, st.get("start_pt", st["p1"])))
            starts.append((f"LED{idx}", sp))
        for idx, ch in enumerate(ctx.raw.get("chandeliers", [])):
            starts.append((f"CH{idx}", tuple(map(float, ch))))
        by_k_st: dict[str, list[tuple[str, tuple[float, float]]]] = {k: [] for k in ctx.ac_hatches}
        for tag, sp in starts:
            nk = min(ctx.ac_hatches, key=lambda k: math.hypot(sp[0] - ctx.ac_hatches[k][0], sp[1] - ctx.ac_hatches[k][1]))
            by_k_st[nk].append((tag, sp))
        for kname, items in by_k_st.items():
            kpt = ctx.ac_hatches[kname]
            items.sort(key=lambda it: it[1][0])
            n_it = len(items)
            for i, (tag, sp) in enumerate(items):
                dy = (i - 0.5 * (n_it - 1)) * 75.0 if n_it > 1 else 0.0
                dy = max(-150.0, min(150.0, dy))
                ty = kpt[1] + dy
                raw = simplify_ortho_polyline([sp, (sp[0], ty), (kpt[0], ty)])
                trimmed = trim_polyline_endpoints(raw, start_half=(0.0, 0.0), end_half=ctx.box_hatch, margin=0.0, end_center=kpt)
                p6_loops.append((f"{tag}_{kname}", sp, trimmed))

    return {
        "p3_cat6": cat6_routes,
        "p3_dali": p3_dali_named,
        "p3_eib": eib_routes,
        "p4_bvr4": bvr4,
        "p4_feeders": p4_feeders_named,
        "p5_pairs": p5_pairs,
        "p6_loops": p6_loops,
    }


def run_three_qa_gates(ctx: ScxProjectContext, r: dict) -> tuple[int, int, int]:
    """Run ALL 3 automated geometric QA gates (Zero Crossings, Zero Wire-Device Overlaps, Zero Endpoint Gaps)."""
    hatches_devs = [(k, pt, ctx.box_hatch) for k, pt in ctx.ac_hatches.items()]
    p3_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = [("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    if ctx.weak_box:
        p3_devs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
    p3_devs.extend(hatches_devs)
    for p in ctx.raw.get("panels", []):
        p3_devs.append((f"PANEL_{p['id']}", tuple(map(float, p["pt"])), ctx.panel_box(p)))
    for s in ctx.raw.get("sensors", []):
        p3_devs.append((f"SENSOR_{s['id']}", tuple(map(float, s["pt"])), ctx.box_sensor))
    for c in ctx.raw.get("curtains", []):
        p3_devs.append((f"CURTAIN_{c['id']}", tuple(map(float, c["pt"])), ctx.curtain_box(c)))

    p3_all = (
        [(f"CAT6_{i}", wp) for i, wp in enumerate(r["p3_cat6"])]
        + [(f"DALI_{k}", wp) for k, wp in r["p3_dali"]]
        + [(f"EIB_{nm}", wp) for nm, wp in r["p3_eib"]]
    )
    p4_devs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)] + hatches_devs
    p4_all = [("BVR4", r["p4_bvr4"])] + [(f"FEEDER_{k}", wp) for k, wp in r["p4_feeders"]]
    p5_all = []
    for nm, op, bp in r["p5_pairs"]:
        p5_all.append((f"O_{nm}", op))
        p5_all.append((f"B_{nm}", bp))
    p6_all = [(nm, lp) for nm, _, lp in r["p6_loops"]]

    # Gate 1: Crossings
    x_p3k = find_ortho_crossings([(nm, wp) for nm, wp in r["p3_eib"]])
    x_p3d = find_ortho_crossings([(k, wp) for k, wp in r["p3_dali"]])
    x_p4 = find_ortho_crossings(p4_all)
    x_p5 = find_ortho_crossings(p5_all)
    x_p6 = find_ortho_crossings(p6_all)
    total_cross = len(x_p3k) + len(x_p3d) + len(x_p4) + len(x_p5) + len(x_p6)
    print(f"[QA GATE 1 — Crossings] P003_KNX={len(x_p3k)}, P003_DALI={len(x_p3d)}, P004={len(x_p4)}, P005={len(x_p5)}, P006={len(x_p6)}")
    for tag, xs in (("P003_KNX", x_p3k), ("P003_DALI", x_p3d), ("P004", x_p4), ("P005", x_p5), ("P006", x_p6)):
        for a, bn, cx, cy in xs[:10]:
            print(f"   [CROSS {tag}] {a} x {bn} @ ({cx:.0f}, {cy:.0f})")

    # Gate 2: Wire vs Non-Target Device Overlaps
    ov_p3 = find_wire_device_overlaps(p3_all, p3_devs, clearance=45.0)
    ov_p4 = find_wire_device_overlaps(p4_all, p4_devs, clearance=50.0)
    ov_p5 = find_wire_device_overlaps(p5_all, hatches_devs, clearance=35.0)
    ov_p6 = find_wire_device_overlaps(p6_all, hatches_devs, clearance=35.0)
    total_ov = len(ov_p3) + len(ov_p4) + len(ov_p5) + len(ov_p6)
    print(f"[QA GATE 2 — Device Overlaps] P003={len(ov_p3)}, P004={len(ov_p4)}, P005={len(ov_p5)}, P006={len(ov_p6)}")
    for tag, ovs in (("P003", ov_p3), ("P004", ov_p4), ("P005", ov_p5), ("P006", ov_p6)):
        for wn, dn, rsn, hx, hy in ovs[:10]:
            print(f"   [OVERLAP {tag}] {wn} vs {dn} ({rsn}) @ ({hx:.0f}, {hy:.0f})")

    # Gate 3: Endpoint Gaps (<= 4.0mm against real AutoCAD-measured borders)
    def _nearest_gap(pt, devs):
        bn, bd = "", 1e9
        for dn, (cx, cy), dbox in devs:
            lx, by, rx, ty = _unpack_box(dbox)
            d = _pt_dist_to_rect(pt[0], pt[1], cx - lx, cy - by, cx + rx, cy + ty)
            if d < bd:
                bn, bd = dn, d
        return bn, bd

    gaps = []
    for wn, wp in p3_all:
        for side, ep in (("start", wp[0]), ("end", wp[-1])):
            dn, d = _nearest_gap(ep, p3_devs)
            if d > 4.0:
                gaps.append(("P003", f"{wn}.{side}", dn, d))
    for wn, wp in p4_all:
        for side, ep in (("start", wp[0]), ("end", wp[-1])):
            dn, d = _nearest_gap(ep, p4_devs)
            if d > 4.0:
                gaps.append(("P004", f"{wn}.{side}", dn, d))
    for wn, wp in p5_all:
        dn, d = _nearest_gap(wp[0], hatches_devs)
        if d > 4.0:
            gaps.append(("P005", f"{wn}.start", dn, d))
    for wn, _, lp in r["p6_loops"]:
        dn, d = _nearest_gap(lp[-1], hatches_devs)
        if d > 4.0:
            gaps.append(("P006", f"{wn}.end", dn, d))
    print(f"[QA GATE 3 — Endpoint Gaps >4mm] total={len(gaps)}")
    for tag, wn, dn, d in gaps[:10]:
        print(f"   [GAP {tag}] {wn} -> {dn}: {d:.1f}mm")

    return total_cross, total_ov, len(gaps)


def render_previews(ctx: ScxProjectContext, r: dict) -> None:
    from PIL import Image, ImageDraw

    plan_segs = ctx.load_segments("plan")
    ceil_segs = ctx.load_segments("ceil") or plan_segs
    W, H = 1800, 1500
    S = 0.10
    OX, OY = W / 2, H / 2

    def tp(p: tuple[float, float]) -> tuple[float, float]:
        return (OX + p[0] * S, OY - p[1] * S)

    def _base(segs):
        im = Image.new("RGB", (W, H), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        for ax, ay, bx, by in segs:
            dr.line([tp((ax, ay)), tp((bx, by))], fill=(195, 195, 195), width=1)
        return im, dr

    # P003
    im, dr = _base(plan_segs)
    for wp in r["p3_cat6"]:
        dr.line([tp(p) for p in wp], fill=(0, 150, 220), width=3)
    for _, wp in r["p3_dali"]:
        dr.line([tp(p) for p in wp], fill=(30, 60, 220), width=3)
    for _, wp in r["p3_eib"]:
        dr.line([tp(p) for p in wp], fill=(0, 185, 60), width=3)
    sx, sy = tp(ctx.smart_box)
    dr.rectangle([sx - 44, sy - 19, sx + 44, sy + 19], outline=(0, 180, 180), width=2)
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 19, y - 19, x + 19, y + 19], outline=(220, 0, 0), width=2)
    for p in ctx.raw.get("panels", []):
        x, y = tp(tuple(p["pt"]))
        dr.rectangle([x - 14, y - 11, x + 14, y + 11], outline=(0, 180, 220), width=2)
    for s in ctx.raw.get("sensors", []):
        x, y = tp(tuple(s["pt"]))
        dr.ellipse([x - 14, y - 14, x + 14, y + 14], outline=(220, 40, 40), width=2)
    for c in ctx.raw.get("curtains", []):
        x, y = tp(tuple(c["pt"]))
        dr.rectangle([x - 25, y - 4, x + 25, y + 4], outline=(200, 50, 180), width=2)
    im.save(ctx.out_qa_dir / "preview_P003.png")

    # P004
    im, dr = _base(plan_segs)
    dr.line([tp(p) for p in r["p4_bvr4"]], fill=(220, 0, 0), width=3)
    for _, fd in r["p4_feeders"]:
        dr.line([tp(p) for p in fd], fill=(245, 130, 0), width=3)
    qx, qy = tp(ctx.power_box)
    dr.rectangle([qx - 13, qy - 29, qx + 13, qy + 29], outline=(220, 0, 220), width=2)
    sx, sy = tp(ctx.smart_box)
    dr.rectangle([sx - 44, sy - 19, sx + 44, sy + 19], outline=(0, 180, 180), width=2)
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 19, y - 19, x + 19, y + 19], outline=(220, 0, 0), width=2)
    im.save(ctx.out_qa_dir / "preview_P004.png")

    # P005
    im, dr = _base(ceil_segs)
    for _, op, bp in r["p5_pairs"]:
        dr.line([tp(p) for p in op], fill=(245, 120, 0), width=3)
        dr.line([tp(p) for p in bp], fill=(30, 60, 220), width=2)
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 19, y - 19, x + 19, y + 19], outline=(220, 0, 0), width=2)
    im.save(ctx.out_qa_dir / "preview_P005.png")

    # P006
    im, dr = _base(ceil_segs)
    for st in ctx.raw.get("leds_ceiling", []):
        if st.get("kind") == "RECT":
            p1, p2 = tp(tuple(st["p1"])), tp(tuple(st["p2"]))
            dr.rectangle([min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1])], outline=(230, 0, 0), width=2)
        else:
            dr.line([tp(tuple(st["p1"])), tp(tuple(st["p2"]))], fill=(230, 0, 0), width=2)
    for _, dot_pt, lp in r["p6_loops"]:
        dr.line([tp(p) for p in lp], fill=(0, 130, 240), width=2)
        dx, dy = tp(dot_pt)
        dr.ellipse([dx - 5, dy - 5, dx + 5, dy + 5], fill=(0, 130, 240))
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 19, y - 19, x + 19, y + 19], outline=(220, 0, 0), width=2)
    im.save(ctx.out_qa_dir / "preview_P006.png")
    print(f"Saved offline route previews -> {ctx.out_qa_dir}/preview_P003..P006.png")


def draw_p002_standard(b: ScxDrawingBuilder, ox: float, ctx: ScxProjectContext) -> None:
    """Draw 沈晨笑标准版 v3.0 KNX System Diagram (P002) with unified DALI cw=18.0, 4-wire curtains & 0.00mm flush joints."""
    W_MAIN, W_WIRE = 22.0, 18.0
    sys_cfg = ctx.raw.get("system_diagram", {})
    n_k = len(ctx.ac_hatches)
    k_range = f"K1-K{n_k}" if n_k > 1 else "K1"
    n_s75 = len(ctx.raw.get("spots_75", []))
    n_s55 = len(ctx.raw.get("spots_55", []))
    n_gr = len(ctx.raw.get("grilles", []))
    n_p4 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) <= 4)
    n_p8 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) > 4)
    n_sen = len(ctx.raw.get("sensors", []))
    n_open = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind", "open") == "open")
    n_roll = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind") == "roller")
    n_c_drv = int(sys_cfg.get("ceiling_led_drivers", max(1, len(ctx.raw.get("leds_ceiling", [])))))
    n_w_drv = int(sys_cfg.get("wood_led_drivers", max(1, len(ctx.raw.get("leds_wood", [])))))
    n_dr = int(sys_cfg.get("dr_relay_count", max(1, len(ctx.raw.get("chandeliers", [])))))

    # Strong Power Box -> 2P Leakage Breaker -> Main Switch (exact AutoCAD-measured 0.00mm flush!)
    b.place_block("SCX_POWER_BOX", ox + 2950.0, 16650.0, sx=5.0, layer="SCX-设备-智能点位")
    b.place_block("SCX_MOD_2P_VIGI", ox + 2750.0, 11350.0, sx=20.4, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 1220.0, 11350.0, "照明\\P单片漏保", height=220.0, attach=5, color=7, bold=True)
    b.place_block("SCX_MOD_BREAKER_MAIN", ox + 5550.0, 13700.0, sx=1.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 6420.0, 13700.0, "照明总开", height=205.0, attach=4, color=7)

    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 15994.0), (ox + 2450.0, 12267.0)], color=5, const_width=24.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 15994.0), (ox + 3050.0, 12267.0)], color=1, const_width=24.0)
    b.add_mtext("SCX-图例与文字", ox + 2280.0, 14350.0, "BVR 1*4 零线", height=185.0, attach=6, color=5)
    b.add_mtext("SCX-图例与文字", ox + 3200.0, 14350.0, "BVR 1*4 火线", height=185.0, attach=4, color=1)

    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 10433.0), (ox + 2450.0, 9150.0), (ox + 4450.0, 9150.0), (ox + 4450.0, 15600.0), (ox + 5350.0, 15600.0), (ox + 5350.0, 14627.0)], color=5, const_width=W_MAIN)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 10433.0), (ox + 3050.0, 9600.0), (ox + 4850.0, 9600.0), (ox + 4850.0, 15250.0), (ox + 5750.0, 15250.0), (ox + 5750.0, 14627.0)], color=1, const_width=W_MAIN)

    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 15600.0), (ox + 11500.0, 15600.0), (ox + 11500.0, 14100.0), (ox + 13185.0, 14100.0)], color=5, const_width=W_MAIN)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 15250.0), (ox + 11100.0, 15250.0), (ox + 11100.0, 13750.0), (ox + 13185.0, 13750.0)], color=1, const_width=W_MAIN)
    b.add_mtext("SCX-图例与文字", ox + 8450.0, 15920.0, "BV 1*2.5平方 零线", height=190.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 8450.0, 14920.0, "BV 1*2.5平方 火线", height=190.0, attach=5, color=1)

    b.place_block("SCX_AC_HATCH", ox + 13550.0, 13920.0, sx=1.85, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 13550.0, 12850.0, f"空调检修口({k_range})", height=165.0, attach=2, color=1)

    # Box 1: DALI-2 Luminaires
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 12800.0), (ox + 22950.0, 12800.0), (ox + 22950.0, 16250.0), (ox + 15700.0, 16250.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 15980.0, f"DALI-2 双色温调光（射灯{n_s75+n_s55} / 格栅{n_gr} / 吊顶灯带{n_c_drv}驱）", height=175.0, attach=1, color=3, bold=True)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13915.0, 14100.0), (ox + 22014.0, 14100.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13915.0, 13750.0), (ox + 22109.0, 13750.0)], color=1, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 14420.0, "BV 1*1.5 零", height=160.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 13450.0, "BV 1*1.5 火", height=160.0, attach=5, color=1)
    b.add_lwpoly("SCX-图例与文字", [(ox + 9850.0, 6250.0), (ox + 9850.0, 13200.0), (ox + 22204.0, 13200.0)], color=7, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 9450.0, 11400.0, "DALI总线1\\PRVVP 2*0.75屏蔽线", height=180.0, attach=6, color=170)

    cy1, r_cir = 14880.0, 340.0
    y_ch95 = cy1 - math.sqrt(r_cir**2 - 95.0**2)
    for fx, lbl in [(16750.0, f"75射灯\\P({n_s75}只)"), (18550.0, f"55射灯\\P({n_s55}只)"), (20350.0, f"格栅灯\\P({n_gr}只)"), (22100.0, f"吊顶灯带\\P({n_c_drv}驱)")]:
        b.add_circle("SCX-图例与文字", ox + fx, cy1, r_cir, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, cy1, lbl, height=130.0, attach=5, color=1)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx - 95.0, y_ch95), (ox + fx - 95.0, 14100.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx, cy1 - r_cir), (ox + fx, 13750.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx + 95.0, y_ch95), (ox + fx + 95.0, 13200.0)], color=7, const_width=W_WIRE)

    # Box 2: Woodwork LED + DR Switching Relay
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 8850.0), (ox + 22950.0, 8850.0), (ox + 22950.0, 12150.0), (ox + 15700.0, 12150.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 11880.0, f"木作柜体调光灯带（驱动×{n_w_drv}）& 雷特DR开闭模块（×{n_dr}）", height=175.0, attach=1, color=3, bold=True)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11800.0, 6250.0), (ox + 11800.0, 9350.0), (ox + 21869.0, 9350.0)], color=7, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 12050.0, 8950.0, "DALI总线2\\PRVVP 2*0.75屏蔽线", height=175.0, attach=1, color=170)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11500.0, 14100.0), (ox + 11500.0, 10150.0), (ox + 21669.0, 10150.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11100.0, 13750.0), (ox + 11100.0, 9850.0), (ox + 21759.0, 9850.0)], color=1, const_width=W_WIRE)
    cy2 = 10950.0
    y_ch90 = cy2 - math.sqrt(r_cir**2 - 90.0**2)
    for fx, lbl in [(17100.0, f"木作灯带\\P({n_w_drv}只驱)"), (19400.0, "普通吊灯\\P(DR开闭)")]:
        b.add_circle("SCX-图例与文字", ox + fx, cy2, r_cir, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, cy2, lbl, height=130.0, attach=5, color=1)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx - 90.0, y_ch90), (ox + fx - 90.0, 10150.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx, cy2 - r_cir), (ox + fx, 9850.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx + 90.0, y_ch90), (ox + fx + 90.0, 9350.0)], color=7, const_width=W_WIRE)
    b.place_block("SCX_MOD_DR_RELAY", ox + 21750.0, 10850.0, sx=16.0, layer="SCX-设备-智能点位")
    b.add_lwpoly("SCX-图例与文字", [(ox + 21660.0, 10410.0), (ox + 21660.0, 10150.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 21750.0, 10410.0), (ox + 21750.0, 9850.0)], color=1, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 21860.0, 10410.0), (ox + 21860.0, 9350.0)], color=7, const_width=W_WIRE)

    # Bottom-left Green Box: Smart Cabinet Modules
    b.add_lwpoly("SCX-图例与文字", [(ox + 4950.0, 4650.0), (ox + 14950.0, 4650.0), (ox + 14950.0, 6750.0), (ox + 4950.0, 6750.0)], closed=True, color=3, const_width=W_WIRE)
    mods = sys_cfg.get("cabinet_modules_p002", [
        "KNX电源\\PHDL M/P960.1",
        "辅助电源24V\\PHDR-100-24N",
        "DALI模块1\\PHDL M/DALI.1.03C",
        "DALI模块2\\PHDL M/DALI.1.03C",
        "KNX融合网关\\PYcznwl AI",
    ])
    m_xs = [5950.0, 7850.0, 9800.0, 11750.0, 13750.0]
    for mx, mlbl in zip(m_xs, mods):
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 780.0, 4920.0), (ox + mx + 780.0, 4920.0), (ox + mx + 780.0, 6250.0), (ox + mx - 780.0, 6250.0)], closed=True, color=3, const_width=14.0)
        b.add_mtext("SCX-图例与文字", ox + mx, 5600.0, mlbl, height=150.0, attach=5, color=7, bold=True)

    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 12773.0), (ox + 5350.0, 7200.0), (ox + 13559.0, 7200.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 12773.0), (ox + 5750.0, 6950.0), (ox + 13959.0, 6950.0)], color=1, const_width=W_WIRE)
    for mx in m_xs:
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 200.0, 7200.0), (ox + mx - 200.0, 6250.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mx + 200.0, 6950.0), (ox + mx + 200.0, 6250.0)], color=1, const_width=W_WIRE)

    b.add_lwpoly("SCX-图例与文字", [(ox + 5850.0, 4920.0), (ox + 5850.0, 4150.0), (ox + 21389.0, 4150.0)], color=1, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 6050.0, 4920.0), (ox + 6050.0, 3950.0), (ox + 21529.0, 3950.0)], color=7, const_width=W_WIRE)
    for mx in (9750.0, 11700.0, 13650.0):
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 80.0, 4920.0), (ox + mx - 80.0, 4150.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mx + 80.0, 4920.0), (ox + mx + 80.0, 3950.0)], color=7, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 7850.0, 4920.0), (ox + 7850.0, 3550.0), (ox + 13350.0, 3550.0), (ox + 13350.0, 4920.0)], color=2, const_width=16.0)
    b.add_mtext("SCX-图例与文字", ox + 9800.0, 3300.0, "24V辅助供电 + EIB四芯屏蔽总线", height=175.0, attach=2, color=100)

    # Merged Lower-Right Green Box: Panels, Sensors, 4-Wire Curtain Motors
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 920.0), (ox + 22950.0, 920.0), (ox + 22950.0, 8250.0), (ox + 15700.0, 8250.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 7950.0, "KNX 智能面板 / 人体存在传感器 / 智能窗帘电机", height=180.0, attach=1, color=3, bold=True)
    for blk, dx, dy, sc, lbl, y_bot in [
        ("SCX_KNX_PANEL", 16850.0, 6150.0, 4.6, f"4键面板×{n_p4}", 5874.0),
        ("SCX_KNX_PANEL_8", 19150.0, 6150.0, 4.2, f"8键面板×{n_p8}", 5898.0),
        ("SCX_PRESENCE_SENSOR", 21450.0, 6150.0, 2.2, f"人在传感器×{n_sen}", 5829.0),
    ]:
        b.place_block(blk, ox + dx, dy, sx=sc, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox + dx, 7050.0, lbl, height=160.0, attach=2, color=7)
        b.add_lwpoly("SCX-图例与文字", [(ox + dx - 70.0, y_bot), (ox + dx - 70.0, 4150.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + dx + 70.0, y_bot), (ox + dx + 70.0, 3950.0)], color=7, const_width=W_WIRE)

    open_cx, roll_cx, mot_y = 17250.0, 21150.0, 2900.0
    b.place_block("SCX_OPEN_CURTAIN_MOTOR", ox + open_cx, mot_y, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + open_cx, 1680.0, f"开合帘电机×{n_open}", height=160.0, attach=2, color=7)
    b.place_block("SCX_ROLLER_MOTOR", ox + roll_cx, mot_y, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + roll_cx, 1680.0, f"卷帘电机×{n_roll}", height=160.0, attach=2, color=7)
    b.add_mtext("SCX-图例与文字", ox + 19325.0, 1220.0, "KNX 智能窗帘电机（EIB总线直控 + 预留220V电源）", height=175.0, attach=5, color=3, bold=True)

    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 9150.0), (ox + 2450.0, 1850.0), (ox + roll_cx - 101.0, 1850.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 9600.0), (ox + 3050.0, 2050.0), (ox + roll_cx + 119.0, 2050.0)], color=1, const_width=W_WIRE)
    for mcx in (open_cx, roll_cx):
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx - 110.0, 3950.0), (ox + mcx - 110.0, mot_y + 57.0)], color=7, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx + 110.0, 4150.0), (ox + mcx + 110.0, mot_y + 57.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx - 110.0, 1850.0), (ox + mcx - 110.0, mot_y - 57.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx + 110.0, 2050.0), (ox + mcx + 110.0, mot_y - 57.0)], color=1, const_width=W_WIRE)


def main() -> None:
    ap = argparse.ArgumentParser(description="Rigvon 沈晨笑标准版 v3.0 Generic Config-Driven CAD Builder")
    ap.add_argument("--spec", type=Path, required=True, help="Path to project_spec.json")
    ap.add_argument("--preview-only", action="store_true", help="1-second offline PIL previews + 3-gate QA only")
    ap.add_argument("--force", action="store_true", help="Allow CAD build even if QA gates report warnings")
    args = ap.parse_args()

    ctx = ScxProjectContext(args.spec)
    print(f"=== Rigvon SCX v3.0 Runner: {ctx.project_name} ({len(ctx.sheets)} sheets) ===")
    routes = compute_all_routes(ctx)
    n_cross, n_ov, n_gap = run_three_qa_gates(ctx, routes)
    render_previews(ctx, routes)

    if args.preview_only:
        if n_cross or n_ov or n_gap:
            print(f"WARNING: QA Gates NOT clean (cross={n_cross}, overlap={n_ov}, gap={n_gap}). Fix routes in project_spec.json before live CAD build!")
            sys.exit(2)
        print("ALL 3 QA GATES PASSED (0 / 0 / 0)! Ready for live AutoCAD build.")
        return

    if (n_cross or n_ov or n_gap) and not args.force:
        raise SystemExit(
            f"Refusing to run AutoCAD build while QA gates fail (cross={n_cross}, overlap={n_ov}, gap={n_gap}). "
            "Fix routes in project_spec.json first, or pass --force explicitly."
        )

    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    import server  # noqa: E402
    from cad_engine import RigvonCadSession  # noqa: E402

    work_name = f"_{ctx.raw['project'].get('slug', 'scx')[:18]}_work.dwg"
    if server._running():
        for nm in (work_name, ctx.out_dwg.name):
            try:
                if nm in server.autocad_drawings():
                    server.autocad_switch_drawing(nm)
                    time.sleep(0.3)
                    server.run_lisp('(command "_.CLOSE" "_Y")', timeout=12)
                    time.sleep(0.5)
            except Exception:
                pass

    sess = RigvonCadSession(work_name=work_name, keep_focus=True)
    sess.work_dwg.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, sess.work_dwg)
    os.chmod(sess.work_dwg, 0o644)
    print("1. Opened 39-block master template:", server.autocad_target(str(sess.work_dwg)))

    stage_lin = STAGES / "rigvon_scx.lin"
    shutil.copy2(LIN_FILE, stage_lin)
    lin_s = str(stage_lin).replace("\\", "/")

    # Backup load custom blocks if older 24-block template is ever used
    cblk_lsp = STAGES / "scx_custom_v3.lsp"
    cblk_lsp.write_text('(setvar "CMDECHO" 0)\n(setvar "EXPERT" 5)\n' + build_all_custom_blocks_lisp() + '\n"ok"\n', encoding="utf-8")

    init_lisp = f"""
    (setvar "CMDECHO" 0)
    (setvar "OSMODE" 0)
    (setvar "ATTDIA" 0)
    (setvar "ATTREQ" 0)
    (setvar "EXPERT" 5)
    (setq _ss_w (ssget "_X" '((410 . "Model")))) (if _ss_w (command "_.ERASE" _ss_w ""))
    (foreach _st '("Standard" "cable_text" "CHN" "111" "_TEL_DIM" "思源黑体" "黑体" "宋体" "Arial")
      (if (tblsearch "STYLE" _st)
        (progn
          (setq _se (entget (tblobjname "STYLE" _st)))
          (setq _se (subst (cons 3 "Arial Unicode MS") (assoc 3 _se) _se))
          (if (assoc 4 _se) (setq _se (subst (cons 4 "") (assoc 4 _se) _se)))
          (entmod _se))))
    (foreach _lt '("CAT6_LINE" "BVR2X4_LINE" "BV2X1.5_LINE" "RVV2X1.5_LINE" "KNX_LINE" "LED_LINE" "EIB" "RVVSP2X1_5_LONG")
      (command "_.-LINETYPE" "_L" _lt "{lin_s}" ""))
    (if (not (tblsearch "BLOCK" "SCX_LED_START_DOT")) (load "{str(cblk_lsp).replace(chr(92), '/')}"))
    (if (tblsearch "LAYER" "SCX-底图-灰阶") (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" ""))
    (setvar "LWDEFAULT" 9)
    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    (strcat "init_ok|METALMODE=" (itoa (getvar "METALMODE")))
    """
    print("2. Initialized environment:", server.run_lisp(init_lisp, timeout=120))

    # Build architectural base blocks with guaranteed 0.05mm grey / 0.09mm color lineweights
    bases_cfg = ctx.raw.get("bases", {})
    built_bases: dict[str, str] = {}
    for bkey, blk_name, lw, c1, c2 in [
        ("plan", "SCX_BASE_PLAN_GREY", 5, 8, 252),
        ("ceil", "SCX_BASE_CEIL_GREY", 5, 8, 252),
        ("ceil_color", "SCX_BASE_CEIL_COLOR", 9, 251, 40),
    ]:
        cfg = bases_cfg.get(bkey) or (bases_cfg.get("ceil") if bkey == "ceil_color" else None)
        if not cfg:
            continue
        src_lsp = ctx._res_path(cfg.get("color_lsp" if bkey == "ceil_color" else "grey_lsp"))
        if not src_lsp.exists():
            continue
        norm_lsp = STAGES / f"_runner_{bkey}.lsp"
        _ensure_thin_base_lsp(src_lsp, norm_lsp, col_solid=c1, col_dashed=c2, lw_code=lw)
        orig_c = tuple(map(float, cfg.get("orig_center", [0.0, 0.0])))
        n_ent = sess.build_base_block_from_lsp(blk_name, norm_lsp, orig_c)
        built_bases[bkey] = blk_name
        print(f"   Base block {blk_name}: {n_ent} entities")

    b = ScxDrawingBuilder(sess)

    def _place_base(ox: float, bkey: str, show_rooms: bool = False) -> None:
        blk = built_bases.get(bkey) or built_bases.get("plan")
        if blk:
            b.place_block(blk, ox + ctx.plan_cx, ctx.plan_cy, sx=ctx.plan_s, layer="SCX-底图-灰阶")
        if show_rooms:
            for rl in ctx.raw.get("room_labels", []):
                b.add_mtext("SCX-图例与文字", *ctx.pt(ox, float(rl["pt"][0]), float(rl["pt"][1])), rl["text"], height=195.0, attach=5, color=8)

    n_k = len(ctx.ac_hatches)
    k_range = f"K1-K{n_k}" if n_k > 1 else "K1"
    n_p4 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) <= 4)
    n_p8 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) > 4)
    n_open = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind", "open") == "open")
    n_roll = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind") == "roller")

    for idx, (sno, title) in enumerate(ctx.sheets):
        ox = idx * SHEET_PITCH_X
        if sno == "P000":
            b.draw_cover_sheet(ox, 0.0, ctx.project_name, ctx.designer, ctx.reviewer, ctx.cover_date, ctx.phone)
        elif sno == "P001":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            cab = ctx.raw.get("cabinet", {})
            b.place_block("SCX_CABINET_3ROW", ox + 12632.4, 9173.0, sx=21.083916, layer="SCX-设备-智能点位")
            b.add_mtext("SCX-图例与文字", ox + 12632.4, 17350.0, cab.get("title", "智能机柜：三排54位DIN导轨箱"), height=260.0, attach=5, color=7, bold=True)
            row1 = cab.get("row1", [
                {"block": "SCX_MOD_2P_VIGI", "label": "照明单片漏保"},
                {"block": "SCX_MOD_MEANWELL_24V", "label": "24V辅助电源\\PHDR-100-24N"},
                {"block": "SCX_MOD_HDL_KNX_PSU", "label": "KNX电源模块\\PHDL M/P960.1"},
                {"block": "SCX_MOD_HDL_DALI", "label": "DALI调光模块1\\PHDL M/DALI.1.03C"},
                {"block": "SCX_MOD_HDL_DALI", "label": "DALI调光模块2\\PHDL M/DALI.1.03C"},
                {"block": "SCX_MOD_YCZNWL_GW", "label": "KNX融合网关\\PYcznwl AI"},
            ])
            for i_m, m in enumerate(row1):
                mx = 8828.0 + i_m * 1525.0
                b.place_block(m["block"], ox + mx, 12328.4, sx=21.083916, layer="SCX-设备-智能点位")
                b.add_mtext("SCX-图例与文字", ox + mx, 11178.4, m["label"], height=118.0, attach=2, color=1, bold=True)
            row2 = cab.get("row2", [{"block": "SCX_MOD_DR_RELAY", "label": "开闭模块1\\P雷特 DR"}])
            for i_m, m in enumerate(row2):
                mx = 9150.0 + i_m * 1400.0
                b.place_block(m["block"], ox + mx, 8741.4, sx=21.083916, layer="SCX-设备-智能点位")
                b.add_mtext("SCX-图例与文字", ox + mx, 7941.4, m["label"], height=118.0, attach=2, color=1, bold=True)
            if cab.get("note"):
                b.add_mtext("SCX-图例与文字", ox + 12632.4, 1250.0, cab["note"], height=190.0, attach=5, color=7)
        elif sno == "P002":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            draw_p002_standard(b, ox, ctx)
        elif sno == "P003":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            leg3 = [
                {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 15950.0, "label": "智能机箱（预留网线）"},
            ]
            if ctx.weak_box:
                leg3.append({"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "y": 14600.0, "label": "弱电箱（引CAT6入机箱）"})
            leg3.append({"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 13200.0, "label": f"空调检修口（{k_range}）"})
            if n_p4:
                leg3.append({"kind": "block", "block": "SCX_KNX_PANEL", "scale": 3.80, "y": 11800.0, "label": f"KNX 4键智能面板（{n_p4}块）"})
            if n_p8:
                leg3.append({"kind": "block", "block": "SCX_KNX_PANEL_8", "scale": 3.60, "y": 10400.0, "label": f"KNX 8键智能面板（{n_p8}块）"})
            if n_open:
                leg3.append({"kind": "block", "block": "SCX_OPEN_CURTAIN_MOTOR", "scale": 2.00, "y": 9000.0, "label": f"开合帘电机（{n_open}台）"})
            if n_roll:
                leg3.append({"kind": "block", "block": "SCX_ROLLER_MOTOR", "scale": 2.00, "y": 7650.0, "label": f"卷帘电机（{n_roll}台）"})
            if ctx.raw.get("sensors"):
                leg3.append({"kind": "block", "block": "SCX_PRESENCE_SENSOR", "scale": 1.45, "y": 6250.0, "label": f"人在传感器（{len(ctx.raw['sensors'])}只）", "color": 252})
            leg3.extend([
                {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.20, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4650.0, "label": "Dali通讯线 RVVP 2*0.75"},
                {"kind": "wire", "layer": "SCX-布线-KNX通讯线", "color": 100, "ltype": "KNX_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3450.0, "label": "KNX通讯线 EIB四芯屏蔽"},
            ])
            if ctx.weak_box:
                leg3.append({"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 150, "ltype": "CAT6_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2250.0, "label": "六类网线 CAT6"})
            b.draw_left_legend(ox, 0.0, leg3, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
            for wp in routes["p3_cat6"]:
                b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, wp), color=150, ltype="CAT6_LINE", ltscale=1.6, const_width=20.0)
            for _, wp in routes["p3_dali"]:
                b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, wp), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.20, const_width=20.0)
            for _, wp in routes["p3_eib"]:
                b.add_lwpoly("SCX-布线-KNX通讯线", ctx.pts(ox, wp), color=100, ltype="KNX_LINE", ltscale=1.0, const_width=20.0)
            b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
            if ctx.weak_box:
                b.place_block("SCX_WEAK_BOX", *ctx.pt(ox, *ctx.weak_box), sx=0.88, rot=ctx.weak_rot, layer="SCX-设备-智能点位")
            for kpt in ctx.ac_hatches.values():
                b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
            for p in ctx.raw.get("panels", []):
                is_4k = int(p.get("keys", 8)) <= 4
                b.place_block("SCX_KNX_PANEL" if is_4k else "SCX_KNX_PANEL_8", *ctx.pt(ox, *p["pt"]), sx=2.05 if is_4k else 1.85, rot=float(p.get("rot", 0.0)), layer="SCX-设备-智能点位")
            for s in ctx.raw.get("sensors", []):
                sx_p, sy_p = ctx.pt(ox, *s["pt"])
                b.place_block("SCX_PRESENCE_SENSOR", sx_p, sy_p, sx=0.95, layer="SCX-设备-智能点位", color=252)
                b.add_mtext("SCX-图例与文字", sx_p, sy_p - 230.0, "人在传感器", height=115.0, attach=2, color=1)
            for c in ctx.raw.get("curtains", []):
                blk = "SCX_OPEN_CURTAIN_MOTOR" if c.get("kind", "open") == "open" else "SCX_ROLLER_MOTOR"
                b.place_block(blk, *ctx.pt(ox, *c["pt"]), sx=1.05, rot=float(c.get("rot", 0.0)), layer="SCX-设备-智能点位")
        elif sno == "P004":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            b.draw_left_legend(ox, 0.0, [
                {"kind": "block", "block": "SCX_POWER_BOX", "scale": 1.65, "y": 7250.0, "label": "强电箱（原建筑Q）"},
                {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 5850.0, "label": "智能机箱"},
                {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 4450.0, "label": f"空调检修口（{k_range}）"},
                {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 1, "ltype": "BVR2X4_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3100.0, "label": "照明主进线 BVR 2*4"},
                {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 30, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1950.0, "label": "照明电源零火线 BV 2*2.5"},
            ], icon_cx=1450.0, text_x=2200.0, text_h=210.0)
            b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, routes["p4_bvr4"]), color=1, ltype="BVR2X4_LINE", ltscale=1.6, const_width=22.0)
            for _, fd in routes["p4_feeders"]:
                b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, fd), color=30, ltype="Continuous", const_width=20.0)
            b.place_block("SCX_POWER_BOX", *ctx.pt(ox, *ctx.power_box), sx=0.95, rot=ctx.power_rot, layer="SCX-设备-智能点位")
            b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
            for kpt in ctx.ac_hatches.values():
                b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
        elif sno == "P005":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "ceil", show_rooms=False)
            leg5 = [{"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 8250.0, "label": f"空调检修口（{k_range}）"}]
            if ctx.raw.get("spots_75"):
                leg5.append({"kind": "block", "block": "SCX_SPOT_75", "scale": 2.40, "y": 6900.0, "label": f"75射灯（{len(ctx.raw['spots_75'])}只）"})
            if ctx.raw.get("spots_55"):
                leg5.append({"kind": "block", "block": "SCX_SPOT_55", "scale": 2.60, "y": 5600.0, "label": f"55射灯（{len(ctx.raw['spots_55'])}只）"})
            if ctx.raw.get("grilles"):
                leg5.append({"kind": "block", "block": "SCX_MAG_GRILLE", "scale": 1.25, "rot": math.pi / 2, "y": 4300.0, "label": f"磁吸格栅灯（{len(ctx.raw['grilles'])}只）"})
            leg5.extend([
                {"kind": "wire", "layer": "SCX-布线-照明电源1.5", "color": 30, "ltype": "BV2X1.5_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2900.0, "label": "照明电源零火线 BV 2*1.5"},
                {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.10, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1700.0, "label": "Dali通讯线 RVVP 2*0.75"},
            ])
            b.draw_left_legend(ox, 0.0, leg5, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
            for _, op, bp in routes["p5_pairs"]:
                b.add_lwpoly("SCX-布线-照明电源1.5", ctx.pts(ox, op), color=30, ltype="BV2X1.5_LINE", ltscale=1.00, const_width=20.0)
                b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, bp), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.10, const_width=20.0)
            for kpt in ctx.ac_hatches.values():
                b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
            for sp in ctx.raw.get("spots_75", []):
                b.place_block("SCX_SPOT_75", *ctx.pt(ox, *sp), sx=1.0, layer="SCX-设备-智能点位")
            for sp in ctx.raw.get("spots_55", []):
                b.place_block("SCX_SPOT_55", *ctx.pt(ox, *sp), sx=1.0, layer="SCX-设备-智能点位")
            for g in ctx.raw.get("grilles", []):
                b.place_block("SCX_MAG_GRILLE", *ctx.pt(ox, *g["pt"]), sx=1.0, rot=float(g.get("rot", 0.0)), layer="SCX-设备-智能点位")
        elif sno == "P006":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "ceil", show_rooms=False)
            leg6 = [{"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 5850.0, "label": f"空调检修口（{k_range} 驱动位）"}]
            if ctx.raw.get("chandeliers"):
                leg6.append({"kind": "block", "block": "SCX_CHANDELIER", "scale": 1.05, "y": 4450.0, "label": f"普通吊灯（{len(ctx.raw['chandeliers'])}盏，DR开闭）"})
            leg6.extend([
                {"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3100.0, "label": "高位/中位/低位灯带 LED"},
                {"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 140, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1900.0, "label": "灯带/吊灯回路线 RVV 3*0.75"},
            ])
            b.draw_left_legend(ox, 0.0, leg6, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
            for _, dot_pt, lp in routes["p6_loops"]:
                b.add_lwpoly("SCX-布线-灯带回路线", ctx.pts(ox, lp), color=140, ltype="Continuous", const_width=20.0)
                b.place_block("SCX_LED_START_DOT", *ctx.pt(ox, *dot_pt), sx=1.0, layer="SCX-设备-智能点位", color=140)
            for st in ctx.raw.get("leds_ceiling", []):
                p1, p2 = st["p1"], st["p2"]
                if st.get("kind") == "RECT":
                    c1, c2, c3, c4 = ctx.pt(ox, p1[0], p1[1]), ctx.pt(ox, p2[0], p1[1]), ctx.pt(ox, p2[0], p2[1]), ctx.pt(ox, p1[0], p2[1])
                    b.add_lwpoly("SCX-灯带-吊顶与木作", [c1, c2, c3, c4], closed=True, color=1, ltype="LED_LINE", ltscale=1.2, const_width=0.0)
                else:
                    q1, q2 = ctx.pt(ox, *p1), ctx.pt(ox, *p2)
                    b.add_line("SCX-灯带-吊顶与木作", q1[0], q1[1], q2[0], q2[1], color=1, ltype="LED_LINE", ltscale=1.2)
            for ch in ctx.raw.get("chandeliers", []):
                b.place_block("SCX_CHANDELIER", *ctx.pt(ox, *ch), sx=1.0, layer="SCX-设备-智能点位")
            for kpt in ctx.ac_hatches.values():
                b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
        elif sno == "P007":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            b.draw_left_legend(ox, 0.0, [
                {"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3550.0, "label": "木作柜体灯带 LED"},
            ], icon_cx=1450.0, text_x=2200.0, text_h=210.0)
            b.add_mtext("SCX-图例与文字", ox + 880.0, 2550.0, "注：木作灯带预留220V照明电源及Dali信号线", height=195.0, width=5400.0, attach=1, color=7)
            for st in ctx.raw.get("leds_wood", []):
                q1, q2 = ctx.pt(ox, *st["p1"]), ctx.pt(ox, *st["p2"])
                b.add_line("SCX-灯带-吊顶与木作", q1[0], q1[1], q2[0], q2[1], color=1, ltype="LED_LINE", ltscale=1.1)
        elif sno == "P008":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "ceil_color", show_rooms=False)
            leg8 = []
            y_cur = 5850.0
            for arr, blk, sc, lbl in [
                (ctx.raw.get("spots_75", []), "SCX_SPOT_75", 2.40, "75射灯"),
                (ctx.raw.get("spots_55", []), "SCX_SPOT_55", 2.60, "55射灯"),
                (ctx.raw.get("grilles", []), "SCX_MAG_GRILLE", 1.25, "磁吸格栅灯"),
                (ctx.raw.get("chandeliers", []), "SCX_CHANDELIER", 1.05, "吊灯"),
            ]:
                if arr:
                    item = {"kind": "block", "block": blk, "scale": sc, "y": y_cur, "label": f"{lbl}（{len(arr)}只）"}
                    if blk == "SCX_MAG_GRILLE":
                        item["rot"] = math.pi / 2
                    leg8.append(item)
                    y_cur -= 1200.0
            b.draw_left_legend(ox, 0.0, leg8, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
            for sp in ctx.raw.get("spots_75", []):
                b.place_block("SCX_SPOT_75", *ctx.pt(ox, *sp), sx=1.05, layer="SCX-设备-智能点位")
            for sp in ctx.raw.get("spots_55", []):
                b.place_block("SCX_SPOT_55", *ctx.pt(ox, *sp), sx=1.05, layer="SCX-设备-智能点位")
            for g in ctx.raw.get("grilles", []):
                b.place_block("SCX_MAG_GRILLE", *ctx.pt(ox, *g["pt"]), sx=1.05, rot=float(g.get("rot", 0.0)), layer="SCX-设备-智能点位")
            for ch in ctx.raw.get("chandeliers", []):
                b.place_block("SCX_CHANDELIER", *ctx.pt(ox, *ch), sx=1.05, layer="SCX-设备-智能点位")
        elif sno == "P009":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            for sk in ctx.raw.get("sockets", []):
                blk = sk.get("block", "SCX_SOCKET_STD")
                b.place_block(blk, *ctx.pt(ox, *sk["pt"]), sx=float(sk.get("scale", 22.0)), rot=float(sk.get("rot", 0.0)), layer="SCX-设备-智能点位")
                if sk.get("label"):
                    px, py = ctx.pt(ox, *sk["pt"])
                    b.add_mtext("SCX-图例与文字", px, py - 210.0, sk["label"], height=110.0, attach=2, color=1)

    print(f"3. Flushing {len(sess._forms)} native CAD entities into {work_name}...")
    created = sess.flush(chunk_size=180, regen=True)
    print(f"   Created {created}/{len(sess._forms)} entities cleanly!")
    server.run_lisp('(command "_.ZOOM" "_E") "zoom_ok"', timeout=60)

    pdf_jobs = []
    for idx, (sno, _) in enumerate(ctx.sheets):
        ox = idx * SHEET_PITCH_X
        w = 27131.65 if sno == "P000" else SHEET_W
        h = 19185.95 if sno == "P000" else SHEET_H
        pdf_jobs.append((ctx.out_pdf_dir / f"{sno}.pdf", (ox, 0.0, ox + w, h)))

    print("4. Saving editable DWG & batch-exporting all ISO A3 PDFs...")
    sess.save_and_export_batch(ctx.out_dwg, pdf_jobs, ctb="acad.ctb")

    merged = pymupdf.open()
    toc = []
    for idx, (sno, title) in enumerate(ctx.sheets, start=1):
        sp = ctx.out_pdf_dir / f"{sno}.pdf"
        if sp.exists():
            src = pymupdf.open(sp)
            merged.insert_pdf(src)
            src.close()
            toc.append([1, f"{sno} {title}", idx])
    merged.set_toc(toc)
    ctx.out_merged_pdf.unlink(missing_ok=True)
    merged.save(str(ctx.out_merged_pdf), deflate=True, garbage=3)
    merged.close()
    print(f"5. Merged PDF -> {ctx.out_merged_pdf} ({ctx.out_merged_pdf.stat().st_size:,} bytes)")

    qa_pngs = render_qa_from_pdf_dir(ctx.out_pdf_dir, ctx.out_qa_dir, dpi=180)
    print(f"6. Auto-rendered {len(qa_pngs)} visual QA PNGs -> {ctx.out_qa_dir} (MANDATORY visual inspection before delivery!)")


if __name__ == "__main__":
    main()

"""Generic Config-Driven Production Runner for Rigvon 沈晨笑标准版 (v3.2).

THE SINGLE MANDATORY ENTRYPOINT for generating ANY new client smart-home construction drawing set
(P000..P008, + optional P009 Network & Security, + optional P009/P010 Sockets) on ANY Mac +
AutoCAD 2024/2025/2026 by ANY AI Agent (Antigravity / Codex / Claude Code / Doubao / Cursor).

v3.2 Production Hardening (incorporating real-world 60-spotlight field test findings #01..#15):
  - #01: Auto-fallback `orig_center` from `meta_json` + Live Gate 6 (`EXTMIN/EXTMAX`) drift check
  - #02: Multi-line staged `.lsp` `flush()` (3s for 1000+ entities, eliminates 44KB single-line hang)
  - #03/#05/#06/#07/#08: Non-uniform exact port-injected A* grid, zero-dogleg straightening,
    azimuth-sorted fanout, shortest-first multi-side P006/P007 loops, 180-deg self-overlap hard gate
  - #04: P008 crisp grey ceiling base (eliminates bright-yellow ACI 40 wall clash with yellow dims)
  - #09: P007 Wood LED full `K1..Kn` hatches + `SCX_LED_START_DOT` + sky-blue loops + QA
  - #11: P002 dynamically omits `4键面板×0` & 0-count curtain types
  - #12: P008 anti-cross-wall auto-dimensions + `<350mm` text staggering
  - #13: `--no-pdf` fast editable DWG-only flag
  - #14: `--keep-orig-icons` preserves designer's original icon blocks/boxes & overlays 5-gate wiring
  - #15: Dedicated 「网络与监控弱电布线图」 sheet (3-side balanced CAT6 + PoE/Wireless + red circles)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import shutil
import sys
import time
from collections import Counter, defaultdict, deque
from pathlib import Path

import tempfile
import unicodedata

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from scx_bases import fitted_scale, read_base_metadata, validate_bases
from scx_system import (
    DIN_SCALE,
    DIN_SCALE_4ROW,
    RAIL_Y,
    RAIL_Y_4,
    cabinet_layout,
    chandelier_control,
    cabinet_rows,
    cabinet_scale,
    hatch_label,
    resolve_system,
)
from scx_template import ALL_49_BLOCKS, BRANCH, TRUNK, read_catalog
from scx_dimension_qa import (
    COVE_MIN_Y, COVE_TIER_MM, JOIN_MM, VISUAL_MM, WALL_RETURN_MM,
    _closed_trays, _contains, _on_tray, confirmed_partitions, dimension_evidence, merge_colinear_walls, structural_corners, tray_datums, wall_caps,
)
from scx_auto_router import (  # noqa: E402
    auto_route_knx_hand_in_hand,
    route_decor_chains,
    auto_route_network_balanced,
    port_obstacles,
    auto_route_p005_lighting,
    auto_route_p006_loops,
    auto_route_star_planar,
    space_cable_text,
    OrthogonalGridRouter,
)
from scx_builder import (  # noqa: E402
    dimension_factor,
    DEFAULT_CONTACT,
    SHEET_H,
    SHEET_PITCH_X,
    SHEET_PITCH_Y,
    SHEET_W,
    ScxDrawingBuilder,
    _pt_dist_to_rect,
    _seg_intersects_rect,
    _unpack_box,
    compute_block_plan_box,
    find_ortho_crossings,
    find_terminal_doglegs,
    find_wire_device_overlaps,
    load_scx_blocks_meta,
    offset_ortho_polyline,
    route_edge_to_edge,
    simplify_ortho_polyline,
    trim_polyline_endpoints,
)
from scx_custom_symbols import (build_all_custom_blocks_lisp, build_villa_extension_blocks_lisp,
                                required_extensions, VILLA_EXTENSION_BLOCKS, VILLA_EXTENSION_BLOCKS_META)
from scx_validation import coverage_issues, wire_issues, endpoint_issues, panel_block_name, validate_spec, validated_sheets  # noqa: E402
from scx_template import atomic_write, digest, temporary_lisp

TPL_DWG = ROOT / "templates" / "rigvon_scx_standard.dwg"
LIN_FILE = ROOT / "templates" / "rigvon_scx.lin"
STAGES = Path.home() / ".acmcp" / "stages"

# Safe A3 canvas interior for floorplans (leaving left legend X<6500 & right titleblock X>23600 clear!)
SAFE_XMIN, SAFE_XMAX = 6600.0, 23200.0
SAFE_YMIN, SAFE_YMAX = 800.0, 18500.0
SAFE_CX, SAFE_CY = 14900.0, 9650.0


def _ensure_thin_base_lsp(src_lsp: Path, dst_lsp: Path, col_solid: int, col_dashed: int, lw_code: int) -> None:
    """Guarantee every entity in a base LSP uses SCX-底图-灰阶, thin LW (0.05mm=5), AND appends to `_base_ss`."""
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
    out: list[str] = ['(if (not _base_ss) (setq _base_ss (ssadd)))']
    for ln in txt.splitlines():
        s = ln.strip()
        if not s:
            continue
        s = s.replace("RIGVON-底图-平面+顶面（250）", "SCX-底图-灰阶")
        s = s.replace("(62 . 250)", f"(62 . {col_dashed})").replace("(62 . 40)", f"(62 . {col_dashed})").replace("(62 . 0)", f"(62 . {col_solid})")
        s = s.replace("(43 . 1.0)", "(43 . 0.0)")
        if '(100 . "AcDbEntity")' in s and "(370 ." not in s:
            s = s.replace('(100 . "AcDbEntity")', f'(100 . "AcDbEntity") (370 . {lw_code})', 1)
        if s.startswith("(entmake ") and "_base_ss" not in s:
            s = f"(if {s} (ssadd (entlast) _base_ss))"
        if s != out[0]:
            out.append(s)
    dst_lsp.write_text("\n".join(out) + "\n", encoding="utf-8")


def _pt_dist_to_seg(px: float, py: float, x1: float, y1: float, x2: float, y2: float) -> float:
    dx, dy = x2 - x1, y2 - y1
    l2 = dx * dx + dy * dy
    if l2 < 1e-6:
        return math.hypot(px - x1, py - y1)
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / l2))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy))


def _pt_dist_to_poly(px: float, py: float, pts: list[tuple[float, float]]) -> float:
    if not pts:
        return 1e9
    if len(pts) == 1:
        return math.hypot(px - pts[0][0], py - pts[0][1])
    return min(_pt_dist_to_seg(px, py, a[0], a[1], b[0], b[1]) for a, b in zip(pts, pts[1:]))


def _parse_chandelier(item) -> tuple[tuple[float, float], str | None]:
    """Accept either [x, y] or {'pt': [x, y], 'hatch': 'K4'} (#07)."""
    if isinstance(item, dict):
        return (float(item["pt"][0]), float(item["pt"][1])), item.get("hatch")
    return (float(item[0]), float(item[1])), None


def _output_directory(output, spec_dir):
    path = output if output.is_absolute() else spec_dir / output
    if any(p.is_symlink() for p in (path, *path.parents)):
        raise ValueError("B06: linked project output directory or parent")
    return path.resolve()


def _safe_project_file_stem(project_name: str, fallback: str = "rigvon_scx_project") -> str:
    """Format project name for canonical output filename: （项目名称）KNX智能施工图.{dwg|pdf}.
    Strips spaces (including spaces around '·') and replaces filesystem-illegal characters with '-'."""
    s = re.sub(r"\s+", "", unicodedata.normalize("NFC", str(project_name or "")).strip())
    s = re.sub(r"(KNX智能施工图)+(?:\.(?:pdf|dwg))?$", "", s, flags=re.I)
    s = re.sub(r'[\\/:*?"<>|]+', "-", s).strip("-._")
    return s or fallback


def _light_devices(raw):
    for key, block in (("spots_75", "SCX_SPOT_75"), ("spots_55", "SCX_SPOT_55"),
                       ("grilles", "SCX_MAG_GRILLE"), ("chandeliers", "SCX_CHANDELIER")):
        for i, item in enumerate(raw.get(key, [])):
            pt = _parse_chandelier(item)[0] if key == "chandeliers" else (
                item["pt"] if key == "grilles" else item)
            yield (key, i), block, tuple(map(float, pt)), float(item.get("rot", 0)) if key == "grilles" else 0.


def match_orig_lights(raw, evidence):
    """Consume each visible symbol once, globally nearest pair first."""
    pts = sorted(set(map(tuple, evidence)))
    pairs = sorted((d, key, p) for key, _, pt, _ in _light_devices(raw)
                   for p in pts if (d := math.dist(pt, p)) <= 130.)
    matched, used = {}, set()
    for _, key, p in pairs:
        if p not in used and key not in matched:
            matched[key] = p
            used.add(p)
    return matched


def _visible_lights(ctx):
    meta = ctx.base_info.get("ceil", {})
    if not ctx.keep_orig_lights or not meta.get("selection", {}).get("keep_orig_lights"):
        return []
    if meta.get("light_evidence_version") == 1:
        return [tuple(p) for p in meta.get("kept_light_pts", [])]
    # Older metadata included INSERTs even when no geometry was written.
    cfg = ctx.raw["bases"]["ceil"]
    if not cfg.get("grey_lsp") or not ctx._res_path(cfg["grey_lsp"]).is_file():
        return []
    cx, cy = meta["orig_center"]
    points = set()
    candidates = [tuple(p) for p in meta.get("kept_light_pts", [])]
    with ctx._res_path(cfg["grey_lsp"]).open(encoding="utf-8") as f:
        for line in f:
            if '(62 . 1)' not in line or not line.startswith("(if (entmake "):
                continue
            if '(0 . "LWPOLYLINE")' in line and '(70 . 1)' in line:
                from extract_orig_dwg import _closed_light_center
                vertices = re.findall(r"\(10 ([-.\d]+) ([-.\d]+)\)(?:\s+\(42 \. ([-.\d]+)\))?", line)
                point = _closed_light_center([(float(x), float(y)) for x, y, _ in vertices],
                                             [float(b or 0) for _, _, b in vertices])
                if point is None:
                    continue
                center = (point[0]-cx, point[1]-cy)
                # A decorative outline alone is not a lamp. Require a matching
                # extracted centre as well, collapsing nested outlines to one.
                closest = min(candidates, key=lambda p: math.dist(center, p), default=None)
                if closest is not None and math.dist(center, closest) <= .15:
                    points.add(closest)
                continue
            if '(0 . "CIRCLE")' not in line:
                continue
            match = re.search(r"\(10 ([-.\d]+) ([-.\d]+) 0.0\) \(40 \. ([.\d]+)\)", line)
            if match:
                x, y, radius = map(float, match.groups())
                if 10 <= radius <= 300:
                    points.add((round(x-cx, 1), round(y-cy, 1)))
    return sorted(points)


def _sheet_lights(ctx, role):
    for key, block, pt, rot in _light_devices(ctx.raw):
        if (role == "P005" and key[0] == "chandeliers") or (role == "P006" and key[0] != "chandeliers"):
            continue
        retained = None if role == "P006" and ctx.led_base != "ceil" else ctx.retained_lights.get(key)
        yield block, retained or pt, rot, retained is not None


def _draw_lights(ctx, b, ox, oy, role):
    for block, pt, rot, retained in _sheet_lights(ctx, role):
        if not retained:
            b.place_block(block, *ctx.pt(ox, *pt, oy=oy), sx=1.05 if role == "P008" else 1.,
                          rot=rot, layer="SCX-设备-智能点位", color=1 if ctx.keep_orig_lights else None)


class ScxProjectContext:
    """Parsed & validated project specification with auto-fit canvas & auto-computed exact block trim boxes."""

    def __init__(
        self,
        spec_path: Path,
        keep_orig_icons: bool = False,
        *,
        raw_override: dict | None = None,
        include_villa_blocks: bool = False,
        floor_id: str | None = None,
        floor_name: str | None = None,
        out_dir_override: Path | None = None,
        skip_mkdir: bool = False,
        select_sheets=None,
    ) -> None:
        self.spec_path = spec_path.resolve()
        self.spec_dir = self.spec_path.parent
        self.spec_hash = digest(self.spec_path)
        self.raw = raw_override if raw_override is not None else json.loads(self.spec_path.read_text(encoding="utf-8"))
        self.floor_id: str | None = floor_id
        self.floor_name: str | None = floor_name
        self.catalog = read_catalog(ROOT)
        self.linetypes = tuple(self.catalog["linetypes"])
        self.branch_linetype = BRANCH if BRANCH in self.linetypes else TRUNK
        self.extension_blocks = VILLA_EXTENSION_BLOCKS if include_villa_blocks else required_extensions(self.raw)
        self.meta = load_scx_blocks_meta(self.catalog)
        self.meta.update({name: dict(VILLA_EXTENSION_BLOCKS_META[name]) for name in self.extension_blocks})
        validate_spec(self.raw, self.meta)
        self.system = resolve_system(self.raw)
        if (floor_id is None and not any(m.role == "actuator" for m in self.system.slots)
                and any(chandelier_control(c) == "执行器开闭" for c in self.raw.get("chandeliers", []))):
            raise ValueError("P002: 吊灯指定执行器开闭，缺少执行器模块")
        for warning in self.system.warnings:
            print(f"[SYSTEM REVIEW] {warning}")

        proj = self.raw["project"]
        self.project_name: str = proj["name"]
        self.designer: str = proj.get("designer", "沈晨笑")
        self.reviewer: str = proj.get("reviewer", "徐月华")
        self.draw_date: str = proj.get("draw_date", time.strftime("%Y-%m-%d"))
        self.cover_date: str = proj.get("cover_date", self.draw_date.replace("-", "."))
        self.phone: str = proj.get("phone", DEFAULT_CONTACT)
        self.keep_orig_icons: bool = bool(keep_orig_icons or proj.get("keep_orig_icons", False))
        self.keep_orig_lights: bool = bool(proj.get("keep_orig_lights", False))
        self.wood_loops_enabled: bool = bool(proj.get("wood_loops", True))

        # Output paths (v3.3.3 canonical filename: （项目名称）KNX智能施工图.dwg / .pdf)
        out_cfg = self.raw.get("outputs", {})
        safe_slug = proj.get("slug", "rigvon_scx_project")
        self.file_stem = _safe_project_file_stem(self.project_name, fallback=safe_slug)
        # Keep the generic distribution default. Local source projects get separate archives.
        default = ROOT / "项目输出" / self.file_stem if (ROOT / "HANDOFF_STATE.md").exists() else "./outputs"
        output = out_dir_override if out_dir_override is not None else Path(out_cfg.get("dir", default))
        self.out_dir = _output_directory(output, self.spec_dir)
        self.owner = hashlib.sha256(json.dumps([self.project_name, safe_slug, str(self.spec_path)]).encode()).hexdigest()
        self.out_dwg = self.out_dir / f"{self.file_stem}KNX智能施工图.dwg"
        self.out_pdf_dir = self.out_dir / f"{safe_slug}_pdfs"
        self.out_qa_dir = self.out_dir / f"{safe_slug}_qa"

        # Sheets enabled: P000-P008 + optional Network & Security (P009) + optional Sockets (P009/P010) (#15)
        self.network_cfg: dict = self.raw.get("network") or {}
        has_net = bool(
            self.network_cfg.get("aps")
            or self.network_cfg.get("poe_cameras")
            or self.network_cfg.get("lan_ports")
            or self.network_cfg.get("wireless_cameras")
            or self.network_cfg.get("include_smart_box")
            or self.raw.get("routes", {}).get("p009_cat6")
        )
        self.network_cfg.setdefault("include_smart_box", bool(self.raw["hubs"].get("weak_box")))
        default_sheets: list[tuple[str, str]] = [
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
        next_no = 9
        self.net_sheet_no: str | None = None
        self.sock_sheet_no: str | None = None
        if has_net:
            self.net_sheet_no = f"P{next_no:03d}"
            default_sheets.append((self.net_sheet_no, "网络与监控弱电布线图"))
            next_no += 1
        if self.raw.get("sockets"):
            self.sock_sheet_no = f"P{next_no:03d}"
            default_sheets.append((self.sock_sheet_no, "插座布置图"))
        self.sheets = select_sheets(self) if select_sheets else validated_sheets(self.raw, default_sheets)
        self.led_base = "ceil_led" if (self.raw.get("bases", {}).get("ceil_led") or {}).get("grey_lsp") else "ceil"
        if any(page == "P001" for page, _ in self.sheets):
            cabinet_layout(self.system.inventory, self.meta, rows=cabinet_rows(self.raw.get("cabinet", {})))
        self.partial_sheets = len(self.sheets) < len(default_sheets)
        self.out_merged_pdf = self.out_dir / f"{self.file_stem}KNX智能施工图.pdf"

        # Hubs
        hubs = self.raw["hubs"]
        self.smart_box = tuple(map(float, hubs["smart_box"]["pt"]))
        self.smart_rot = float(hubs["smart_box"].get("rot", 0.0))
        self.smart_is_riser = hubs["smart_box"].get("is_riser") is True
        self.power_box = tuple(map(float, hubs["power_box"]["pt"]))
        self.power_rot = float(hubs["power_box"].get("rot", math.pi / 2.0))
        self.power_is_riser = hubs["power_box"].get("is_riser") is True
        self.weak_box = tuple(map(float, hubs["weak_box"]["pt"])) if hubs.get("weak_box") else None
        self.weak_rot = float(hubs["weak_box"].get("rot", math.pi / 2.0)) if hubs.get("weak_box") else 0.0
        self.weak_is_riser = (hubs.get("weak_box") or {}).get("is_riser") is True
        self.p004_feeder_cable = str(
            self.raw.get("p004_feeder_cable")
            or self.raw.get("system_diagram", {}).get("p004_feeder_cable")
            or "BV 2*2.5"
        )
        self.ac_hatches: dict[str, tuple[float, float]] = {
            k: tuple(map(float, v)) for k, v in hubs["ac_hatches"].items()
        }

        # Auto-fit floorplan cleanly inside safe A3 canvas so it NEVER collides into right titleblock or left legend!
        self.plan_s, self.plan_cx, self.plan_cy = self._compute_auto_fit(proj)
        if self.plan_s <= 0 or not all(map(math.isfinite, (self.plan_s, self.plan_cx, self.plan_cy))):
            raise ValueError("[D09] 无法计算有效 plan_scale 和图面中心，请检查坐标及单位")

        # Optional measured original icon bounding boxes for --keep-orig-icons mode (#14)
        self._orig_icon_boxes: dict[str, list[dict]] = self._load_orig_icon_boxes()
        self.unverified_icons = self._check_icons() if self.keep_orig_icons else []
        if self.unverified_icons:
            print("[C07] Missing/ambiguous original icons, CAD blocked:", ", ".join(self.unverified_icons))
        from scx_bases import registration, required_bases
        for role in required_bases(self):
            if role == "plan" or "plan" not in self.base_info or role not in self.base_info:
                continue
            vote = registration(self.base_info["plan"], self.base_info[role])
            if vote:
                delta, matches, total = vote
                print(f"[C03] plan-{role} relative offset={delta}, agreeing unique wall anchors={matches}/{total}")
                if delta != (0., 0.) or matches < total:
                    print("[C03 REVIEW] Verify registration, units and rotation before using shared wall references.")
            else:
                print(f"[C03 REVIEW] No unique common wall anchors for {role}. Verify alignment manually.")

        # Exact AutoCAD-measured 4-way boxes for EVERY symbol at this project's PLAN_S!
        dimension_factor(self.plan_s)
        self.box_smart = self._maybe_orig_box(self.smart_box, hubs["smart_box"].get("box"), compute_block_plan_box("SCX_SMART_BOX", 0.88, self.plan_s, rot=self.smart_rot, meta=self.meta))
        self.box_power = self._maybe_orig_box(self.power_box, hubs["power_box"].get("box"), compute_block_plan_box("SCX_POWER_BOX", 0.95, self.plan_s, rot=self.power_rot, meta=self.meta))
        self.box_weak = self._maybe_orig_box(self.weak_box, hubs.get("weak_box", {}).get("box") if hubs.get("weak_box") else None, compute_block_plan_box("SCX_WEAK_BOX", 0.88, self.plan_s, rot=self.weak_rot, meta=self.meta))
        self.box_chandelier = compute_block_plan_box("SCX_CHANDELIER", 1.0, self.plan_s, meta=self.meta)
        self.box_hatch = compute_block_plan_box("SCX_AC_HATCH", 0.95, self.plan_s, rot=0.0, meta=self.meta)
        self.box_panel_sq = compute_block_plan_box("SCX_KNX_PANEL_4", 2.0, self.plan_s, rot=0.0, meta=self.meta)
        self.box_panel4 = self.box_panel_sq
        self.box_sensor = compute_block_plan_box("SCX_PRESENCE_SENSOR", 0.95, self.plan_s, rot=0.0, meta=self.meta)
        self.box_net_node = (180.0, 180.0, 180.0, 180.0)
        self.box_decor = (90.0 / self.plan_s,) * 4  # default wall sconce
        self.kept_orig_light_pts = _visible_lights(self)
        self.retained_lights = match_orig_lights(self.raw, self.kept_orig_light_pts)

        # v3.3: Snap wall-mounted KNX panels flush (0.00mm gap, zero wall straddling) against wall surfaces!
        self._snap_panels_to_walls()
        if not skip_mkdir:
            for folder in (self.out_pdf_dir, self.out_qa_dir):
                if folder.is_symlink() or folder.resolve().parent != self.out_dir:
                    raise ValueError("B06: output directory escaped project")

    def network_port(self, item, block):
        body = compute_block_plan_box(block, 1.15 * self.plan_s, self.plan_s, tuck=0, meta=self.meta)
        return self._maybe_orig_box(tuple(item["pt"]), item.get("box"), body)

    def decor_nodes(self):
        for i, dl in enumerate(self.raw.get("decor_lamps", [])):
            block = ("SCX_WALL_SCONCE" if dl.get("kind", "sconce") == "sconce"
                     else "SCX_PENDANT_LAMP")
            body = compute_block_plan_box(block, 1., self.plan_s, rot=dl.get("rot", 0.),
                                          tuck=0., meta=self.meta)
            nodes = []
            for j, point in enumerate([dl["pt"], *dl.get("extra_pts", [])]):
                pt = tuple(map(float, point))
                box = self._maybe_orig_box(pt, dl.get("box"), body, role=self.led_base)
                nodes.append((f"DEC{i}.{j}" if j else f"DEC{i}", pt, box))
            yield nodes

    def decor_edges(self):
        return {f"DC{i}_{j}": (a, b) for i, nodes in enumerate(self.decor_nodes())
                for j, (a, b) in enumerate(zip(nodes, nodes[1:]))}

    def _snap_panels_to_walls(self) -> None:
        """Snap KNX panels so their back edge sits 0.00mm flush against structural wall/cabinet faces.

        A numeric wall coordinate is only a placement instruction. Verify the final
        face even when auto-snap is off. Only boolean free_standing exempts it.
        """
        self.panel_support = {}
        self.panel_movements = []
        self.pending_wall_panels: list[str] = []
        self.floating_wall_panels: list[tuple[str, float]] = []
        # Exact outer bezel half-size in plan-relative mm (120x120 square at sx=2.0 -> half=60*2.0/plan_s)
        half_sz = (60.0 * 2.0) / self.plan_s
        wall_segs = self.load_wall_segments("plan")
        default_snap = bool(wall_segs) and not self.keep_orig_icons
        plan_segs = self.load_segments("plan") if self.raw.get("panels") else []

        info = getattr(self, "base_info", {}).get("plan", {})
        layers = info.get("segment_layers")
        if layers is not None:
            plan_segs = [seg for i, seg in enumerate(plan_segs)
                         if i < len(layers) and str(i) not in info.get("arc_bulges", {})
                         and not re.search(r"标注|尺寸|引线|文字|拆除|灯|dim|anno|text|leader|demo", layers[i], re.I)
                         and not (self.keep_orig_icons and re.search(
                             r"开关|switch|(?:^|[^a-z])sw(?:$|[^a-z])", layers[i], re.I))]

        def wall_at(line, axis, center):
            a, b = line[axis], line[axis+2]
            start, end = line[1-axis], line[3-axis]
            if abs(a-b) >= 3. or start == end or not min(start, end) <= center <= max(start, end):
                return None
            return a + (b-a) * ((center-start) / (end-start))

        def supported(lines, pt, side):
            axis = int(side in ("N", "S"))
            face = pt[axis] + (bounds[axis+2] if side in ("E", "N") else -bounds[axis])
            center = pt[1-axis]
            lower, upper = bounds[1-axis], bounds[3-axis]
            for line in lines:
                actual = wall_at(line, axis, center)
                # Extracted centers, boxes and walls are rounded independently to 0.1 mm.
                if actual is None or abs(actual-face) > (.16 if self.keep_orig_icons else .050001):
                    continue
                lo, hi = sorted((line[1-axis], line[3-axis]))
                if (self.keep_orig_icons and lines is plan_segs
                        and lo >= center-lower-.16 and hi <= center+upper+.16):
                    continue  # an edge of the retained switch cannot support the switch
                if min(hi, center+upper) - max(lo, center-lower) >= (lower+upper)/2-.05:
                    return True
            return False
        snapped = 0
        for p in self.raw.get("panels", []):
            px, py = float(p["pt"][0]), float(p["pt"][1])
            wside = str(p.get("wall_side", "")).upper().strip()
            if p.get("free_standing") is True:
                self.panel_support[p["id"]] = "free_standing"
                continue
            bounds = self.panel_box(p) if self.keep_orig_icons else (half_sz,)*4
            if self.keep_orig_icons:
                pass  # never move a base symbol
            elif "wall_x" in p and wside in ("W", "E"):
                wx = float(p["wall_x"])
                p["pt"] = [round(wx + half_sz if wside == "W" else wx - half_sz, 1), round(py, 1)]
                snapped += 1
            elif "wall_y" in p and wside in ("S", "N"):
                wy = float(p["wall_y"])
                p["pt"] = [round(px, 1), round(wy + half_sz if wside == "S" else wy - half_sz, 1)]
                snapped += 1
            elif p.get("snap_to_wall", default_snap):
                # Auto-detect nearest structural wall segment within 480mm
                best = None
                nearest_any = 1e9
                for ax, ay, bx, by in wall_segs:
                    if abs(ax - bx) < 3.0 and abs(by - ay) >= 250.0:
                        ylo, yhi = min(ay, by), max(ay, by)
                        if ylo + half_sz <= py <= yhi - half_sz and wside not in ("N", "S"):
                            ax = wall_at((ax, ay, bx, by), 0, round(py, 1))
                            d = abs(ax - px)
                            nearest_any = min(nearest_any, abs(d - half_sz))
                            if d <= 480.0 and (best is None or d < best[0]):
                                side = wside if wside in ("W", "E") else ("W" if px >= ax else "E")
                                best = (d, "V", ax, side, min(py - ylo, yhi - py))
                    elif abs(ay - by) < 3.0 and abs(bx - ax) >= 250.0:
                        xlo, xhi = min(ax, bx), max(ax, bx)
                        if xlo + half_sz <= px <= xhi - half_sz and wside not in ("W", "E"):
                            ay = wall_at((ax, ay, bx, by), 1, round(px, 1))
                            d = abs(ay - py)
                            nearest_any = min(nearest_any, abs(d - half_sz))
                            if d <= 480.0 and (best is None or d < best[0]):
                                side = wside if wside in ("S", "N") else ("S" if py >= ay else "N")
                                best = (d, "H", ay, side, min(px - xlo, xhi - px))
                # Do not certify an extrapolated wall end as supporting the entire panel.
                if best is not None and best[4] >= half_sz:
                    _, orient, coord, side, _ = best
                    if orient == "V":
                        p["pt"] = [round(coord + half_sz if side == "W" else coord - half_sz, 1), round(py, 1)]
                    else:
                        p["pt"] = [round(px, 1), round(coord + half_sz if side == "S" else coord - half_sz, 1)]
                    snapped += 1
                elif wall_segs and not any(supported(plan_segs, p["pt"], side)
                                           for side in ([wside] if wside else "WENS")):
                    self.pending_wall_panels.append(p["id"])
                    self.floating_wall_panels.append((p["id"], nearest_any))
                    continue
            if p["pt"] != [px, py]:
                self.panel_movements.append((p["id"], (px, py), tuple(p["pt"])))
            sides = [wside] if wside else "WENS"
            orthogonal = abs(math.sin(2 * float(p.get("rot", 0.)))) <= .001
            if orthogonal and any(supported(wall_segs, p["pt"], s) for s in sides):
                self.panel_support[p["id"]] = "structural"
            elif orthogonal and any(supported(plan_segs, p["pt"], s) for s in sides):
                self.panel_support[p["id"]] = "review"
                print(f"[C08 REVIEW] {p['id']} 贴平面线段，须核实柜面或护墙板")
            else:
                self.pending_wall_panels.append(p["id"])
                if wall_segs or plan_segs:
                    self.floating_wall_panels.append((p["id"], 1e9))
        for ident, before, after in self.panel_movements:
            print(f"[C08 MOVE] {ident} {before} -> {after} ({math.dist(before, after):.1f} mm)")
        if self.pending_wall_panels and any(s == "P003" for s, _ in self.sheets):
            reason = "无可信墙线" if not wall_segs else "附近无匹配墙线或可用墙段不足"
            print(f"[C08] P003 {reason}，下列面板仅沿用输入坐标预演，生产前须核实贴墙位置"
                  f" {', '.join(self.pending_wall_panels)}", file=sys.stderr)
        if snapped:
            print(f"   [Wall-Snap v4.0] Snapped {snapped}/{len(self.raw.get('panels', []))} KNX panels 0.0mm flush to walls (half={half_sz:.1f}mm)")

    def _load_orig_icon_boxes(self) -> dict[str, list[dict]]:
        out = {}
        self.base_info = {}
        for bkey in ("plan", "ceil", "ceil_led"):
            binfo = self.raw.get("bases", {}).get(bkey, {})
            if not isinstance(binfo, dict):
                continue
            mpath = binfo.get("meta_json")
            if mpath:
                mp = self._res_path(mpath)
                if mp.exists():
                    data = read_base_metadata(mp, bkey)
                    self.base_info[bkey] = data
                    if self.keep_orig_icons:
                        from scx_bases import unique_icons
                        icons = unique_icons(data.get("orig_icon_boxes", []))
                        if icons:
                            out[bkey] = icons
        return out

    def _check_icons(self):
        """Only icons known to be rendered in this base can suppress a drawing symbol."""
        needed = {page: [] for page, _ in self.sheets}

        def add(pages, name, point):
            for page in pages:
                if page in needed and point is not None:
                    needed[page].append((name, point))

        add(("P003", "P004"), "SMART_BOX", self.smart_box)
        add(("P004",), "POWER_BOX", self.power_box)
        add(("P003", self.net_sheet_no), "WEAK_BOX", self.weak_box)
        if self.network_cfg.get("show_ac_hatches"):
            for k, point in self.ac_hatches.items():
                add((self.net_sheet_no,), k, point)
        if self.weak_box and self.network_cfg.get("include_smart_box", True):
            add((self.net_sheet_no,), "SMART_BOX", self.smart_box)
        pages = ["P003", "P004", "P005", "P006"]
        if self.wood_loops_enabled and self.raw.get("leds_wood"):
            pages.append("P007")
        for k, point in self.ac_hatches.items():
            add(pages, k, point)
        for key in ("panels", "sensors", "curtains", "aux_220v_devices"):
            for item in self.raw.get(key, []):
                if key == "aux_220v_devices":
                    add(("P004",), item["id"], item["pt"])
                    if not item.get("show_on_p003", True):
                        continue
                add(("P003",), item["id"], item["pt"])
        for key in ("spots_55", "spots_75", "grilles", "chandeliers", "sockets"):
            page = "P006" if key == "chandeliers" else "P005"
            for i, item in enumerate(self.raw.get(key, [])):
                add((self.sock_sheet_no,) if key == "sockets" else (page, "P008"),
                    f"{key}_{i}", item["pt"] if isinstance(item, dict) else item)
        for key in ("aps", "poe_cameras", "lan_ports", "wireless_cameras"):
            for i, item in enumerate(self.network_cfg.get(key, [])):
                add((self.net_sheet_no,), f"{key}_{i}", item["pt"])
        for i, lamp in enumerate(self.raw.get("decor_lamps", [])):
            for j, pt in enumerate([lamp["pt"], *lamp.get("extra_pts", [])]):
                add(("P006",), f"decor_{i}_{j}", pt)
        issues = []
        for page, points in needed.items():
            role = self.led_base if page == "P006" else ("ceil" if page in ("P005", "P008") else "plan")
            icons = self._orig_icon_boxes.get(role, [])
            used = set()
            for name, point in points:
                matches = [i for i, icon in enumerate(icons)
                           if icon.get("drawn") and math.dist(point, icon["pt"]) <= 4.]
                if len(matches) != 1 or matches[0] in used:
                    issues.append(f"{page}/{name}")
                else:
                    used.add(matches[0])
        return issues

    def _maybe_orig_box(
        self,
        pt: tuple[float, float] | None,
        explicit_box,
        default_box: tuple[float, float, float, float],
        *, role="plan",
    ) -> tuple[float, float, float, float]:
        """Resolve real measured bounding box for --keep-orig-icons mode (#14)."""
        if explicit_box and len(explicit_box) in (2, 4):
            return _unpack_box(tuple(map(float, explicit_box)))
        if self.keep_orig_icons and pt is not None and self._orig_icon_boxes:
            best = None
            best_d = 4.000001
            for item in self._orig_icon_boxes.get(role, []):
                if not item.get("drawn"):
                    continue
                d = math.hypot(item["pt"][0] - pt[0], item["pt"][1] - pt[1])
                if d < best_d:
                    best_d = d
                    best = item
            if best is not None:
                return _unpack_box(tuple(map(float, best["box"])))
        return default_box

    def resolve_orig_center(self, cfg: dict) -> tuple[float, float]:
        """Auto-resolve real world orig_center from meta_json whenever spec omits or leaves [0,0] (#01)."""
        raw_c = cfg.get("orig_center")
        if raw_c and (abs(float(raw_c[0])) > 1e-3 or abs(float(raw_c[1])) > 1e-3):
            return (float(raw_c[0]), float(raw_c[1]))
        mpath = cfg.get("meta_json")
        if mpath:
            mp = self._res_path(mpath)
            if mp.exists():
                data = read_base_metadata(mp, "base")
                mc = data.get("orig_center")
                if mc and (abs(float(mc[0])) > 1e-3 or abs(float(mc[1])) > 1e-3):
                    print(f"   [Auto-Center #01] Loaded real orig_center=({mc[0]}, {mc[1]}) from {mp.name}")
                    return (float(mc[0]), float(mc[1]))
        return (0.0, 0.0)

    def _res_path(self, p: str | Path) -> Path:
        pp = Path(p)
        return pp if pp.is_absolute() else (self.spec_dir / pp).resolve()

    def _compute_auto_fit(self, proj: dict) -> tuple[float, float, float]:
        """Compute safe centered (plan_scale, plan_cx, plan_cy) preventing any titleblock/legend collision."""
        xs: list[float] = []
        ys: list[float] = []
        from scx_bases import required_bases
        for bkey in required_bases(self):
            segs = self.load_segments(bkey)
            for ax, ay, bx, by in segs:
                xs.extend((ax, bx))
                ys.extend((ay, by))
        # Also include all hubs & devices
        for pt in [self.smart_box, self.power_box] + ([self.weak_box] if self.weak_box else []) + list(self.ac_hatches.values()):
            xs.append(pt[0]); ys.append(pt[1])
        for arr_key in ("panels", "sensors", "curtains", "grilles"):
            for item in self.raw.get(arr_key, []):
                xs.append(float(item["pt"][0])); ys.append(float(item["pt"][1]))
        for arr_key in ("spots_75", "spots_55"):
            for pt in self.raw.get(arr_key, []):
                xs.append(float(pt[0])); ys.append(float(pt[1]))
        for ch in self.raw.get("chandeliers", []):
            cpt, _ = _parse_chandelier(ch)
            xs.append(cpt[0]); ys.append(cpt[1])
        for aux in self.raw.get("aux_220v_devices", []):
            xs.append(float(aux["pt"][0])); ys.append(float(aux["pt"][1]))
        for lamp in self.raw.get("decor_lamps", []):
            for x, y in [lamp["pt"], *lamp.get("extra_pts", [])]:
                xs.append(float(x))
                ys.append(float(y))
        for nk in ("aps", "poe_cameras", "lan_ports", "wireless_cameras"):
            for item in self.network_cfg.get(nk, []):
                xs.append(float(item["pt"][0])); ys.append(float(item["pt"][1]))

        if not xs:
            return float(proj.get("plan_scale", 0.96)), float(proj.get("plan_cx", SAFE_CX)), float(proj.get("plan_cy", SAFE_CY))

        rx0, rx1 = min(xs), max(xs)
        ry0, ry1 = min(ys), max(ys)
        rw = max(1000.0, rx1 - rx0)
        rh = max(1000.0, ry1 - ry0)
        rmx, rmy = 0.5 * (rx0 + rx1), 0.5 * (ry0 + ry1)

        # Available interior width/height with generous padding for outer dims & wires.
        # v3.3.4 CRITICAL SCALE RULE: NEVER zoom an apartment UP above 1.0! Keep standard flats true 1:1 mm
        # in Modelspace (and compensate scaled-down villas automatically via DIMLFAC = 1.0 / plan_s)!
        avail_w = (SAFE_XMAX - SAFE_XMIN) - 1800.0  # ~14800mm
        avail_h = (SAFE_YMAX - SAFE_YMIN) - 2200.0  # ~15500mm
        max_safe_s = fitted_scale(rw, rh, avail_w, avail_h)

        auto_mode = proj.get("auto_fit", True)
        req_s = proj.get("plan_scale")
        req_cx = proj.get("plan_cx")
        req_cy = proj.get("plan_cy")

        if req_s is None or req_s == "auto":
            s = max_safe_s
        else:
            s = min(float(req_s), max_safe_s) if auto_mode else float(req_s)

        # Center bounding box midpoint cleanly onto (SAFE_CX, SAFE_CY)
        auto_cx = round(SAFE_CX - rmx * s, 1)
        auto_cy = round(SAFE_CY - rmy * s, 1)

        if req_cx is None or req_cx == "auto":
            cx = auto_cx
        else:
            cx = float(req_cx)
            # Auto-clamp if manual cx would slam into the right titleblock or left legend!
            if auto_mode and (cx + rx1 * s > SAFE_XMAX - 350.0 or cx + rx0 * s < SAFE_XMIN + 350.0):
                cx = auto_cx

        if req_cy is None or req_cy == "auto":
            cy = auto_cy
        else:
            cy = float(req_cy)
            if auto_mode and (cy + ry1 * s > SAFE_YMAX - 350.0 or cy + ry0 * s < SAFE_YMIN + 350.0):
                cy = auto_cy

        return s, cx, cy

    def panel_box(self, panel: dict) -> tuple[float, float, float, float]:
        blk = panel_block_name(panel.get("keys", 8))
        dflt = compute_block_plan_box(blk, 2.0, self.plan_s, rot=float(panel.get("rot", 0.0)), meta=self.meta)
        return self._maybe_orig_box(tuple(map(float, panel["pt"])), panel.get("box"), dflt)

    def _wall_evidence(self, key: str) -> tuple[str | None, list[tuple]]:
        from scx_bases import wall_evidence

        binfo = self.raw.get("bases", {}).get(key, {})
        mpath = binfo.get("meta_json")
        if mpath:
            mp = self._res_path(mpath)
            if mp.exists():
                data = read_base_metadata(mp, key)
                return wall_evidence(data, confirmed=binfo.get("walls_confirmed") is True)
        return None, []

    def wall_source(self, key: str) -> str | None:
        return self._wall_evidence(key)[0]

    def load_wall_segments(self, key: str) -> list[tuple[float, float, float, float]]:
        return self._wall_evidence(key)[1]

    def curtain_box(self, cur: dict) -> tuple[float, float, float, float]:
        blk = "SCX_OPEN_CURTAIN_MOTOR" if cur.get("kind", "open") == "open" else "SCX_ROLLER_MOTOR"
        dflt = compute_block_plan_box(blk, 1.05, self.plan_s, rot=float(cur.get("rot", 0.0)), meta=self.meta)
        return self._maybe_orig_box(tuple(map(float, cur["pt"])), cur.get("box"), dflt)

    def sensor_box(self, sen: dict) -> tuple[float, float, float, float]:
        return self._maybe_orig_box(tuple(map(float, sen["pt"])), sen.get("box"), self.box_sensor)

    def aux_220v_box(self, aux: dict) -> tuple[float, float, float, float]:
        kind = str(aux.get("kind", "ipad")).strip().lower()
        if kind == "ipad":
            dflt = compute_block_plan_box("SCX_IPAD_WALL", 0.95, self.plan_s, rot=float(aux.get("rot", 0.0)), meta=self.meta)
        elif kind == "garden_box" and "SCX_GARDEN_BOX" in self.meta:
            dflt = compute_block_plan_box("SCX_GARDEN_BOX", 0.95, self.plan_s, rot=float(aux.get("rot", 0.0)), meta=self.meta)
        else:
            r = 145.0 / self.plan_s
            dflt = (r, r, r, r)
        return self._maybe_orig_box(tuple(map(float, aux["pt"])), aux.get("box"), dflt)

    def pt(self, ox: float, rx: float, ry: float, oy: float = 0.0) -> tuple[float, float]:
        return (ox + self.plan_cx + rx * self.plan_s, oy + self.plan_cy + ry * self.plan_s)

    def pts(self, ox: float, rel_pts: list[tuple[float, float]], oy: float = 0.0) -> list[tuple[float, float]]:
        return [self.pt(ox, rx, ry, oy=oy) for rx, ry in simplify_ortho_polyline(rel_pts)]

    def load_segments(self, key: str) -> list[tuple[float, float, float, float]]:
        binfo = self.raw.get("bases", {}).get(key, {})
        mpath = binfo.get("meta_json")
        if mpath:
            mp = self._res_path(mpath)
            if mp.exists():
                data = read_base_metadata(mp, key)
                from scx_dimension_qa import BaseSegments
                return BaseSegments(data)
        return []


def compute_all_routes(ctx: ScxProjectContext) -> dict:
    """Compute P003..P006 routes — uses explicit routes if provided, else v3.1 automated zero-crossing planar router!"""
    routes_cfg = ctx.raw.get("routes", {})
    hatches_obs = [(k, pt, ctx.box_hatch) for k, pt in ctx.ac_hatches.items()]

    p3_all_obs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = [("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    if ctx.weak_box:
        p3_all_obs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
    p3_all_obs.extend(hatches_obs)
    knx_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = []
    dev_map: dict[str, tuple[tuple[float, float], tuple[float, float, float, float]]] = {
        "smart_box": (ctx.smart_box, ctx.box_smart),
    }
    for p in ctx.raw.get("panels", []):
        pb = ctx.panel_box(p)
        pt = tuple(map(float, p["pt"]))
        dev_map[p["id"]] = (pt, pb)
        knx_devs.append((p["id"], pt, pb))
        p3_all_obs.append((p["id"], pt, pb))
    for s in ctx.raw.get("sensors", []):
        sb = ctx.sensor_box(s)
        pt = tuple(map(float, s["pt"]))
        dev_map[s["id"]] = (pt, sb)
        knx_devs.append((s["id"], pt, sb))
        p3_all_obs.append((s["id"], pt, sb))
    for c in ctx.raw.get("curtains", []):
        cb = ctx.curtain_box(c)
        pt = tuple(map(float, c["pt"]))
        dev_map[c["id"]] = (pt, cb)
        knx_devs.append((c["id"], pt, cb))
        p3_all_obs.append((c["id"], pt, cb))
    for aux in ctx.raw.get("aux_220v_devices", []):
        if aux.get("show_on_p003", True):
            ab = ctx.aux_220v_box(aux)
            pt = tuple(map(float, aux["pt"]))
            p3_all_obs.append((f"AUX_{aux['id']}", pt, ab))

    # --- P003 CAT6 ---
    cat6_routes: list[list[tuple[float, float]]] = []
    if ctx.weak_box and not ctx.weak_is_riser:
        if routes_cfg.get("p003_cat6"):
            raw_c6 = [tuple(map(float, p)) for p in routes_cfg["p003_cat6"]]
            cat6_routes.append(
                trim_polyline_endpoints(raw_c6, start_half=ctx.box_weak, end_half=ctx.box_smart, margin=0.0, start_center=ctx.weak_box, end_center=ctx.smart_box)
            )
        else:
            all_pts = [pt for _, pt, _ in p3_all_obs]
            bnds = (min(x for x, _ in all_pts), min(y for _, y in all_pts), max(x for x, _ in all_pts), max(y for _, y in all_pts))
            r_c6 = OrthogonalGridRouter(
                bnds, p3_all_obs, step=85.0, dev_clearance=55.0,
                exact_xs=[ctx.weak_box[0], ctx.smart_box[0]],
                exact_ys=[ctx.weak_box[1], ctx.smart_box[1]],
            )
            cat6_routes.append(r_c6.route("WEAK_BOX", ctx.weak_box, ctx.box_weak, "SMART_BOX", ctx.smart_box, ctx.box_smart))

    # --- P003 KNX Hand-in-Hand ---
    if routes_cfg.get("p003_knx_segments"):
        eib_routes: list[tuple[str, list[tuple[float, float]]]] = []
        for seg in routes_cfg["p003_knx_segments"]:
            a_id, b_id = seg["from"], seg["to"]
            pa, ba = dev_map[a_id]
            pb, bb = dev_map[b_id]
            if seg.get("pts"):
                raw = [tuple(map(float, pt)) for pt in seg["pts"]]
                path = trim_polyline_endpoints(raw, start_half=ba, end_half=bb, margin=0.0, start_center=pa, end_center=pb)
            else:
                path = route_edge_to_edge(pa, pb, ba, bb, horiz_first=bool(seg.get("horiz_first", True)), via_x=seg.get("via_x"), via_y=seg.get("via_y"), margin=0.0)
            eib_routes.append((f"{a_id}->{b_id}", path))
    else:
        eib_routes = auto_route_knx_hand_in_hand("SMART_BOX", ctx.smart_box, ctx.box_smart, knx_devs, p3_all_obs, clearance=55.0, plan_s=ctx.plan_s)

    # --- P003 DALI Star ---
    if routes_cfg.get("p003_dali"):
        p3_dali_named = []
        for k, raw in routes_cfg["p003_dali"].items():
            pts = [tuple(map(float, p)) for p in raw]
            tr = trim_polyline_endpoints(pts, start_half=ctx.box_smart, end_half=ctx.box_hatch, margin=0.0, start_center=ctx.smart_box, end_center=ctx.ac_hatches[k])
            p3_dali_named.append((k, tr))
    else:
        p3_dali_named = auto_route_star_planar(
            "SMART_BOX", ctx.smart_box, ctx.box_smart, ctx.ac_hatches, ctx.box_hatch, p3_all_obs, clearance=55.0, pre_reserved=cat6_routes,
            plan_s=ctx.plan_s, reserved_width=30., other_system=eib_routes,
        )

    # Embedded cable names occupy more space than the polyline widths.
    # Keep user-drawn paths and the KNX chain fixed.
    if cat6_routes and not routes_cfg.get("p003_cat6"):
        cat6_routes[0] = space_cable_text(
            "CAT6", cat6_routes[0], [], p3_all_obs, ("WEAK_BOX", "SMART_BOX"),
            ctx.plan_s, pitch=55., clearance=40., movable_end=-1,
            other=eib_routes + p3_dali_named)
    if not routes_cfg.get("p003_dali"):
        for j, (key, path) in enumerate(p3_dali_named):
            peers = p3_dali_named[:j] + p3_dali_named[j+1:]
            p3_dali_named[j] = (key, space_cable_text(
                key, path, peers, p3_all_obs, ("SMART_BOX", key), ctx.plan_s, pitch=85.,
                clearance=40., movable_end=0,
                other=eib_routes + [("CAT6", p) for p in cat6_routes]))

    # --- P004 Power ---
    aux_220v_list = ctx.raw.get("aux_220v_devices", [])
    aux_220v_obs = [(f"AUX_{a['id']}", tuple(map(float, a["pt"])), ctx.aux_220v_box(a)) for a in aux_220v_list]
    p4_obs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)] + hatches_obs + aux_220v_obs
    if ctx.power_is_riser or ctx.smart_is_riser:
        bvr4: list[tuple[float, float]] = []
    elif routes_cfg.get("p004_bvr4"):
        bvr4_raw = [tuple(map(float, p)) for p in routes_cfg["p004_bvr4"]]
        bvr4 = trim_polyline_endpoints(bvr4_raw, start_half=ctx.box_power, end_half=ctx.box_smart, margin=0.0, start_center=ctx.power_box, end_center=ctx.smart_box)
    else:
        all_p4 = [pt for _, pt, _ in p4_obs]
        bnds4 = (min(x for x, _ in all_p4), min(y for _, y in all_p4), max(x for x, _ in all_p4), max(y for _, y in all_p4))
        r_bvr = OrthogonalGridRouter(
            bnds4, p4_obs, step=85.0, dev_clearance=55.0,
            exact_xs=[ctx.power_box[0], ctx.smart_box[0]],
            exact_ys=[ctx.power_box[1], ctx.smart_box[1]],
        )
        bvr4 = r_bvr.route("POWER_BOX", ctx.power_box, ctx.box_power, "SMART_BOX", ctx.smart_box, ctx.box_smart)

    if routes_cfg.get("p004_feeders"):
        p4_feeders_named = []
        for k, raw in routes_cfg["p004_feeders"].items():
            pts = [tuple(map(float, p)) for p in raw]
            tr = trim_polyline_endpoints(pts, start_half=ctx.box_smart, end_half=ctx.box_hatch, margin=0.0, start_center=ctx.smart_box, end_center=ctx.ac_hatches[k])
            p4_feeders_named.append((k, tr))
    else:
        # Detect which side of SMART_BOX BVR4 enters from, so FEEDER_K1..Kn fan out of free sides cleanly!
        bvr_busy: set[str] = set()
        if bvr4:
            ex, ey = bvr4[-1]
            dx_b, dy_b = ex - ctx.smart_box[0], ey - ctx.smart_box[1]
            lx_s, by_s, rx_s, ty_s = _unpack_box(ctx.box_smart)
            if abs(dy_b - ty_s) <= 25.0:
                bvr_busy.add("N")
            elif abs(dy_b + by_s) <= 25.0:
                bvr_busy.add("S")
            elif abs(dx_b - rx_s) <= 25.0:
                bvr_busy.add("E")
            elif abs(dx_b + lx_s) <= 25.0:
                bvr_busy.add("W")
        p4_feeders_named = auto_route_star_planar(
            "SMART_BOX", ctx.smart_box, ctx.box_smart, ctx.ac_hatches, ctx.box_hatch, p4_obs,
            clearance=60.0, pre_reserved=[bvr4] if bvr4 else [], busy_sides=bvr_busy, plan_s=ctx.plan_s, reserved_width=22.,
        )

    # --- P004 Auxiliary 220V Reserved Circuits (iPad wall power / HomePod ceiling power / Garden Box from POWER_BOX!) ---
    p4_aux_named: list[tuple[str, list[tuple[float, float]]]] = []
    if aux_220v_list:
        aux_cfg_routes = routes_cfg.get("p004_aux_220v") or {}
        if aux_cfg_routes:
            for aux in aux_220v_list:
                aid = aux["id"]
                if aid in aux_cfg_routes:
                    apt = tuple(map(float, aux["pt"]))
                    abx = ctx.aux_220v_box(aux)
                    tr = trim_polyline_endpoints(
                        [tuple(map(float, p)) for p in aux_cfg_routes[aid]],
                        start_half=ctx.box_power, end_half=abx, margin=0.0,
                        start_center=ctx.power_box, end_center=apt,
                    )
                    p4_aux_named.append((aid, tr))
        else:
            p4_pre = ([bvr4] if bvr4 else []) + [wp for _, wp in p4_feeders_named]
            bvr_pwr_busy: set[str] = set()
            if bvr4:
                sx_b, sy_b = bvr4[0]
                dx_b, dy_b = sx_b - ctx.power_box[0], sy_b - ctx.power_box[1]
                lx_p, by_p, rx_p, ty_p = _unpack_box(ctx.box_power)
                if abs(dy_b - ty_p) <= 25.0:
                    bvr_pwr_busy.add("N")
                elif abs(dy_b + by_p) <= 25.0:
                    bvr_pwr_busy.add("S")
                elif abs(dx_b - rx_p) <= 25.0:
                    bvr_pwr_busy.add("E")
                elif abs(dx_b + lx_p) <= 25.0:
                    bvr_pwr_busy.add("W")
            targets = {f"AUX_{a['id']}": tuple(map(float, a["pt"])) for a in aux_220v_list}
            boxes = {f"AUX_{a['id']}": ctx.aux_220v_box(a) for a in aux_220v_list}
            fan = auto_route_star_planar(
                "POWER_BOX", ctx.power_box, ctx.box_power, targets, (0., 0.), p4_obs,
                clearance=95., pre_reserved=p4_pre, busy_sides=bvr_pwr_busy,
                plan_s=ctx.plan_s, target_boxes=boxes, reserved_width=22.)
            p4_aux_named = [(tag.removeprefix("AUX_"), path) for tag, path in fan]

    # --- P005 Dual-Track DALI Lighting ---
    if routes_cfg.get("p005_chains"):
        from scx_auto_router import _make_dual_pair
        p5_pairs = []
        for idx, ch in enumerate(routes_cfg["p005_chains"]):
            kname = ch["hatch"]
            op, bp = _make_dual_pair([tuple(map(float, p)) for p in ch["pts"]], ctx.ac_hatches[kname], ctx.box_hatch, offset_dist=float(ch.get("offset", max(75., 24. / ctx.plan_s))))
            p5_pairs.append((f"{kname}_{idx}", op, bp))
    else:
        dali_fix = (
            [tuple(map(float, p)) for p in ctx.raw.get("spots_75", [])]
            + [tuple(map(float, p)) for p in ctx.raw.get("spots_55", [])]
            + [tuple(map(float, g["pt"])) for g in ctx.raw.get("grilles", [])]
        )
        p5_pairs = auto_route_p005_lighting(ctx.ac_hatches, ctx.box_hatch, dali_fix, offset_dist=max(75., 24. / ctx.plan_s), plan_s=ctx.plan_s)

    def _resolve_led_start_pt(st: dict) -> tuple[float, float]:
        """Linear LED strips MUST be powered at a physical endpoint (p1 or p2), never mid-strip!"""
        p1 = tuple(map(float, st["p1"]))
        p2 = tuple(map(float, st["p2"]))
        is_rect = str(st.get("kind", "LINE")).upper() == "RECT"
        if is_rect:
            if st.get("start_pt"):
                return tuple(map(float, st["start_pt"]))
            corners = [p1, (p2[0], p1[1]), p2, (p1[0], p2[1])]
            hk = st.get("hatch")
            ref_pts = [ctx.ac_hatches[hk]] if (hk and hk in ctx.ac_hatches) else list(ctx.ac_hatches.values())
            return min(corners, key=lambda c: min(math.hypot(c[0] - k[0], c[1] - k[1]) for k in ref_pts))
        # Straight LINE LED strip: strictly snap to physical endpoint p1 or p2!
        if st.get("start_pt"):
            hint = tuple(map(float, st["start_pt"]))
            d1 = math.hypot(p1[0] - hint[0], p1[1] - hint[1])
            d2 = math.hypot(p2[0] - hint[0], p2[1] - hint[1])
            return p1 if d1 <= d2 else p2
        hk = st.get("hatch")
        ref_pts = [ctx.ac_hatches[hk]] if (hk and hk in ctx.ac_hatches) else list(ctx.ac_hatches.values())
        d1 = min(math.hypot(p1[0] - k[0], p1[1] - k[1]) for k in ref_pts)
        d2 = min(math.hypot(p2[0] - k[0], p2[1] - k[1]) for k in ref_pts)
        return p1 if d1 <= d2 else p2

    # --- P006 Ceiling LED & Chandelier Independent Sky-Blue (3-core) / Magenta (5-core RGBW) Loops ---
    decor = [node for group in ctx.decor_nodes() for node in group]
    pendants = [(f"CH{i}", _parse_chandelier(ch)[0], ctx.box_chandelier)
                for i, ch in enumerate(ctx.raw.get("chandeliers", []))]
    chains = route_decor_chains(ctx.decor_edges(), hatches_obs + decor + pendants, ctx.plan_s)
    p6_loop_meta: dict[str, dict] = {}
    if routes_cfg.get("p006_loops"):
        p6_loops = []
        for idx, lp in enumerate(routes_cfg["p006_loops"]):
            kname = lp["hatch"]
            raw = simplify_ortho_polyline([tuple(map(float, p)) for p in lp["pts"]])
            tr = trim_polyline_endpoints(raw, start_half=(0.0, 0.0), end_half=ctx.box_hatch, margin=0.0, end_center=ctx.ac_hatches[kname])
            lnm = f"L{idx}_{kname}"
            p6_loops.append((lnm, raw[0], tr))
            p6_loop_meta[lnm] = {"cores": lp["cores"], "label": lp.get("wire_label", ""),
                                  "label_pt": lp.get("label_pt"), "device_id": lp["device_id"]}
    else:
        starts: list[tuple[str, tuple[float, float], str | None]] = []
        p6_strip_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for idx, st in enumerate(ctx.raw.get("leds_ceiling", [])):
            lnm = f"LED{idx}"
            starts.append((lnm, _resolve_led_start_pt(st), st.get("hatch")))
            p6_loop_meta[lnm] = {"cores": int(st.get("cores", 3)), "label": st.get("wire_label", ""),
                                  "label_pt": st.get("label_pt"), "device_id": st.get("id", lnm)}
            if str(st.get("kind", "LINE")).upper() != "RECT":
                p6_strip_lines.append((tuple(map(float, st["p1"])), tuple(map(float, st["p2"]))))
        for idx, ch in enumerate(ctx.raw.get("chandeliers", [])):
            cpt, ch_hatch = _parse_chandelier(ch)
            lnm = f"CH{idx}"
            starts.append((lnm, cpt, ch_hatch))
            p6_loop_meta[lnm] = {"cores": int(ch.get("cores", 3)) if isinstance(ch, dict) else 3, "label": "",
                                  "device_id": ch.get("id", lnm) if isinstance(ch, dict) else lnm}
        for idx, dl in enumerate(ctx.raw.get("decor_lamps", [])):
            dpt = tuple(map(float, dl["pt"]))
            lnm = f"DEC{idx}"
            starts.append((lnm, dpt, dl.get("hatch")))
            p6_loop_meta[lnm] = {"cores": int(dl.get("cores", 2)), "label": dl.get("label", ""),
                                  "device_id": dl.get("id", lnm), "kind": str(dl.get("kind", "sconce"))}
        p6_loops = auto_route_p006_loops(ctx.ac_hatches, ctx.box_hatch, starts, clearance=40.0, strip_lines=p6_strip_lines,
                                        chandelier_box=ctx.box_chandelier, plan_s=ctx.plan_s,
                                        widths={key: 24. if item["cores"] == 5 else 20.
                                                for key, item in p6_loop_meta.items()},
                                        reserved=chains,
                                        extra_obstacles=[(name if "." in name else f"START_{name}", pt, box)
                                                         for name, pt, box in decor])

    # --- P007 Woodwork LED Independent Sky-Blue Loops (#09) ---
    p7_loop_meta = {}
    p7_loops: list[tuple[str, tuple[float, float], list[tuple[float, float]]]] = []
    if ctx.wood_loops_enabled and ctx.raw.get("leds_wood"):
        if routes_cfg.get("p007_loops"):
            for idx, lp in enumerate(routes_cfg["p007_loops"]):
                kname = lp["hatch"]
                raw = simplify_ortho_polyline([tuple(map(float, p)) for p in lp["pts"]])
                tr = trim_polyline_endpoints(raw, start_half=(0.0, 0.0), end_half=ctx.box_hatch, margin=0.0, end_center=ctx.ac_hatches[kname])
                p7_loop_meta[f"WL{idx}"] = {"device_id": lp["device_id"], "cores": lp["cores"]}
                p7_loops.append((f"WL{idx}_{kname}", raw[0], tr))
        else:
            w_starts: list[tuple[str, tuple[float, float], str | None]] = []
            p7_strip_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
            for idx, st in enumerate(ctx.raw.get("leds_wood", [])):
                p7_loop_meta[f"WLED{idx}"] = {"device_id": st.get("id", f"WLED{idx}"), "cores": int(st.get("cores", 3))}
                w_starts.append((f"WLED{idx}", _resolve_led_start_pt(st), st.get("hatch")))
                if str(st.get("kind", "LINE")).upper() != "RECT":
                    p7_strip_lines.append((tuple(map(float, st["p1"])), tuple(map(float, st["p2"]))))
            p7_loops = auto_route_p006_loops(ctx.ac_hatches, ctx.box_hatch, w_starts, clearance=40.0, strip_lines=p7_strip_lines, plan_s=ctx.plan_s)

    # --- P009 Network & Security Balanced 3-Side CAT6 Fanout (#15) ---
    p9_cat6: list[tuple[str, list[tuple[float, float]]]] = []
    if ctx.net_sheet_no and ctx.weak_box:
        net_cfg = ctx.network_cfg
        if net_cfg.get("aps") or net_cfg.get("poe_cameras"):
            print("[E13 REVIEW] Verify AP / PoE ports against device outlines and highlight rings in PDF.")
        wired_nodes, _, net_obs = _network_geometry(ctx)
        nmap = {nid: (pt, bx) for nid, pt, bx in wired_nodes}
        if routes_cfg.get("p009_cat6"):
            for nid, raw in routes_cfg["p009_cat6"].items():
                if nid in nmap:
                    pt, bx = nmap[nid]
                    tr = trim_polyline_endpoints([tuple(map(float, p)) for p in raw], start_half=ctx.box_weak, end_half=bx, margin=0.0, start_center=ctx.weak_box, end_center=pt)
                    p9_cat6.append((f"CAT6_{nid}", tr))
        else:
            p9_cat6 = auto_route_network_balanced("WEAK_BOX", ctx.weak_box, ctx.box_weak, wired_nodes, net_obs, clearance=45.0, plan_s=ctx.plan_s)

            for j, (key, path) in enumerate(p9_cat6):
                peers = p9_cat6[:j] + p9_cat6[j+1:]
                target = key.removeprefix("CAT6_")
                scoped = port_obstacles(net_obs, target, nmap[target][1])
                p9_cat6[j] = (key, space_cable_text(
                    key, path, peers, scoped, ("WEAK_BOX", target),
                    ctx.plan_s, pitch=65., clearance=25.))

    return {
        "p3_cat6": cat6_routes,
        "p3_dali": p3_dali_named,
        "p3_eib": eib_routes,
        "p4_bvr4": bvr4,
        "p4_feeders": p4_feeders_named,
        "p4_aux_220v": p4_aux_named,
        "p5_pairs": p5_pairs,
        "p6_loops": p6_loops,
        "p6_decor_chains": chains,
        "p6_loop_meta": p6_loop_meta,
        "p7_loops": p7_loops,
        "p7_loop_meta": p7_loop_meta,
        "p9_cat6": p9_cat6,
    }


def all_paths(routes):
    if routes.get("p4_bvr4"):
        yield "BVR4", routes["p4_bvr4"]
    for key in ("p3_dali", "p3_eib", "p4_aux_220v", "p4_feeders", "p9_cat6", "p6_decor_chains"):
        yield from routes.get(key, [])
    for pts in routes["p3_cat6"]:
        yield "P003 CAT6", pts
    for name, a, b in routes["p5_pairs"]:
        yield name, a
        yield name, b
    for key in ("p6_loops", "p7_loops"):
        for name, _, pts in routes.get(key, []):
            yield name, pts


def extra_points(ctx):
    for key in ("leds_ceiling", "leds_wood"):
        for strip in ctx.raw.get(key, []):
            for field in ("p1", "p2", "label_pt"):
                if field in strip:
                    yield key, strip[field]
    for key in ("sockets", "room_labels", "panels", "curtains", "sensors", "grilles", "aux_220v_devices"):
        for item in ctx.raw.get(key, []):
            yield key, item["pt"]
    for dl in ctx.raw.get("decor_lamps", []):
        yield "decor_lamp", dl["pt"]
        for ept in dl.get("extra_pts", []):
            yield "decor_lamp", ept
    for lp in (ctx.network_cfg or {}).get("lan_ports", []):
        yield "lan_port", lp["pt"]
    for key in ("spots_55", "spots_75"):
        for point in ctx.raw.get(key, []):
            yield key, point
    for ch in ctx.raw.get("chandeliers", []):
        yield "chandelier", _parse_chandelier(ch)[0]


def _p003_geometry(ctx, r):
    hatches_devs = [(k, pt, ctx.box_hatch) for k, pt in ctx.ac_hatches.items()]
    p3_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = [("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    if ctx.weak_box:
        p3_devs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
    p3_devs.extend(hatches_devs)
    knx_only_devs = [p3_devs[0]]
    for p in ctx.raw.get("panels", []):
        knx_only_devs.append((f"PANEL_{p['id']}", tuple(map(float, p["pt"])), ctx.panel_box(p)))
    for s in ctx.raw.get("sensors", []):
        knx_only_devs.append((f"SENSOR_{s['id']}", tuple(map(float, s["pt"])), ctx.sensor_box(s)))
    for c in ctx.raw.get("curtains", []):
        knx_only_devs.append((f"CURTAIN_{c['id']}", tuple(map(float, c["pt"])), ctx.curtain_box(c)))
    p3_devs.extend(knx_only_devs[1:])
    for aux in ctx.raw.get("aux_220v_devices", []):
        if aux.get("show_on_p003", True):
            p3_devs.append((f"AUX_{aux['id']}", tuple(map(float, aux["pt"])), ctx.aux_220v_box(aux)))

    p3_all = (
        [(f"CAT6_{i}", wp) for i, wp in enumerate(r["p3_cat6"])]
        + [(f"DALI_{k}", wp) for k, wp in r["p3_dali"]]
        + [(f"EIB_{nm}", wp) for nm, wp in r["p3_eib"]]
    )
    return hatches_devs, p3_devs, knx_only_devs, p3_all


def _p004_geometry(ctx, r, hatches_devs):
    p4_aux_devs = [(f"AUX_{a['id']}", tuple(map(float, a["pt"])), ctx.aux_220v_box(a)) for a in ctx.raw.get("aux_220v_devices", [])]
    p4_devs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)] + hatches_devs + p4_aux_devs
    p4_all = (
        ([("BVR4", r["p4_bvr4"])] if r.get("p4_bvr4") else [])
        + [(f"FEEDER_{k}", wp) for k, wp in r["p4_feeders"]]
        + [(f"AUX220_{aid}", wp) for aid, wp in r.get("p4_aux_220v", [])]
    )
    return p4_devs, p4_all


def _network_geometry(ctx):
    """Return wired destinations, physical contact faces and clearance obstacles."""
    wired, devices, obstacles = [], [], []
    if not ctx.net_sheet_no:
        return wired, devices, obstacles
    if ctx.weak_box:
        devices.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
        if ctx.network_cfg.get("include_smart_box", True):
            wired.append(("SMART_BOX", ctx.smart_box, ctx.box_smart))
    obstacles.extend(devices + wired)
    for key, prefix, block in (("aps", "AP", "SCX_CEILING_AP"),
                               ("poe_cameras", "POE", "SCX_POE_CAMERA"),
                               ("lan_ports", "LAN", "SCX_LAN_PORT")):
        for i, item in enumerate(ctx.network_cfg.get(key, []), 1):
            name = item.get("id", f"{prefix}{i}")
            pt = tuple(map(float, item["pt"]))
            wired.append((name, pt, ctx.network_port(item, block)))
            obstacles.append((name, pt, ctx._maybe_orig_box(pt, item.get("box"), ctx.box_net_node)))
    stationary = []
    for i, item in enumerate(ctx.network_cfg.get("wireless_cameras", []), 1):
        pt = tuple(map(float, item["pt"]))
        stationary.append((item.get("id", f"WCAM{i}"), pt,
                           ctx._maybe_orig_box(pt, item.get("box"), ctx.box_net_node)))
    if ctx.network_cfg.get("show_ac_hatches"):
        stationary.extend((key, pt, ctx.box_hatch) for key, pt in ctx.ac_hatches.items())
    return wired, devices + wired + stationary, obstacles + stationary


def _network_devices(ctx):
    return _network_geometry(ctx)[1]


def run_five_qa_gates(ctx: ScxProjectContext, r: dict) -> tuple[int, int, int, int, int]:
    """Run ALL FIVE hard geometric & engineering QA gates before touching AutoCAD!

    Returns (crossings, wire_device_overlaps, endpoint_gaps, missing_coverage, layout_violations).
    """
    hatches_devs, p3_devs, knx_only_devs, p3_all = _p003_geometry(ctx, r)
    p4_devs, p4_all = _p004_geometry(ctx, r, hatches_devs)
    p5_all = []
    for nm, op, bp in r["p5_pairs"]:
        p5_all.append((f"O_{nm}", op))
        p5_all.append((f"B_{nm}", bp))
    feeders = [(nm, lp) for nm, _, lp in r["p6_loops"]]
    chains = r.get("p6_decor_chains", [])
    p6_all = feeders + chains
    p7_all = [(nm, lp) for nm, _, lp in r.get("p7_loops", [])]
    p9_all = [(nm, wp) for nm, wp in r.get("p9_cat6", [])]
    wired, p9_devs, net_obs = _network_geometry(ctx)

    # --- GATE 1: Intra-system Wire Crossings + Single-Polyline 180-deg Self-Overlaps (#08) ---
    x_p3k = find_ortho_crossings([(nm, wp) for nm, wp in r["p3_eib"]])
    x_p3d = find_ortho_crossings([(k, wp) for k, wp in r["p3_dali"]])
    x_p3c = find_ortho_crossings([(f"CAT6_{i}", wp) for i, wp in enumerate(r["p3_cat6"])])
    x_p3_cross_sys = [
        c for c in find_ortho_crossings(p3_all)
        if c[0].split("_", 1)[0] != c[1].split("_", 1)[0]
    ]
    x_p4 = find_ortho_crossings(p4_all)
    x_p5 = find_ortho_crossings(p5_all)
    x_p6 = find_ortho_crossings(p6_all)
    x_p7 = find_ortho_crossings(p7_all)
    x_p9 = find_ortho_crossings(p9_all)
    hard_crossings = (("P003_KNX", x_p3k), ("P003_DALI", x_p3d), ("P003_CAT6", x_p3c),
                      ("P004", x_p4), ("P005", x_p5), ("P006", x_p6), ("P007", x_p7), ("P009", x_p9))
    systems = ([pair for pair in p3_all if pair[0].startswith("EIB_")],
               [pair for pair in p3_all if pair[0].startswith("DALI_")],
               [pair for pair in p3_all if pair[0].startswith("CAT6_")],
               p4_all, p5_all, p6_all, p7_all, p9_all)
    widths = {"BVR4": 22., "CAT6_0": 30.}
    for name, _ in p6_all:
        meta = r["p6_loop_meta"]
        if int(meta.get(name, meta.get(name.split("_")[0], {})).get("cores", 3)) == 5:
            widths[name] = 24.
    stroke_hits = [problem for system in systems for problem in wire_issues(system, ctx.plan_s, widths)]
    n_cross = sum(len(xs) for _, xs in hard_crossings) + len(stroke_hits)
    for problem in stroke_hits[:8]:
        print(f"   [WIRE] {problem}")
    summary = ", ".join(f"{tag}={len(xs)}" for tag, xs in hard_crossings)
    print(f"[QA GATE 1 — Crossings & Self-180] {summary}, P003_CROSS_SYS={len(x_p3_cross_sys)} (advisory)")
    for tag, xs in (*hard_crossings, ("P003_CROSS_SYS", x_p3_cross_sys)):
        for a, bn, cx, cy in xs[:8]:
            print(f"   [CROSS {tag}] {a} x {bn} @ ({cx:.0f}, {cy:.0f})")

    # --- GATE 2: Wire vs Non-Target Device Overlaps ---
    # Routing may infer an endpoint during search. Final checks must use the declared device.
    knx_ids = {item["id"]: prefix + item["id"] for key, prefix in (
        ("panels", "PANEL_"), ("curtains", "CURTAIN_"), ("sensors", "SENSOR_"))
        for item in ctx.raw.get(key, [])}
    knx_ids.update(SMART_BOX="SMART_BOX", smart_box="SMART_BOX")
    t3 = {f"CAT6_{i}": ("WEAK_BOX", "SMART_BOX") for i in range(len(r["p3_cat6"]))}
    t3.update({f"DALI_{key}": ("SMART_BOX", key) for key, _ in r["p3_dali"]})
    t3.update({f"EIB_{edge}": tuple(knx_ids[n] for n in edge.split("->", 1)) for edge, _ in r["p3_eib"]})
    t4 = {"BVR4": ("POWER_BOX", "SMART_BOX")} if r.get("p4_bvr4") else {}
    t4.update({f"FEEDER_{key}": ("SMART_BOX", key) for key, _ in r["p4_feeders"]})
    t4.update({f"AUX220_{key}": ("POWER_BOX", "AUX_"+key) for key, _ in r["p4_aux_220v"]})
    t5 = {n: (n[2:].rsplit("_", 1)[0], None) for n, _ in p5_all}
    tl = {n: (None, n.split("_", 1)[1]) for n, _ in feeders + p7_all}
    tl.update({name: (None, None) for name, _ in chains})
    t9 = {n: ("WEAK_BOX", n.removeprefix("CAT6_")) for n, _ in p9_all}
    ov_p3 = find_wire_device_overlaps(p3_all, p3_devs, clearance=40.0, endpoint_tol=4., targets=t3)
    ov_p4 = find_wire_device_overlaps(p4_all, p4_devs, clearance=45.0, endpoint_tol=4., targets=t4)
    ov_p5 = find_wire_device_overlaps(p5_all, hatches_devs, clearance=30.0, endpoint_tol=4., targets=t5)
    ov_p6 = find_wire_device_overlaps(p6_all, hatches_devs, clearance=30.0, endpoint_tol=4., targets=tl)
    lamps = [(f"CH{i}", _parse_chandelier(item)[0], ctx.box_chandelier)
             for i, item in enumerate(ctx.raw.get("chandeliers", []))]
    decor_obs = [node for group in ctx.decor_nodes() for node in group]
    edges = ctx.decor_edges()
    for name, path in chains:
        ports = tuple(d[0] for d in edges.get(name, ()))
        ov_p6.extend(find_wire_device_overlaps([(name, path)], lamps + decor_obs,
                                              clearance=30., endpoint_tol=4., targets={name: ports or (None, None)}))
    for name, start, pts in r["p6_loops"]:
        others = [lamp for lamp in (lamps + decor_obs) if lamp[1] != tuple(start)]
        ov_p6.extend(find_wire_device_overlaps([(name, pts)], others, clearance=30., endpoint_tol=-1.))
    ov_p7 = find_wire_device_overlaps(p7_all, hatches_devs, clearance=30.0, endpoint_tol=4., targets=tl)
    ports = {name: box for name, _, box in wired}
    ov_p9 = []
    for name, path in p9_all:
        target = t9[name][1]
        scoped = port_obstacles(net_obs, target, ports[target]) if target in ports else net_obs
        ov_p9.extend(find_wire_device_overlaps([(name, path)], scoped, clearance=25.,
                                              endpoint_tol=4., targets=t9))
    n_ov = len(ov_p3) + len(ov_p4) + len(ov_p5) + len(ov_p6) + len(ov_p7) + len(ov_p9)
    print(f"[QA GATE 2 — Wire/Device Overlaps] P003={len(ov_p3)}, P004={len(ov_p4)}, P005={len(ov_p5)}, P006={len(ov_p6)}, P007={len(ov_p7)}, P009={len(ov_p9)}")
    for tag, ovs in (("P003", ov_p3), ("P004", ov_p4), ("P005", ov_p5), ("P006", ov_p6), ("P007", ov_p7), ("P009", ov_p9)):
        for wn, dn, rsn, hx, hy in ovs[:8]:
            print(f"   [OVERLAP {tag}] {wn} vs {dn} ({rsn}) @ ({hx:.0f}, {hy:.0f})")

    # --- GATE 3: Endpoint Gaps (<= 4.0mm against real measured borders) ---
    def _nearest_gap(pt, devs):
        bn, bd = "", 1e9
        for dn, (cx, cy), dbox in devs:
            lx, by, rx, ty = _unpack_box(dbox)
            d = _pt_dist_to_rect(pt[0], pt[1], cx - lx, cy - by, cx + rx, cy + ty)
            if d < bd:
                bn, bd = dn, d
        return bn, bd

    gaps = endpoint_issues(ctx, r, p9_devs)
    print(f"[QA GATE 3 — Endpoint Gaps >4mm] total={len(gaps)}")
    for issue in gaps[:8]:
        print(f"   [E03] {issue}")

    # --- GATE 4: 100% Engineering Coverage (BLOCKS unwired spotlights/devices!) ---
    missing = coverage_issues(ctx, r)
    # 4a. P005: EVERY DALI spotlight & grille MUST lie within <=25mm of an orange wire!
    orange_polys = [op for _, op, _ in r["p5_pairs"]]
    dali_fix = (
        [(f"SPOT75_{i}", tuple(map(float, p))) for i, p in enumerate(ctx.raw.get("spots_75", []))]
        + [(f"SPOT55_{i}", tuple(map(float, p))) for i, p in enumerate(ctx.raw.get("spots_55", []))]
        + [(f"GRILLE_{i}", tuple(map(float, g["pt"]))) for i, g in enumerate(ctx.raw.get("grilles", []))]
    )
    unwired_lights = []
    for fn, (fx, fy) in dali_fix:
        dmin = min((_pt_dist_to_poly(fx, fy, op) for op in orange_polys), default=1e9)
        if dmin > 25.0:
            unwired_lights.append(f"{fn}@({fx:.0f},{fy:.0f}) d={dmin:.0f}mm")
    if unwired_lights:
        missing.extend([f"P005 unwired {u}" for u in unwired_lights])

    # 4b. P003: EVERY KNX device must be reachable from SMART_BOX via EIB segments!
    adj: dict[str, set[str]] = {dn: set() for dn, _, _ in knx_only_devs}
    for _, wp in r["p3_eib"]:
        if len(wp) < 2:
            continue
        d_a, da = _nearest_gap(wp[0], knx_only_devs)
        d_b, db = _nearest_gap(wp[-1], knx_only_devs)
        if da <= 4.0 and db <= 4.0 and d_a != d_b:
            adj.setdefault(d_a, set()).add(d_b)
            adj.setdefault(d_b, set()).add(d_a)
    vis = {"SMART_BOX"}
    q = deque(["SMART_BOX"])
    while q:
        u = q.popleft()
        for v in adj.get(u, ()):
            if v not in vis:
                vis.add(v)
                q.append(v)
    for dn, _, _ in knx_only_devs:
        if dn not in vis:
            missing.append(f"P003 KNX disconnected {dn}")

    # 4c. P003 DALI & P004 Feeders: every K_i hatch must be fed!
    for k in ctx.ac_hatches:
        if not any(kk == k for kk, _ in r["p3_dali"]):
            missing.append(f"P003 missing DALI -> {k}")
        if not any(kk == k for kk, _ in r["p4_feeders"]):
            missing.append(f"P004 missing BV2*2.5 -> {k}")
    for aux in ctx.raw.get("aux_220v_devices", []):
        if not any(aid == aux["id"] for aid, _ in r.get("p4_aux_220v", [])):
            missing.append(f"P004 missing 220V -> AUX_{aux['id']}")

    # 4d. P006 & P007: every ceiling LED/chandelier/decor_lamp and enabled wood LED must have a sky-blue loop!
    if Counter(k for k, _ in chains) != Counter(edges.keys()):
        missing.append("P006 装饰灯串联段缺失、重复或未知")
    exp_p6 = len(ctx.raw.get("leds_ceiling", [])) + len(ctx.raw.get("chandeliers", [])) + len(ctx.raw.get("decor_lamps", []))
    if len(r["p6_loops"]) < exp_p6:
        missing.append(f"P006 loops={len(r['p6_loops'])} < expected {exp_p6}")
    if ctx.wood_loops_enabled and ctx.raw.get("leds_wood"):
        exp_p7 = len(ctx.raw.get("leds_wood", []))
        if len(r.get("p7_loops", [])) < exp_p7:
            missing.append(f"P007 wood loops={len(r.get('p7_loops', []))} < expected {exp_p7}")
    if ctx.net_sheet_no and ctx.weak_box:
        exp_p9 = (
            (1 if ctx.network_cfg.get("include_smart_box", True) else 0)
            + len(ctx.network_cfg.get("aps", []))
            + len(ctx.network_cfg.get("poe_cameras", []))
            + len(ctx.network_cfg.get("lan_ports", []))
        )
        if len(r.get("p9_cat6", [])) < exp_p9:
            missing.append(f"P009 CAT6={len(r.get('p9_cat6', []))} < expected {exp_p9}")

    print(f"[QA GATE 4 — 100% Coverage] missing={len(missing)} (P005 unwired lights={len(unwired_lights)})")
    for m in missing[:10]:
        print(f"   [MISSING] {m}")

    # --- Terminal Dogleg Diagnostic (#03) ---
    doglegs = find_terminal_doglegs(p3_all + p4_all + p5_all + p6_all + p7_all + p9_all, max_dogleg=85.0)
    print(f"[QA INFO — Terminal Doglegs <85mm] count={len(doglegs)} (advisory)")
    for dnm, dlen, dx, dy in doglegs[:6]:
        print(f"   [DOGLEG] {dnm} step={dlen:.1f}mm @ ({dx:.0f}, {dy:.0f})")

    # --- GATE 5: Layout Integrity (Device-vs-Device Overlaps + Safe A3 Canvas Bounds!) ---
    layout_errs: list[str] = []
    # 5a. Device-vs-device overlaps on P003, P004 AND globally across all 3 wall cabinets (POWER/SMART/WEAK)
    wall_hubs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    if ctx.weak_box:
        wall_hubs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
    sockets = [(f"SOCKET_{i}", sk["pt"], compute_block_plan_box(sk.get("block", "SCX_SOCKET_STD"),
                float(sk.get("scale", 22.)), ctx.plan_s, rot=sk.get("rot", 0.), meta=ctx.meta))
               for i, sk in enumerate(ctx.raw.get("sockets", []))]
    for tag, devs in (("HUBS", wall_hubs), ("P003", p3_devs), ("P004", p4_devs),
                      ("P006", lamps + decor_obs + hatches_devs), ("P009", p9_devs), (ctx.sock_sheet_no, sockets)):
        for i in range(len(devs)):
            n1, (x1, y1), b1 = devs[i]
            lx1, by1, rx1, ty1 = _unpack_box(b1)
            for j in range(i + 1, len(devs)):
                n2, (x2, y2), b2 = devs[j]
                lx2, by2, rx2, ty2 = _unpack_box(b2)
                if (x1 - lx1 < x2 + rx2 and x1 + rx1 > x2 - lx2 and y1 - by1 < y2 + ty2 and y1 + ty1 > y2 - by2):
                    err = f"{tag} device overlap: {n1} x {n2}"
                    if err not in layout_errs:
                        layout_errs.append(err)

    # 5b. Canvas bounds check (all devices must stay strictly inside [SAFE_XMIN..SAFE_XMAX, SAFE_YMIN..SAFE_YMAX])
    fixtures = [(name, pt, (0., 0.)) for name, pt in dali_fix]
    for dn, (rx, ry), bx in p3_devs + p4_devs + p9_devs + sockets + lamps + decor_obs + fixtures:
        lx, by, rx_b, ty = _unpack_box(bx)
        px0, py0 = ctx.pt(0.0, rx - lx, ry - by)
        px1, py1 = ctx.pt(0.0, rx + rx_b, ry + ty)
        if px0 < SAFE_XMIN - 150 or px1 > SAFE_XMAX + 150 or py0 < SAFE_YMIN - 150 or py1 > SAFE_YMAX + 150:
            layout_errs.append(f"Out of safe A3 canvas: {dn} -> X=[{px0:.0f}..{px1:.0f}] Y=[{py0:.0f}..{py1:.0f}]")

    for name, points in all_paths(r):
        for point in points:
            px, py = ctx.pt(0., *point)
            if not (SAFE_XMIN-150 <= px <= SAFE_XMAX+150 and SAFE_YMIN-150 <= py <= SAFE_YMAX+150):
                layout_errs.append(f"E14 {name} outside plan viewport")
                break
    for name, point in extra_points(ctx):
        px, py = ctx.pt(0., *point)
        if not (SAFE_XMIN-150 <= px <= SAFE_XMAX+150 and SAFE_YMIN-150 <= py <= SAFE_YMAX+150):
            layout_errs.append(f"E14 {name} outside plan viewport")
    # 5c. Verify the final panel face against structural or reviewed plan support.
    if any(s == "P003" for s, _ in ctx.sheets) and getattr(ctx, "floating_wall_panels", None):
        for pid, gap in ctx.floating_wall_panels:
            gap_s = f"{gap:.0f}mm" if gap < 1e8 else "no supporting wall"
            layout_errs.append(f"PANEL_FLOATING: {pid} not flush to any structural wall (nearest={gap_s})")
    print(f"[QA GATE 5 — Layout Integrity (No Stacked Devices / Inside Frame)] issues={len(layout_errs)}")
    for le in layout_errs[:10]:
        print(f"   [LAYOUT] {le}")

    return n_cross, n_ov, len(gaps), len(missing), len(layout_errs)


def schematic_preview(ctx, code):
    """Offline geometry only. Show measured insert envelopes and labels, never claim print fidelity."""
    from PIL import Image, ImageDraw
    from extract_orig_dwg import _load_font
    scale = 1800 / SHEET_W
    image = Image.new("RGB", (1800, round(SHEET_H*scale)), "white")
    pen = ImageDraw.Draw(image)
    colors = {1: "#bf2929", 3: "#297048", 5: "#2460a0"}
    fonts = {}

    def point(x, y):
        return x*scale, (SHEET_H-y)*scale

    class Preview:
        def add_lwpoly(self, layer, pts, color=None, closed=False, **options):
            path = [point(*pt) for pt in pts]
            pen.line(path + path[:int(closed)], fill=colors.get(color, "#333333"), width=2)

        def add_solid_rect(self, layer, x1, y1, x2, y2, **options):
            pen.rectangle([point(x1, y2), point(x2, y1)], fill="#4c596e")

        def add_circle(self, layer, x, y, radius, **options):
            pen.ellipse([point(x-radius, y+radius), point(x+radius, y-radius)], outline="#bf2929")

        def place_block(self, name, x, y, sx=1., **options):
            l, b, r, t = compute_block_plan_box(name, sx, 1., tuck=0., meta=ctx.meta)
            pen.rectangle([point(x-l, y+t), point(x+r, y-b)], outline="#365275", width=2)
            self.add_mtext("", x, y, name.removeprefix("SCX_"), height=140)

        def add_mtext(self, layer, x, y, text, height=150, color=7, attach=5, **options):
            size = max(9, round(height*scale))
            if size not in fonts:
                fonts[size] = _load_font(size)
            pen.multiline_text(point(x, y), str(text).replace("\\P", "\n"), font=fonts[size],
                               anchor="lm" if attach in (1, 4, 7) else "mm", fill=colors.get(color, "#242424"))

    board = Preview()
    if code == "P000":
        ScxDrawingBuilder.draw_cover_sheet(board, 0., 0., ctx.project_name, ctx.designer,
                                           ctx.reviewer, ctx.cover_date, ctx.phone)
    elif code == "P001":
        draw_p001_cabinet(board, 0., ctx)
    else:
        draw_p002_standard(board, 0., ctx)
    pen.text((15, 12), code + " | schematic only | block extents", fill="#334455")
    return image


def render_previews(ctx: ScxProjectContext, r: dict) -> None:
    from PIL import Image, ImageDraw

    ctx.out_qa_dir.mkdir(parents=True, exist_ok=True)
    selected = {code for code, _ in ctx.sheets}
    saved_tags = []

    def save(image, code):
        if code in selected:
            tag = f"preview_{code}.png"
            path = ctx.out_qa_dir / tag
            if path.is_symlink():
                raise ValueError("B06: refusing linked preview")
            image.save(path)
            saved_tags.append(tag)

    plan_segs = ctx.load_segments("plan")
    ceil_segs = ctx.load_segments("ceil")
    p6_segs = ctx.load_segments("ceil_led") if ctx.led_base == "ceil_led" else ceil_segs
    W, H = 1800, 1500
    all_xs = [ctx.smart_box[0], ctx.power_box[0]] + [p[0] for p in ctx.ac_hatches.values()] + [s[0] for s in plan_segs] + [s[2] for s in plan_segs]
    all_ys = [ctx.smart_box[1], ctx.power_box[1]] + [p[1] for p in ctx.ac_hatches.values()] + [s[1] for s in plan_segs] + [s[3] for s in plan_segs]
    if ctx.weak_box:
        all_xs.append(ctx.weak_box[0])
        all_ys.append(ctx.weak_box[1])
    for key in ("aps", "poe_cameras", "lan_ports", "wireless_cameras"):
        for node in ctx.network_cfg.get(key, []):
            all_xs.append(node["pt"][0])
            all_ys.append(node["pt"][1])
    points = [p for _, path in all_paths(r) for p in path] + [p for _, p in extra_points(ctx)]
    points += [(x, y) for a, b, c, d in p6_segs for x, y in ((a, b), (c, d))]
    points += [(x, y) for a, b, c, d in ceil_segs for x, y in ((a, b), (c, d))]
    for d in getattr(ctx, "preview_dims", []):
        points.extend([(d["tx"], d["ty"]), (d["x1"], d["y1"]), (d["x2"], d["y2"])])
    for x, y in points:
        all_xs.append(x)
        all_ys.append(y)
    cx0, cy0 = 0.5 * (min(all_xs) + max(all_xs)), 0.5 * (min(all_ys) + max(all_ys))
    span_x = max(4000.0, max(all_xs) - min(all_xs) + 1600.0)
    span_y = max(4000.0, max(all_ys) - min(all_ys) + 1600.0)
    S = min((W - 160) / span_x, (H - 160) / span_y)

    def tp(p: tuple[float, float]) -> tuple[float, float]:
        return (W / 2 + (p[0] - cx0) * S, H / 2 - (p[1] - cy0) * S)

    def _base(segs):
        im = Image.new("RGB", (W, H), (255, 255, 255))
        dr = ImageDraw.Draw(im)
        for ax, ay, bx, by in segs:
            dr.line([tp((ax, ay)), tp((bx, by))], fill=(195, 195, 195), width=1)
        return im, dr

    def _draw_box(dr_, center: tuple[float, float], box: tuple[float, ...], outline: tuple[int, int, int]) -> None:
        lx, by, rx, ty = _unpack_box(box)
        p0 = tp((center[0] - lx, center[1] + ty))
        p1 = tp((center[0] + rx, center[1] - by))
        dr_.rectangle([min(p0[0], p1[0]), min(p0[1], p1[1]), max(p0[0], p1[0]), max(p0[1], p1[1])], outline=outline, width=2)

    im, dr = _base(plan_segs)
    for wp in r["p3_cat6"]:
        dr.line([tp(p) for p in wp], fill=(0, 150, 220), width=3)
    for _, wp in r["p3_dali"]:
        dr.line([tp(p) for p in wp], fill=(30, 60, 220), width=3)
    for _, wp in r["p3_eib"]:
        dr.line([tp(p) for p in wp], fill=(0, 185, 60), width=3)
    _draw_box(dr, ctx.smart_box, ctx.box_smart, (0, 180, 180))
    if ctx.weak_box:
        _draw_box(dr, ctx.weak_box, ctx.box_weak, (0, 140, 220))
    for pt in ctx.ac_hatches.values():
        _draw_box(dr, pt, ctx.box_hatch, (220, 0, 0))
    for p in ctx.raw.get("panels", []):
        _draw_box(dr, tuple(map(float, p["pt"])), ctx.panel_box(p), (0, 180, 220))
    for s in ctx.raw.get("sensors", []):
        x, y = tp(tuple(s["pt"]))
        dr.ellipse([x - 13, y - 13, x + 13, y + 13], outline=(220, 40, 40), width=2)
    for c in ctx.raw.get("curtains", []):
        _draw_box(dr, tuple(map(float, c["pt"])), ctx.curtain_box(c), (200, 50, 180))
    for aux in ctx.raw.get("aux_220v_devices", []):
        if aux.get("show_on_p003", True):
            _draw_box(dr, tuple(map(float, aux["pt"])), ctx.aux_220v_box(aux), (140, 0, 200))
    save(im, "P003")

    im, dr = _base(plan_segs)
    if r.get("p4_bvr4"):
        dr.line([tp(p) for p in r["p4_bvr4"]], fill=(220, 0, 0), width=3)
    for _, fd in r["p4_feeders"]:
        dr.line([tp(p) for p in fd], fill=(245, 130, 0), width=3)
    for _, axw in r.get("p4_aux_220v", []):
        dr.line([tp(p) for p in axw], fill=(175, 0, 210), width=3)
    _draw_box(dr, ctx.power_box, ctx.box_power, (220, 0, 220))
    _draw_box(dr, ctx.smart_box, ctx.box_smart, (0, 180, 180))
    for pt in ctx.ac_hatches.values():
        _draw_box(dr, pt, ctx.box_hatch, (220, 0, 0))
    for aux in ctx.raw.get("aux_220v_devices", []):
        _draw_box(dr, tuple(map(float, aux["pt"])), ctx.aux_220v_box(aux), (175, 0, 210))
    save(im, "P004")

    im, dr = _base(ceil_segs)
    for _, op, bp in r["p5_pairs"]:
        dr.line([tp(p) for p in op], fill=(245, 120, 0), width=3)
        dr.line([tp(p) for p in bp], fill=(30, 60, 220), width=2)
    for block, pt, _, retained in _sheet_lights(ctx, "P005"):
        if block == "SCX_MAG_GRILLE":
            continue
        x, y = tp(pt)
        dr.ellipse([x - 7, y - 7, x + 7, y + 7], outline="red" if retained else (240, 130, 0), width=2)
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 18, y - 18, x + 18, y + 18], outline=(220, 0, 0), width=2)
    for block, pt, _, retained in _sheet_lights(ctx, "P005"):
        if block != "SCX_MAG_GRILLE":
            continue
        x, y = tp(pt)
        dr.rectangle((x-10, y-5, x+10, y+5), outline="red" if retained else (210, 90, 0), width=2)
        for dx in (-4, 0, 4):
            dr.line((x+dx, y-4, x+dx, y+4), fill=(210, 90, 0))
    save(im, "P005")

    im, dr = _base(p6_segs)
    for st in ctx.raw.get("leds_ceiling", []):
        st_col = (180, 0, 220) if int(st.get("cores", 3)) >= 5 else (230, 0, 0)
        if st.get("kind") == "RECT":
            p1, p2 = tp(tuple(st["p1"])), tp(tuple(st["p2"]))
            dr.rectangle([min(p1[0], p2[0]), min(p1[1], p2[1]), max(p1[0], p2[0]), max(p1[1], p2[1])], outline=st_col, width=2)
        else:
            dr.line([tp(tuple(st["p1"])), tp(tuple(st["p2"]))], fill=st_col, width=2)
    p6_meta = r.get("p6_loop_meta", {})
    for lnm, dot_pt, lp in r["p6_loops"]:
        meta_l = p6_meta.get(lnm) or p6_meta.get(lnm.split("_")[0], {})
        is_5c = int(meta_l.get("cores", 3)) >= 5
        col = (180, 0, 220) if is_5c else (0, 130, 240)
        dr.line([tp(p) for p in lp], fill=col, width=3 if is_5c else 2)
        dx, dy = tp(dot_pt)
        dr.ellipse([dx - 5, dy - 5, dx + 5, dy + 5], fill=col)
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 18, y - 18, x + 18, y + 18], outline=(220, 0, 0), width=2)
    for _, pt, _, retained in _sheet_lights(ctx, "P006"):
        x, y = tp(pt)
        dr.ellipse((x-11, y-11, x+11, y+11), outline="red" if retained else (175, 30, 150), width=2)
        dr.line((x-8, y, x+8, y), fill=(175, 30, 150), width=2)
        dr.line((x, y-8, x, y+8), fill=(175, 30, 150), width=2)
    for _, path in r.get("p6_decor_chains", []):
        dr.line([tp(p) for p in path], fill=(0, 130, 240), width=2)
    for dl in ctx.raw.get("decor_lamps", []):
        for pt_d in [dl["pt"], *dl.get("extra_pts", [])]:
            x, y = tp(tuple(map(float, pt_d)))
            dr.ellipse((x-7, y-7, x+7, y+7), outline=(220, 40, 40), width=2)
    for cores, (x, y, _) in core_labels(r, "p6"):
        dr.text(tp((x, y)), f"{cores}C", fill="navy")
    save(im, "P006")

    if "P007" in selected:
        im, dr = _base(plan_segs)
        for st in ctx.raw.get("leds_wood", []):
            dr.line([tp(tuple(st["p1"])), tp(tuple(st["p2"]))], fill=(230, 0, 0), width=2)
        for _, dot_pt, lp in r["p7_loops"]:
            dr.line([tp(p) for p in lp], fill=(0, 130, 240), width=2)
            dx, dy = tp(dot_pt)
            dr.ellipse([dx - 5, dy - 5, dx + 5, dy + 5], fill=(0, 130, 240))
        for pt in ctx.ac_hatches.values():
            _draw_box(dr, pt, ctx.box_hatch, (220, 0, 0))
        for cores, (x, y, _) in core_labels(r, "p7"):
            dr.text(tp((x, y)), f"{cores}C", fill="navy")
        save(im, "P007")


    if ctx.net_sheet_no:
        im, dr = _base(plan_segs)
        for _, wp in r.get("p9_cat6", []):
            dr.line([tp(p) for p in wp], fill=(0, 130, 220), width=3)
        if ctx.weak_box:
            _draw_box(dr, ctx.weak_box, ctx.box_weak, (0, 140, 220))
        if ctx.network_cfg.get("include_smart_box", True):
            _draw_box(dr, ctx.smart_box, ctx.box_smart, (0, 180, 180))
        if ctx.network_cfg.get("show_ac_hatches"):
            for pt in ctx.ac_hatches.values():
                _draw_box(dr, pt, ctx.box_hatch, (220, 0, 0))
        for nk in ("aps", "poe_cameras", "lan_ports", "wireless_cameras"):
            for item in ctx.network_cfg.get(nk, []):
                cx_, cy_ = tp(tuple(map(float, item["pt"])))
                rr = max(14.0, 480.0 * S)
                dr.ellipse([cx_ - rr, cy_ - rr, cx_ + rr, cy_ + rr], outline=(230, 0, 0), width=2)
                dr.ellipse([cx_ - 6, cy_ - 6, cx_ + 6, cy_ + 6], fill=(0, 110, 220) if nk != "wireless_cameras" else (220, 120, 0))
        save(im, ctx.net_sheet_no)
    if ctx.sock_sheet_no in selected:
        im, dr = _base(plan_segs)
        for item in ctx.raw.get("sockets", []):
            box = compute_block_plan_box(item.get("block", "SCX_SOCKET_STD"), float(item.get("scale", 22.)),
                                         ctx.plan_s, rot=item.get("rot", 0.), meta=ctx.meta)
            _draw_box(dr, item["pt"], box, (220, 60, 40))
        save(im, ctx.sock_sheet_no)
    if "P008" in selected:
        im, dr = _base(ceil_segs)
        for _, point, _, retained in _sheet_lights(ctx, "P008"):
            x, y = tp(point)
            dr.ellipse((x-5, y-5, x+5, y+5), fill="red" if retained else "orange")
        for d in getattr(ctx, "preview_dims", []):
            p, q, line = (d["x1"], d["y1"]), (d["x2"], d["y2"]), d["line_coord"]
            a, b = ((p[0], line), (q[0], line)) if d["orient"] == "H" else ((line, p[1]), (line, q[1]))
            dr.line([tp(p), tp(a), tp(b), tp(q)], fill=(181, 0, 131), width=1)
            dr.text(tp((d["tx"], d["ty"])), d["val"], fill=(115, 0, 118))
        dr.text((20, 20), f'P008 | {len(getattr(ctx, "preview_dims", []))} dimensions | inspect QA log', fill="black")
        save(im, "P008")
    for code in ("P000", "P001", "P002"):
        if code in selected:
            save(schematic_preview(ctx, code), code)
    _preview_listing(ctx.out_qa_dir, saved_tags)
    print(f"Saved offline route previews -> {ctx.out_qa_dir}/ ({', '.join(saved_tags)})")


def _previous_previews(folder):
    listing = folder / "previews.json"
    if listing.is_symlink() or (listing.exists() and not listing.is_file()):
        raise ValueError("B06: unsafe preview list")
    if not listing.is_file():
        return []
    previous = json.loads(listing.read_text())
    if isinstance(previous, dict):
        previous = previous.get("files")
    if not isinstance(previous, list) or not all(isinstance(p, str) for p in previous):
        raise ValueError("F08: invalid previous preview list")
    return previous


def _preview_listing(folder, saved_tags, **details):
    listing = folder / "previews.json"
    previous = _previous_previews(folder)
    if previous:
        obsolete = [folder / tag for tag in sorted(set(previous) - set(saved_tags))
                    if re.fullmatch(r"preview_P[0-9]{3}\.png", tag)]
        obsolete = [p for p in obsolete if p.is_file() and not p.is_symlink()]
        if obsolete:
            from scx_delivery import publish_set
            publish_set(folder, [], lambda: None, retire=obsolete)
    atomic_write(listing, json.dumps({"files": saved_tags, "certificate_status": "diagnostic_only", **details}).encode())


def _preview_status(ctx, status):
    listing = ctx.out_qa_dir / "previews.json"
    if listing.is_symlink():
        raise ValueError("B06: linked preview list")
    if listing.is_file():
        data = json.loads(listing.read_text())
        if isinstance(data, list):
            data = {"files": data}
        atomic_write(listing, json.dumps(dict(data, certificate_status=status)).encode())


def _device_captions(ctx, ox, devices, wires, *, network=False, oy: float = 0.0):
    """Place top-centred MTEXT in sheet coordinates, below the device when possible."""
    scale = ctx.plan_s
    occupied = []
    for name, pt, box in devices:
        x, y = ctx.pt(ox, *pt)
        y += oy
        left, bottom, right, top = _unpack_box(box)
        if network and name not in ("SMART_BOX", "WEAK_BOX"):
            left, bottom, right, top = (max(480., v) for v in (left, bottom, right, top))
        occupied.append((x-left*scale, y-bottom*scale, x+right*scale, y+top*scale))
    segments = []
    for _, path in wires:
        pts = [(px, py + oy) for px, py in ctx.pts(ox, path)]
        segments.extend(zip(pts, pts[1:]))

    def place(x, y, label, height, offset, *, corners=False):
        lines = label.split(r"\P")
        half = height * max(sum(.49 if c.isascii() else .73 for c in line) for line in lines)
        depth = height * (1.6 + 2.2*(len(lines)-1))
        if offset is None:  # centred grey room text, keep close to the supplied point
            step = min(1.95*height, 450.*scale)
            candidates = [(x+dx, y+dy+depth/2) for dx, dy in (
                (0., 0.), (0., step), (0., -step), (step, 0.), (-step, 0.),
                (step, step), (-step, step), (step, -step), (-step, -step),
            )]
        else:
            below, above = y-offset, y+offset+depth
            candidates = [(x, below), (x, above)]
            for sign in (1, -1):
                candidates.append((x + sign*(half+offset), y+depth/2))
                candidates.extend((x+sign*half, yy) for yy in (below, above))
            if corners:
                candidates.extend((x+sign*(half+offset), yy) for sign in (1, -1) for yy in (below, above))

        def score(pos):
            cx, top = pos
            l, b, r, t = cx-half-35., top-depth-35., cx+half+35., top+35.
            outside = l < ox+SAFE_XMIN or r > ox+SAFE_XMAX or b < oy+SAFE_YMIN or t > oy+SAFE_YMAX
            hits = sum(l < x2 and r > x1 and t > y1 and b < y2 for x1, y1, x2, y2 in occupied)
            cuts = sum(_seg_intersects_rect(*p, *q, l, b, r, t) for p, q in segments)
            return outside, hits, cuts

        best = min(candidates, key=score)
        if any(score(best)):
            print("[REVIEW] Check device caption clearance in the plotted PDF.")
        cx, top = best
        occupied.append((cx-half, top-depth, cx+half, top))
        return (cx, top-depth/2) if offset is None else best
    return place


def _draw_hatches(ctx, b, ox, place, oy: float = 0.0):
    # The block already contains a red K. Keep the full ID outside it.
    offset = max(_unpack_box(ctx.box_hatch)) * ctx.plan_s + 70.
    for key, point in ctx.ac_hatches.items():
        x, y = ctx.pt(ox, *point)
        y += oy
        b.place_block("SCX_AC_HATCH", x, y, sx=0.95, layer="SCX-设备-智能点位")
        pos = place(x, y, key, 92., offset, corners=True)
        b.add_mtext("SCX-图例与文字", *pos, key, height=92.0, attach=2, color=7)


def _hatch_captions(ctx, ox, page, routes, oy: float = 0.0):
    """Reserve the actual sheet obstacles before placing editable hatch IDs."""
    devices = [(key, pt, ctx.box_hatch) for key, pt in ctx.ac_hatches.items()]
    if page == "P004":
        devices, wires = _p004_geometry(ctx, routes, devices)
    elif page == "P005":
        wires = [(name, p) for name, a, b in routes["p5_pairs"] for p in (a, b)]
        for key, block in (("spots_55", "SCX_SPOT_55"), ("spots_75", "SCX_SPOT_75"), ("grilles", "SCX_MAG_GRILLE")):
            for item in ctx.raw.get(key, []):
                point, rot = (item["pt"], float(item.get("rot", 0))) if key == "grilles" else (item, 0.)
                box = compute_block_plan_box(block, 1., ctx.plan_s, rot=rot, tuck=0, meta=ctx.meta)
                devices.append((block, point, box))
    else:
        if page not in ("P006", "P007"):
            raise ValueError(f"Unexpected hatch sheet {page}")
        ceiling = page == "P006"
        wires = [(k, path) for k, _, path in routes["p6_loops" if ceiling else "p7_loops"]]
        if ceiling:
            wires.extend(routes.get("p6_decor_chains", []))
        if ceiling:
            devices.extend(("LAMP", _parse_chandelier(c)[0], ctx.box_chandelier)
                           for c in ctx.raw.get("chandeliers", []))
            devices.extend(node for group in ctx.decor_nodes() for node in group)
        for strip in ctx.raw.get("leds_ceiling" if ceiling else "leds_wood", []):
            a, b = strip["p1"], strip["p2"]
            if ceiling and strip.get("kind") == "RECT":
                devices.append(("LED", ((a[0]+b[0])/2, (a[1]+b[1])/2),
                                (abs(a[0]-b[0])/2, abs(a[1]-b[1])/2)))
            else:
                wires.append(("LED", [a, b]))
    if page in ("P004", "P007"):
        devices.extend(("ROOM", room["pt"], (145.*len(room["text"])/ctx.plan_s, 160./ctx.plan_s))
                       for room in ctx.raw.get("room_labels", []))
    return _device_captions(ctx, ox, devices, wires, oy=oy)


def network_legend(ctx: ScxProjectContext, routes: dict) -> tuple[list[dict], str]:
    """Prepare P009 from actual connections, including a wireless-only page."""
    rows = []
    hubs_cfg = ctx.raw.get("hubs", {})
    if ctx.weak_box:
        weak_leg = (hubs_cfg.get("weak_box") or {}).get("legend_label") or "弱电机柜（路由器/PoE交换机）"
        rows.append({"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "y": 9800.0,
                     "label": weak_leg})
    cat6 = routes.get("p9_cat6", [])
    if any(name == "CAT6_SMART_BOX" for name, _ in cat6):
        smart_leg = (hubs_cfg.get("smart_box") or {}).get("legend_label") or "智能机箱（接入1路CAT6）"
        rows.append({"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 8400.0,
                     "label": smart_leg})
    note = "注："
    if cat6:
        rows.append({"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 150, "ltype": "CAT6_LINE",
                     "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 6800.0,
                     "label": f"CAT6 六类网线（共{len(cat6)}路一对一放射）"})
        note += "有线设备由弱电机柜一对一放射敷设CAT6六类网线。"
    parts = []
    for key, label in (("aps", "AP"), ("poe_cameras", "PoE"), ("lan_ports", "有线网口"), ("wireless_cameras", "无线")):
        if ctx.network_cfg.get(key):
            parts.append(f"{label}×{len(ctx.network_cfg[key])}")
    if parts:
        rows.append({"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "Continuous",
                     "ltscale": 1.00, "width": 16.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 5400.0,
                     "label": f"网络/监控高亮圈（{' / '.join(parts)}）"})
    if ctx.network_cfg.get("show_ac_hatches") and ctx.ac_hatches:
        rows.append({"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 4100.0,
                     "label": f"设备检修口（{hatch_label(ctx.ac_hatches)}）"})
    if ctx.network_cfg.get("wireless_cameras"):
        note += "室内无线监控仅预留220V电源，不拉网线。"
    return rows, note


def draw_p001_cabinet(
    b: ScxDrawingBuilder,
    ox: float,
    ctx: ScxProjectContext,
    oy: float = 0.0,
    *,
    cab_override: dict | None = None,
    inv_override=None,
) -> None:
    """Wrap real-width modules across 3 rows (Q-54/72) or 4 rows (Matech Q-96)."""
    cab = cab_override if cab_override is not None else ctx.raw.get("cabinet", {})
    inv = inv_override if inv_override is not None else ctx.system.inventory
    rows = cabinet_rows(cab)
    placements = cabinet_layout(inv, ctx.meta, rows=rows)
    if rows == 4:
        b.place_block("SCX_CABINET_4ROW", ox + 12632.4, oy + 9200.0, sx=DIN_SCALE_4ROW, layer="SCX-设备-智能点位")
        default_title = "智能总机柜：四排96位DIN导轨箱（Q-96）"
        rails = RAIL_Y_4
        lbl_h = 104.0
    else:
        b.place_block("SCX_CABINET_3ROW", ox + 12632.4, oy + 9173.0, sx=DIN_SCALE, layer="SCX-设备-智能点位")
        default_title = "智能机柜：三排54位DIN导轨箱"
        rails = RAIL_Y
        lbl_h = 112.0
    b.add_mtext("SCX-图例与文字", ox + 12632.4, oy + 17350.0, cab.get("title", default_title), height=250.0, attach=5, color=7, bold=True)
    for m, x, y, width, label_y in placements:
        b.place_block(m.block, ox + x, oy + y, sx=cabinet_scale(m.block, ctx.meta, rows=rows), layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox + x, oy + label_y, m.label, height=lbl_h, width=width, attach=2, color=1, bold=True)
    for y in rails:
        if not any(p[2] == y for p in placements):
            b.add_mtext("SCX-图例与文字", ox + 12632.4, oy + y, "DIN 导轨空位", height=190.0, attach=5, color=8)
    note = cab.get("note") or (f"注：智能箱预留开孔尺寸：{cab['opening_size']}" if cab.get("opening_size") else "")
    if note:
        b.add_mtext("SCX-图例与文字", ox + 12632.4, oy + 1200.0, note, height=185.0, attach=5, color=7)


def draw_p002_standard(b: ScxDrawingBuilder, ox: float, ctx: ScxProjectContext) -> None:
    """Generate the schematic from the same inventory as P001 and loads as P006."""
    layer = "SCX-图例与文字"
    raw, system = ctx.raw, ctx.system
    cfg = raw.get("system_diagram", {})

    def text(x, y, value, h=165, color=7, attach=5, **kwargs):
        b.add_mtext(layer, ox+x, y, value, height=h, attach=attach, color=color, **kwargs)

    def wire(color, *points, width=18, closed=False):
        b.add_lwpoly(layer, [(ox+x, y) for x, y in points], color=color, const_width=width, closed=closed)

    def frame(left, bottom, right, top):
        wire(3, (left, bottom), (right, bottom), (right, top), (left, top), closed=True)

    def block(name, x, y, scale):
        b.place_block(name, ox+x, y, sx=scale, layer="SCX-设备-智能点位")

    slots = system.slots
    n = len(slots)
    if n == 5:
        xs = [5950., 7850., 9800., 11750., 13750.]
    else:
        xs = [round(5150 + (i+.5)*9600/n, 1) for i in range(n)]
    half = min(780, .43*9600/max(n, 1))
    tap = min(200, half*.28)
    ports = system.taps(xs, half)
    role_x = {role: [x for x, m in zip(xs, slots) if m.role == role]
              for role in ("knx_psu", "gateway", "aux24", "dali", "actuator")}
    groups = []
    for key, label in (("spots_75", "75射灯"), ("spots_55", "55射灯"), ("grilles", "格栅灯")):
        if raw.get(key):
            groups.append((label, f"{len(raw[key])}只", True))
    if system.ceiling:
        groups.append(("吊顶灯带", f"{system.ceiling}驱", True))
    if cfg.get("reserve_dali"):
        groups.append(("预留", "DALI回路", True))
    secondary = []
    if system.wood:
        secondary.append(("木作灯带", f"{system.wood}驱", True))
    if system.rgbw:
        secondary.append(("RGBW彩光", f"{system.rgbw}驱/五芯", True))
    if raw.get("decor_lamps"):
        groups.append(("装饰灯", f"{len(raw['decor_lamps'])}驱", True))
    modes = Counter(chandelier_control(c, system.control) for c in raw.get("chandeliers", []))
    for mode, n in modes.items():
        if mode == "DALI":
            groups.append(("调光吊灯", f"{n}盏/DALI", True))
        else:
            secondary.append(("普通开闭灯", f"{n}盏/{mode}", False))

    # Keep a strip clear at the right of Box 2 for the real relay symbol.
    loads = bool(groups or secondary or system.dr)
    curtains = []
    for kind, model, label in (("open", "OPEN", "开合帘"), ("roller", "ROLLER", "卷帘")):
        count = sum(c.get("kind", "open") == kind for c in raw.get("curtains", []))
        if count:
            curtains.append((f"SCX_{model}_CURTAIN_MOTOR" if kind == "open" else "SCX_ROLLER_MOTOR",
                             f"{label}电机×{count}"))
    if cfg.get("reserve_curtain_motor"):
        curtains.append(("SCX_OPEN_CURTAIN_MOTOR", "预留窗帘电机"))
    devices = []
    panel_counts = Counter(int(p["keys"]) for p in raw.get("panels", []))
    for keys, count in sorted(panel_counts.items()):
        devices.append((panel_block_name(keys), f"{keys}键面板×{count}"))
    if cfg.get("reserve_panel_keys"):
        keys = int(cfg["reserve_panel_keys"])
        devices.append((panel_block_name(keys), f"预留{keys}键面板"))
    if raw.get("sensors"):
        devices.append(("SCX_PRESENCE_SENSOR", f"人在传感器×{len(raw['sensors'])}"))

    # Draw the supply only where it feeds an actual slot or load. A missing
    # main switch or breaker is not an invitation to insert a sample module.
    roles = {m.role for m in system.inventory}
    powered = [x for x, item in zip(xs, slots) if item.role != "other"]
    if powered or loads or curtains or roles & {"breaker", "main"}:
        block("SCX_POWER_BOX", 2950, 16650, 5.)
        breaker, main = "breaker" in roles, "main" in roles
        if breaker:
            block("SCX_MOD_2P_VIGI", 2750, 11350, 20.4)
            text(1220, 11350, "照明\\P单片漏保", 220, bold=True)
        if main:
            block("SCX_MOD_BREAKER_MAIN", 5550, 13700, 1.)
            text(6420, 13700, "照明总开", 205, attach=4)
        for color, label, sx, sy, elbow, bus_y, mx, route_x, hy in (
            (5, "零", 2450, 9150, 4450, 15600, 5350, 11500, 14100),
            (1, "火", 3050, 9600, 4850, 15250, 5750, 11100, 13750),
        ):
            if breaker:
                wire(color, (sx, 15993), (sx, 12268.2), width=24)
            text(sx+(-170 if color == 5 else 150), 14350, f"BVR 1*4 {label}线", 185, color, 6 if color == 5 else 4)
            route = [(sx, 10431.8 if breaker else 15993), (sx, sy)]
            if main or powered or loads:
                route += [(elbow, sy), (elbow, bus_y), (mx, bus_y)]
                if main:
                    route.append((mx, 14628.49))
            wire(color, *route, width=22)
            if loads:
                wire(color, (mx, bus_y), (route_x, bus_y), (route_x, hy), (13187.4, hy), width=22)
                text(8450, bus_y + (320 if color == 5 else -330), f"BV 1*2.5平方 {label}线", 190, color)
            if powered:
                y, delta = (7200, -tap) if color == 5 else (6950, tap)
                # Module taps follow the actual order, including slots left of the feeder.
                taps = [x+delta for x in powered]
                wire(color, (mx, 12771.51 if main else bus_y), (mx, y))
                if max(taps) > mx:
                    wire(color, (mx, y), (max(taps), y))
                if min(taps) < mx:
                    wire(color, (mx, y), (min(taps), y))
                for x in taps:
                    wire(color, (x, y), (x, 6250))
    if loads:
        if ctx.ac_hatches:
            block("SCX_AC_HATCH", 13550, 13920, 1.85)
            text(13550, 12850, "空调检修口(" + "/".join(ctx.ac_hatches) + ")", 165, 1, 2)
        else:
            text(13550, 13920, "检修口待核", 125, 1)

    def draw_loads(items, second=False):
        relay = second and system.dr > 0
        if not items and not relay:
            return
        bottom, top, cy, y_n, y_l, y_d = ((8850, 12150, 10950, 10150, 9850, 9350)
                                        if second else (12800, 16250, 14880, 14100, 13750, 13200))
        frame(15700, bottom, 22950, top)
        title = [f"{label} {amount}" for label, amount, _ in items]
        if relay:
            title.append(f"雷特DR×{system.dr}")
        if second and system.rooms:
            title.append(" / ".join(system.rooms))
        header = "  ".join(title)
        text(15900, top-240, header, min(165, 6800/max(1, len(header))), 3, 1, bold=True, width=6800)
        count = len(items)
        right = 20400 if relay else 22050
        centers = ([16700 + i*(right-16700)/(count-1) for i in range(count)]
                   if count > 1 else ([18500 if relay else 19325] if count else []))
        module_x = 21750
        x_n = module_x-90 if relay else centers[-1]-90
        x_l = module_x if relay else centers[-1]
        targets = [x+90 for x, (_, _, needs) in zip(centers, items) if needs]
        if relay:
            targets.append(module_x+110)
        port = ports[int(second)]
        if second and port is None and ports[0] is not None:
            # A single channel fans out from one bus. Never invent a second port.
            port = ports[0]
        if targets and port is not None:
            if second and groups and port == ports[0]:
                wire(7, (port, y_d), (max(targets), y_d))
            else:
                wire(7, (port, 6250), (port, y_d), (max(targets), y_d))
            channel = 2 if second and ports[1] is not None else 1
            text(port + (250 if second else -200), y_d-340,
                 f"DALI总线{channel}\\PRVVP 2*0.75屏蔽线", 165, 170, 1 if second else 3)
        elif targets:
            text(16000, y_d, "DALI 模块待核，未接总线", 160, 1, 4)
        if second:
            # Both secondary rails start downstream of the access hatch.
            for color, x, y, end_x, rail in ((5, 15450, 14100, x_n, y_n), (1, 15200, 13750, x_l, y_l)):
                if not groups:
                    wire(color, (13912.6, y), (x, y))
                wire(color, (x, y), (x, rail), (end_x, rail))
        else:
            wire(5, (13912.6, y_n), (x_n, y_n))
            wire(1, (13912.6, y_l), (x_l, y_l))
        radius = 385
        end = cy - math.sqrt(radius**2-90**2)
        for x, (label, amount, needs) in zip(centers, items):
            b.add_circle(layer, ox+x, cy, radius, color=1)
            text(x, cy, f"{label}\\P({amount})", min(125, 850/(len(amount)+2)), 1)
            wire(5, (x-90, end), (x-90, y_n))
            if relay and not needs:
                wire(1, (x+radius, cy), (module_x-360, cy))
            else:
                wire(1, (x, cy-radius), (x, y_l))
            if needs and port is not None:
                wire(7, (x+90, end), (x+90, y_d))
        if relay:
            block("SCX_MOD_DR_RELAY", module_x, 10850, 16.)
            wire(5, (21660, 10410), (21660, y_n))
            wire(1, (21750, 10410), (21750, y_l))
            if port is not None:
                wire(7, (21860, 10410), (21860, y_d))

    draw_loads(groups)
    draw_loads(secondary, True)

    if slots:
        frame(4950, 4650, 14950, 6750)
        for x, item in zip(xs, slots):
            frame(x-half, 4920, x+half, 6250)
            text(x, 5600, item.label, min(130, half/4), bold=True, width=half*1.85)
    aux = role_x["aux24"]
    gateways = role_x["gateway"]
    if len(aux) == 1 and gateways:
        feeds = [aux[0], *(x-min(220, half*.5) for x in gateways)]
        wire(2, (min(feeds), 3550), (max(feeds), 3550), width=16)
        for x in feeds:
            wire(2, (x, 4920), (x, 3550), width=16)
        text(9800, 3300, "24V辅助供电", 175, 100, 2)

    def spread(count):
        return [19325] if count == 1 else [16600+i*5400/(count-1) for i in range(count)]

    dxs, cxs = spread(len(devices)), spread(len(curtains))
    psus = role_x["knx_psu"]
    eib = len(psus) == 1
    if eib:
        for color, y, shift in ((1, 4150, -70), (7, 3950, 70)):
            taps = [x + shift for x in psus + role_x["dali"] + gateways + role_x["actuator"]]
            targets = [x + shift for x in dxs] + [x + (110 if color == 1 else -110) for x in cxs]
            if len(taps) + len(targets) > 1:
                wire(color, (min(taps), y), (max(taps+targets), y))
                for x in taps:
                    wire(color, (x, 4920), (x, y))
    if not (devices or curtains):
        return
    frame(15700, 920, 22950, 8250)
    title = " / ".join(s for s, enabled in (("KNX 智能面板", panel_counts or cfg.get("reserve_panel_keys")),
                       ("人体存在传感器", raw.get("sensors")), ("智能窗帘电机", curtains)) if enabled)
    text(15900, 7950, title + ("" if eib else "（KNX 电源待核）"), 180, 3, 1, bold=True)
    for (name, label), x in zip(devices, dxs):
        sensor = name == "SCX_PRESENCE_SENSOR"
        scale = 2.2 if sensor else (4.4 if len(devices) <= 3 else 3.8)
        block(name, x, 6150, scale)
        text(x, 7050, label, min(160, 670/max(1, len(devices))), attach=2)
        if eib:
            base = 6150 - (321 if sensor else 60*scale)
            wire(1, (x-70, base), (x-70, 4150))
            wire(7, (x+70, base), (x+70, 3950))
    if curtains:
        text(19325, 1220, "KNX 智能窗帘电机（EIB总线直控 + 预留220V电源）", 175, 3, bold=True)
        for color, sx, sy, dy, delta in ((5, 2450, 9150, 1850, -110), (1, 3050, 9600, 2050, 110)):
            wire(color, (sx, sy), (sx, dy), (cxs[-1]+delta, dy))
        for (name, label), x in zip(curtains, cxs):
            block(name, x, 2900, 2.4)
            text(x, 1680, label, 160, attach=2)
            if eib:
                wire(7, (x-110, 3950), (x-110, 2957))
                wire(1, (x+110, 4150), (x+110, 2957))
            wire(5, (x-110, 1850), (x-110, 2843))
            wire(1, (x+110, 2050), (x+110, 2843))


def core_labels(routes, page):
    meta = routes.get(page + "_loop_meta", {})
    if not {2, 3} <= {m.get("cores") for m in meta.values()}:
        return
    for key, _, path in routes[page + "_loops"]:
        item = meta.get(key) or meta[key.split("_", 1)[0]]
        if item["cores"] in (2, 3):
            yield item["cores"], _longest_seg_mid(path)


def _draw_core_labels(ctx, b, ox, oy, routes, page):
    for cores, (x, y, rot) in core_labels(routes, page):
        px, py = ctx.pt(ox, x, y, oy=oy)
        b.add_mtext("SCX-图例与文字", px - 110 * math.sin(rot), py + 110 * math.cos(rot),
                    f"{cores}芯", height=110., color=140, attach=5, rot=rot)


def p006_legend(ctx, p6_meta, k_range):
    """Only advertise installed wire types, using the same load counts as P002.

    DT6 / single-CCT uses 2-core RVV 2*0.75; DT8 / dual-CCT uses 3-core RVV 3*0.75;
    RGBW uses 5-core RVV 5*1.0.
    """
    has_rgbw5 = any(int(m["cores"]) == 5 for m in p6_meta.values())
    all_items_cores = [int(m.get("cores", 3)) for m in ctx.raw.get("leds_ceiling", [])]
    all_items_cores.extend(
        int(c.get("cores", 3)) if isinstance(c, dict) else 3 for c in ctx.raw.get("chandeliers", [])
    )
    all_items_cores.extend(int(d.get("cores", 2)) for d in ctx.raw.get("decor_lamps", []))
    has_2c = any(c == 2 for c in all_items_cores)
    has_3c = any(c == 3 for c in all_items_cores)

    raw_rows: list[dict] = [
        {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "label": f"空调检修口（{k_range} 驱动位）"}
    ]
    chands = ctx.raw.get("chandeliers", [])
    if chands:
        modes = Counter(chandelier_control(c, ctx.system.control) for c in chands)
        for mode, n in modes.items():
            label = f"调光主吊灯（{n}盏，DALI驱动）" if mode == "DALI" else f"普通开闭灯（{n}盏，{mode}）"
            raw_rows.append({"kind": "block", "block": "SCX_CHANDELIER", "scale": 1.05, "label": label})
    decor = ctx.raw.get("decor_lamps", [])
    n_sconces = sum(1 + len(d.get("extra_pts", [])) for d in decor if str(d.get("kind", "sconce")).strip().lower() == "sconce")
    n_pendants = sum(1 + len(d.get("extra_pts", [])) for d in decor if str(d.get("kind", "sconce")).strip().lower() != "sconce")
    if n_sconces:
        raw_rows.append({"kind": "block", "block": "SCX_WALL_SCONCE", "scale": 1.85, "label": f"24V调光壁灯（{n_sconces}盏，DALI驱动）"})
    if n_pendants:
        raw_rows.append({"kind": "block", "block": "SCX_PENDANT_LAMP", "scale": 1.55, "label": f"24V调光吊灯（{n_pendants}盏，DALI驱动）"})
    if ctx.raw.get("leds_ceiling"):
        has_mag = any(st.get("category") == "magnetic_track" for st in ctx.raw.get("leds_ceiling", []))
        has_film = any(st.get("category") == "luminous_film" for st in ctx.raw.get("leds_ceiling", []))
        led_lbl = "高位/中位/低位灯带 LED"
        if has_mag and has_film:
            led_lbl = "灯带 / 磁吸轨道 / 发光灯膜"
        elif has_mag:
            led_lbl = "吊顶灯带 / 24V磁吸轨道"
        elif has_film:
            led_lbl = "吊顶灯带 / 车库发光灯膜"
        raw_rows.append({"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "label": led_lbl})

    blue_labels = []
    if has_2c and not has_3c:
        blue_labels.append("灯具回路两芯线 RVV 2*0.75" if (decor or chands) else "单色温灯带两芯线 RVV 2*0.75")
    elif has_3c and not has_2c:
        if decor:
            blue_labels.append("装饰灯三芯线 RVV 3*0.75")
        if chands:
            blue_labels.append("吊灯回路线")
        if any(int(m.get("cores", 3)) == 3 for m in ctx.raw.get("leds_ceiling", [])):
            blue_labels.append("双色温灯带三芯线 RVV 3*0.75")
    elif has_2c and has_3c:
        blue_labels.append("回路线 RVV 2*0.75 / RVV 3*0.75")
    if blue_labels:
        raw_rows.append({"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 140, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": " / ".join(blue_labels)})
    if has_rgbw5:
        raw_rows.append({"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 200, "ltype": "Continuous", "ltscale": 0.30, "width": 24.0, "line_x1": 850.0, "line_x2": 2050.0, "label": f"RGBW彩光五芯线 RVV 5*1.0（{ctx.system.rgbw}驱）"})

    n_rows = len(raw_rows)
    top_y = min(11500.0, 1900.0 + (n_rows - 1) * 1350.0) if n_rows > 4 else (7050.0 if has_rgbw5 else 5850.0)
    step = (top_y - 1900.0) / max(1, n_rows - 1) if n_rows > 1 else 0.0
    leg6 = []
    for idx, item in enumerate(raw_rows):
        item["y"] = round(top_y - idx * step, 1)
        leg6.append(item)
    return leg6, has_rgbw5


def _detect_shared_double_line_partitions(
    plan_segs: list[tuple[float, float, float, float]],
    ceil_segs: list[tuple[float, float, float, float]],
    min_len: float = 1000.0,
    min_thick: float = 60.0,
    max_thick: float = 280.0,
) -> list[tuple[float, float, float, float]]:
    """Detect real architectural double-line partition walls present in BOTH floor plan and ceiling plan
    (automatically excludes loose plan-only furniture AND ceil-only recessed ceiling coves!)."""
    if not plan_segs or not ceil_segs:
        return []

    def _extract_ortho(segs: list[tuple[float, float, float, float]]):
        vs = [
            (0.5 * (s[0] + s[2]), min(s[1], s[3]), max(s[1], s[3]))
            for s in segs
            if abs(s[0] - s[2]) < 8.0 and abs(s[3] - s[1]) >= min_len
        ]
        hs = [
            (0.5 * (s[1] + s[3]), min(s[0], s[2]), max(s[0], s[2]))
            for s in segs
            if abs(s[1] - s[3]) < 8.0 and abs(s[2] - s[0]) >= min_len
        ]
        return vs, hs

    p_vs, p_hs = _extract_ortho(plan_segs)
    c_vs, c_hs = _extract_ortho(ceil_segs)

    shared_v = [
        (cx, ca1, ca2) for cx, ca1, ca2 in c_vs
        if any(abs(cx - px) <= 18.0 and (min(ca2, pa2) - max(ca1, pa1)) >= 800.0 for px, pa1, pa2 in p_vs)
    ]
    shared_h = [
        (cy, ca1, ca2) for cy, ca1, ca2 in c_hs
        if any(abs(cy - py) <= 18.0 and (min(ca2, pa2) - max(ca1, pa1)) >= 800.0 for py, pa1, pa2 in p_hs)
    ]

    extra: list[tuple[float, float, float, float]] = []
    used_v: set[int] = set()
    for i in range(len(shared_v)):
        xi, a1, a2 = shared_v[i]
        for j in range(i + 1, len(shared_v)):
            xj, b1, b2 = shared_v[j]
            if min_thick <= abs(xi - xj) <= max_thick and (min(a2, b2) - max(a1, b1)) >= 900.0:
                if i not in used_v:
                    extra.append((xi, a1, xi, a2)); used_v.add(i)
                if j not in used_v:
                    extra.append((xj, b1, xj, b2)); used_v.add(j)
    used_h: set[int] = set()
    for i in range(len(shared_h)):
        yi, a1, a2 = shared_h[i]
        for j in range(i + 1, len(shared_h)):
            yj, b1, b2 = shared_h[j]
            if min_thick <= abs(yi - yj) <= max_thick and (min(a2, b2) - max(a1, b1)) >= 900.0:
                if i not in used_h:
                    extra.append((a1, yi, a2, yi)); used_h.add(i)
                if j not in used_h:
                    extra.append((b1, yj, b2, yj)); used_h.add(j)
    return extra


def _extract_cove_only_borders(
    plan_segs: list[tuple[float, float, float, float]],
    ceil_segs: list[tuple[float, float, float, float]],
    min_len: float = 1400.0,
) -> tuple[list[tuple[float, float, float, float]], list[tuple[float, float, float, float]]]:
    """Extract ceiling-only recessed tray/cove border segments (present in ceil_segs, absent from plan_segs)."""
    if not ceil_segs:
        return [], []
    p_vs = [(0.5 * (s[0] + s[2]), min(s[1], s[3]), max(s[1], s[3])) for s in (plan_segs or []) if abs(s[0] - s[2]) < 8.0 and abs(s[3] - s[1]) >= 400.0]
    p_hs = [(0.5 * (s[1] + s[3]), min(s[0], s[2]), max(s[0], s[2])) for s in (plan_segs or []) if abs(s[1] - s[3]) < 8.0 and abs(s[2] - s[0]) >= 400.0]
    cove_v: list[tuple[float, float, float, float]] = []
    cove_h: list[tuple[float, float, float, float]] = []
    for s in ceil_segs:
        if (s[:2], s[2:]) in getattr(ceil_segs, "curves", {}):
            continue
        if abs(s[0] - s[2]) < 8.0 and abs(s[3] - s[1]) >= min_len:
            cx, a1, a2 = 0.5 * (s[0] + s[2]), min(s[1], s[3]), max(s[1], s[3])
            if not any(abs(cx - px) <= 30.0 and (min(a2, pa2) - max(a1, pa1)) >= 600.0 for px, pa1, pa2 in p_vs):
                cove_v.append((cx, a1, cx, a2))
        elif abs(s[1] - s[3]) < 8.0 and abs(s[2] - s[0]) >= min_len:
            cy, a1, a2 = 0.5 * (s[1] + s[3]), min(s[0], s[2]), max(s[0], s[2])
            if not any(abs(cy - py) <= 30.0 and (min(a2, pa2) - max(a1, pa1)) >= 600.0 for py, pa1, pa2 in p_hs):
                cove_h.append((a1, cy, a2, cy))
    return cove_v, cove_h


def compute_p008_complete_dims(
    fixtures: list[tuple[float, float]],
    wall_segs: list[tuple[float, float, float, float]],
    plan_s: float = 1.0,
    plan_segs: list[tuple[float, float, float, float]] | None = None,
    ceil_segs: list[tuple[float, float, float, float]] | None = None,
    wall_source: str = "wall_segments",
    fixture_extents: list[tuple[float, float, float, float]] | None = None,
) -> tuple[list[dict], dict]:
    """Compute human-calibrated v3.3.4 P008 closed wall-to-wall X & Y lighting dimensions for native AutoCAD DIMENSIONs.

    Features:
      - Closed wall-to-wall continuous collinear chains (Wall_A -> L0 -> ... -> Lk -> Wall_B) for site self-check
      - Tray/cove inner-border anchoring for fixtures centered strictly inside a closed recessed ceiling tray
      - Doorway bridging (including short >=120mm jambs) so lamps never chain across room doorways
      - Automatic narrow-segment (<450mm) alternate-side text stagger (zero '350350' crowding!)
    """
    inv_scale = dimension_factor(plan_s)
    n_fix = len(fixtures)
    if n_fix == 0:
        return [], {"total_fixtures": 0, "total_dims": 0, "text_overlaps": 0, "line_text_hits": 0,
                    **dimension_evidence([], [], [], [], [], [], [], [], [], wall_source)}

    partitions = _detect_shared_double_line_partitions(plan_segs or [], ceil_segs or [])
    # Unconfirmed extensions remain barriers, never measurement targets.
    runs, _ = confirmed_partitions(partitions, plan_segs or []) if wall_segs and partitions else ((), ())
    all_walls = [*wall_segs, *sorted(runs)]
    barriers = [*wall_segs, *partitions]

    v_walls = [s for s in [*merge_colinear_walls(wall_segs, 0), *(s for s in sorted(runs) if abs(s[0] - s[2]) < 8.0)] if abs(s[3] - s[1]) >= 240.0]
    h_walls = [s for s in [*merge_colinear_walls(wall_segs, 1), *(s for s in sorted(runs) if abs(s[1] - s[3]) < 8.0)] if abs(s[2] - s[0]) >= 240.0]
    v_jambs = [s for s in [*merge_colinear_walls(wall_segs, 0), *(s for s in partitions if abs(s[0] - s[2]) < 8.0)] if abs(s[3] - s[1]) >= 120.0]
    h_jambs = [s for s in [*merge_colinear_walls(wall_segs, 1), *(s for s in partitions if abs(s[1] - s[3]) < 8.0)] if abs(s[2] - s[0]) >= 120.0]
    cove_v, cove_h = _extract_cove_only_borders(plan_segs or [], ceil_segs or [])

    rings = list(_closed_trays(cove_h, cove_v, plan_segs or [], ceil_segs or []))

    def _bridge_v(ws: list[tuple[float, float, float, float]], max_door: float = 1150.0):
        out = list(ws)
        norm = [(0.5 * (s[0] + s[2]), min(s[1], s[3]), max(s[1], s[3])) for s in ws]
        for i in range(len(norm)):
            xi, a1, a2 = norm[i]
            for j in range(i + 1, len(norm)):
                xj, b1, b2 = norm[j]
                if abs(xi - xj) <= 45.0:
                    gap = max(b1 - a2, a1 - b2)
                    if 50.0 <= gap <= max_door:
                        lo, hi = (a2, b1) if b1 > a2 else (b2, a1)
                        xm = 0.5 * (xi + xj)
                        out.append((xm, lo, xm, hi))
        return out

    def _bridge_h(ws: list[tuple[float, float, float, float]], max_door: float = 1150.0):
        out = list(ws)
        norm = [(0.5 * (s[1] + s[3]), min(s[0], s[2]), max(s[0], s[2])) for s in ws]
        for i in range(len(norm)):
            yi, a1, a2 = norm[i]
            for j in range(i + 1, len(norm)):
                yj, b1, b2 = norm[j]
                if abs(yi - yj) <= 45.0:
                    gap = max(b1 - a2, a1 - b2)
                    if 50.0 <= gap <= max_door:
                        lo, hi = (a2, b1) if b1 > a2 else (b2, a1)
                        ym = 0.5 * (yi + yj)
                        out.append((lo, ym, hi, ym))
        return out

    v_barriers = _bridge_v(v_jambs)
    h_barriers = _bridge_h(h_jambs)

    def crosses_v_wall(x1: float, x2: float, y: float, pad_x: float = 65.0, include_doors: bool = False) -> bool:
        lo, hi = min(x1, x2) + pad_x, max(x1, x2) - pad_x
        if lo >= hi:
            return False
        for wx, wy1, _, wy2 in (v_barriers if include_doors else v_walls):
            if lo < wx < hi and min(wy1, wy2) - 25.0 <= y <= max(wy1, wy2) + 25.0:
                return True
        return False

    def crosses_h_wall(y1: float, y2: float, x: float, pad_y: float = 65.0, include_doors: bool = False) -> bool:
        lo, hi = min(y1, y2) + pad_y, max(y1, y2) - pad_y
        if lo >= hi:
            return False
        for wx1, wy, wx2, _ in (h_barriers if include_doors else h_walls):
            if lo < wy < hi and min(wx1, wx2) - 25.0 <= x <= max(wx1, wx2) + 25.0:
                return True
        return False

    def is_inside_ceiling_tray(fx: float, fy: float) -> tuple[bool, float | None, float | None]:
        if not cove_v or not cove_h:
            return False, None, None
        c_l = [wx for wx, wy1, _, wy2 in cove_v if wy1 <= fy <= wy2 and 250.0 <= (fx - wx) <= 4200.0 and not crosses_v_wall(wx, fx, fy, include_doors=True)]
        c_r = [wx for wx, wy1, _, wy2 in cove_v if wy1 <= fy <= wy2 and 250.0 <= (wx - fx) <= 4200.0 and not crosses_v_wall(wx, fx, fy, include_doors=True)]
        c_t = [wy for wx1, wy, wx2, _ in cove_h if wx1 <= fx <= wx2 and COVE_MIN_Y <= (wy - fy) <= 2600.0 and not crosses_h_wall(wy, fy, fx, include_doors=True)]
        c_b = [wy for wx1, wy, wx2, _ in cove_h if wx1 <= fx <= wx2 and COVE_MIN_Y <= (fy - wy) <= 2600.0 and not crosses_h_wall(wy, fy, fx, include_doors=True)]
        # At a chamfer the horizontal ray can hit a diagonal instead of the
        # vertical side. Only borrow a horizontal datum of the containing face.
        if not (c_l and c_r):
            for ring in rings:
                # At the apex of an odd subdivision a true arc has an
                # axis-aligned chord. Only accept caps of this enclosing ring.
                if not _contains(ring, (fx, fy)):
                    continue
                if not (any(abs(a-c) > 1.0 and abs(b-d) > 1.0 and min(b,d) <= fy <= max(b,d)
                            for (a,b), (c,d) in ring)
                        or any(min(b,d) <= fy <= max(b,d) for (_, b), (_, d), bulge
                               in getattr(ring, "caps", ()) if bulge)):
                    continue
                top = min((h for h in c_t if _on_tray(ring, (fx, h))), default=None)
                bottom = max((h for h in c_b if _on_tray(ring, (fx, h))), default=None)
                if top is not None or bottom is not None:
                    return True, top, bottom
        if c_l and c_r and c_t and c_b:
            near_t, near_b = min(c_t), max(c_b)
            t_outer = max(y for y in c_t if y <= near_t + COVE_TIER_MM)
            b_outer = min(y for y in c_b if y >= near_b - COVE_TIER_MM)
            return True, t_outer, b_outer
        return False, None, None

    structural = [merge_colinear_walls(wall_segs, axis) for axis in (0, 1)]

    def jamb(point, axis, sign, *, long_chain=False):
        # Only actual segment ends qualify. Never anchor to a virtual bridge.
        a, b = point[axis], point[1-axis]
        crossing = crosses_h_wall if axis else crosses_v_wall
        ends = []
        for s in structural[axis]:
            lo, hi = sorted((s[1-axis], s[3-axis]))
            tip = s[axis]
            d = sign * (tip-a)
            if hi-lo < 240 or abs(tip-s[axis+2]) > .01 or not 50 <= d <= 6800:
                continue
            if (d > 2600) != long_chain or lo <= b <= hi:
                continue
            edge = hi if hi < b else lo
            if abs(edge-b) <= 1150 and not crossing(a, tip, b, include_doors=True):
                ends.append((tip, edge))
        # Match cofacial jambs at the same tolerance as merged walls. Keep
        # the measured endpoint, never a rounded or averaged anchor.
        choices = []
        ordered = sorted(ends)
        for i, (tip, edge) in enumerate(ordered):
            for other, opposite in ordered[i+1:]:
                if other - tip > .01 + 1e-9:
                    break
                if not (min(edge, opposite) < b < max(edge, opposite)
                        and 50 <= abs(edge-opposite) <= 1150):
                    continue
                chosen, lateral = min(((tip, edge), (other, opposite)), key=lambda e: abs(e[1]-b))
                choices.append((abs(a-chosen), abs(lateral-b), chosen, lateral))
        if choices:
            d, _, tip, edge = min(choices)
            return tip, d, edge, 1 if long_chain else 2
        return None

    def nearest(point, axis, sign, *, isolated=False):
        a, b = point[axis], point[1-axis]
        crossing = crosses_h_wall if axis else crosses_v_wall
        direct = None
        for tier, (span, limit) in enumerate(((110., 6800.), (WALL_RETURN_MM, 3600.), (1400., 6800.)), 1):
            candidates = []
            for seg in (h_walls if axis else v_walls):
                tip = seg[axis]
                d = sign * (tip-a)
                if not 50 <= d <= limit:
                    continue
                lo, hi = sorted((seg[1-axis], seg[3-axis]))
                if lo-span <= b <= hi+span and not crossing(a, tip, b, include_doors=True):
                    anchor = min(max(b, lo), hi)
                    if tier == 2 and isolated and abs(anchor-b) > 1.0:
                        across = crosses_v_wall if axis else crosses_h_wall
                        if (across(b, anchor, a, 10.0, include_doors=True)
                                or across(b, anchor, tip, 10.0, include_doors=True)):
                            continue
                    candidates.append((d, abs(anchor-b), tip, anchor))
            if candidates:
                d, _, tip, anchor = min(candidates)
                result = (tip, d, anchor, tier)
                if tier == 1 and isolated and d > 2600:
                    direct = result
                    continue
                if direct and _wall_rank(result) >= _wall_rank(direct):
                    return direct
                return result
            if tier == 2:
                if direct:
                    return direct
                fallback = jamb(point, axis, sign)
                if fallback:
                    return fallback
        return None

    def nearest_v_wall(fx, fy, side):
        return nearest((fx, fy), 0, -1 if side == "L" else 1, isolated=True)

    def nearest_h_wall(fx, fy, side):
        return nearest((fx, fy), 1, -1 if side == "B" else 1, isolated=True)

    def _wall_rank(res: tuple[float, float, float, int], bias: float = 0.0) -> float:
        return res[1] + (0.0 if res[3] == 1 else (1150.0 if res[3] == 2 else 2800.0)) + bias

    indexed = list(enumerate(fixtures))
    rows: list[list[tuple[int, tuple[float, float]]]] = []
    for item in sorted(indexed, key=lambda t: (t[1][1], t[1][0])):
        if not rows or abs(item[1][1] - rows[-1][0][1][1]) > VISUAL_MM:
            rows.append([item])
        else:
            rows[-1].append(item)

    h_chains: list[list[tuple[int, tuple[float, float]]]] = []
    for row in rows:
        row.sort(key=lambda t: t[1][0])
        cur = [row[0]]
        for nxt in row[1:]:
            p0, p1 = cur[-1][1], nxt[1]
            if (p1[0] - p0[0]) <= 3600.0 and not crosses_v_wall(p0[0], p1[0], 0.5 * (p0[1] + p1[1]), include_doors=True):
                cur.append(nxt)
            else:
                h_chains.append(cur); cur = [nxt]
        h_chains.append(cur)

    cols: list[list[tuple[int, tuple[float, float]]]] = []
    for item in sorted(indexed, key=lambda t: (t[1][0], t[1][1])):
        if not cols or abs(item[1][0] - cols[-1][0][1][0]) > VISUAL_MM:
            cols.append([item])
        else:
            cols[-1].append(item)

    v_chains: list[list[tuple[int, tuple[float, float]]]] = []
    for col in cols:
        col.sort(key=lambda t: t[1][1])
        cur = [col[0]]
        for nxt in col[1:]:
            p0, p1 = cur[-1][1], nxt[1]
            if (p1[1] - p0[1]) <= 3600.0 and not crosses_h_wall(p0[1], p1[1], 0.5 * (p0[0] + p1[0]), include_doors=True):
                cur.append(nxt)
            else:
                v_chains.append(cur); cur = [nxt]
        v_chains.append(cur)

    # F02: retain the visual rows for layout, but a shared measurement must
    # have exactly the same ordinate in the same uninterrupted transverse chain.
    def projections(chains, axis):
        groups = {}
        for cid, chain in enumerate(chains):
            for i, point in chain:
                groups.setdefault((cid, point[axis]), []).append((i, point))
        return list(groups.values())

    x_columns = projections(v_chains, 0)
    y_rows = projections(h_chains, 1)
    fix_to_hc = {idx_f: cid for cid, ch in enumerate(y_rows) for idx_f, _ in ch}
    fix_to_vc = {idx_f: cid for cid, ch in enumerate(x_columns) for idx_f, _ in ch}

    TH_SHEET = 165.0  # Matches DIMSTYLE '睿光标注' (DIMTXT=5.5 * DIMSCALE=30 = 165mm, ~2.6mm on A3)
    TXT_OFF = 112.0 * inv_scale
    if fixture_extents is None:
        fixture_extents = [(105.0 * inv_scale,) * 4] * n_fix
    fix_boxes = [(x-l, y-b, x+r, y+t) for (x, y), (l, b, r, t)
                 in zip(fixtures, fixture_extents, strict=True)]
    tick = 0.5 * 1.6 * 30.0 * inv_scale  # half the nominal _ArchTick size
    text_boxes: list[tuple[float, float, float, float]] = []
    dim_lines_h: list[tuple[float, float, float]] = []
    dim_lines_v: list[tuple[float, float, float]] = []

    def _ov(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
        return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]

    def text_box_for(orient: str, tx: float, ty: float, val: str, th: float = TH_SHEET) -> tuple[float, float, float, float]:
        k = inv_scale
        # The Standard font in a plotted native dimension has an em box
        # about 1.40 × DIMTXT and a digit advance of 0.78 × DIMTXT.
        hl, hh = (0.39 * len(val) + 0.16) * th * k, 0.74 * th * k
        return (tx - hl, ty - hh, tx + hl, ty + hh) if orient == "H" else (tx - hh, ty - hl, tx + hh, ty + hl)

    def box_penalty(bx: tuple[float, float, float, float], anchor_xy: tuple[float, float] | None = None) -> float:
        pen = 0.0
        for tb in text_boxes:
            if _ov(bx, tb):
                pen += 12000.0
        for fb in fix_boxes:
            if _ov(bx, fb):
                pen += 350.0
        if anchor_xy is not None:
            cx, cy = 0.5 * (bx[0] + bx[2]), 0.5 * (bx[1] + bx[3])
            if crosses_v_wall(anchor_xy[0], cx, cy, pad_x=10.0):
                pen += 800.0
            if crosses_h_wall(anchor_xy[1], cy, cx, pad_y=10.0):
                pen += 800.0
        for wx, wy1, _, wy2 in v_walls:
            if bx[0] < wx < bx[2] and bx[1] < max(wy1, wy2) and bx[3] > min(wy1, wy2):
                pen += 70.0
        for wx1, wy, wx2, _ in h_walls:
            if bx[1] < wy < bx[3] and bx[0] < max(wx1, wx2) and bx[2] > min(wx1, wx2):
                pen += 70.0
        # Reserve the full font box against other labels, but only the
        # printed glyphs against lines (the em box includes whitespace).
        pad = 0.16 * TH_SHEET * inv_scale
        for dx1, dx2, dy in dim_lines_h:
            if bx[1]+pad < dy < bx[3]-pad and bx[0] < max(dx1, dx2) and bx[2] > min(dx1, dx2):
                pen += 140.0
        for dy1, dy2, dx in dim_lines_v:
            if bx[0]+pad < dx < bx[2]-pad and bx[1] < max(dy1, dy2) and bx[3] > min(dy1, dy2):
                pen += 140.0
        return pen

    def line_penalty_h(x1: float, x2: float, ly: float, y_base: float) -> float:
        pen = 0.0
        lo, hi = min(x1, x2), max(x1, x2)
        if crosses_h_wall(y_base, ly, 0.5 * (lo + hi), pad_y=20.0, include_doors=True):
            pen += 750.0
        for wx1, wy, wx2, _ in h_walls:
            if abs(wy - ly) < 75.0 and lo < max(wx1, wx2) and hi > min(wx1, wx2):
                pen += 300.0
        for box in fix_boxes:
            if _ov((lo-tick, ly-tick, hi+tick, ly+tick), box):
                pen += 250.0
        for box in text_boxes:
            if _ov((lo-tick, ly-tick, hi+tick, ly+tick), box):
                pen += 350.0
        for dx1, dx2, dy in dim_lines_h:
            if abs(dy - ly) < 120.0 and lo < max(dx1, dx2) and hi > min(dx1, dx2):
                pen += 250.0
        return pen

    def line_penalty_v(y1: float, y2: float, lx: float, x_base: float) -> float:
        pen = 0.0
        lo, hi = min(y1, y2), max(y1, y2)
        if crosses_v_wall(x_base, lx, 0.5 * (lo + hi), pad_x=20.0, include_doors=True):
            pen += 750.0
        for wx, wy1, _, wy2 in v_walls:
            if abs(wx - lx) < 75.0 and lo < max(wy1, wy2) and hi > min(wy1, wy2):
                pen += 300.0
        for box in fix_boxes:
            if _ov((lx-tick, lo-tick, lx+tick, hi+tick), box):
                pen += 250.0
        for box in text_boxes:
            if _ov((lx-tick, lo-tick, lx+tick, hi+tick), box):
                pen += 350.0
        for dy1, dy2, dx in dim_lines_v:
            if abs(dx - lx) < 120.0 and lo < max(dy1, dy2) and hi > min(dy1, dy2):
                pen += 250.0
        return pen

    dims: list[dict] = []
    cov_x: set[int] = set()
    cov_y: set[int] = set()

    def extra_positions(axis, x, y, value, initial):
        # Dense rows: only expand the search when every standard position
        # hits existing text. Offsets are specified in sheet millimetres.
        if all(any(_ov(text_box_for(axis, *p, value), b) for b in text_boxes) for p in initial):
            for sign in (-1, 1):
                for off in (1.0, 2.2, 3.4, 4.6):
                    for shift in (-440, -330, -165, 165, 330, 440):
                        along, normal = shift * inv_scale, sign * off * TXT_OFF
                        initial.append((x + along, y + normal) if axis == "H" else (x + normal, y + along))

    def length_mm(value):
        raw = abs(value)
        if 0 < raw < 1:
            # Preserve a real short span and never print a zero dimension.
            size = round(raw, 8)
            if not size:
                raise ValueError("[F02] sub-precision fixture spacing")
            return 1 if size == 1.0 else size
        # Native DIMDEC=0 rounds positive half millimetres up. Discard
        # cancellation noise at the same precision used for sub-mm spans.
        return math.floor(round(raw, 8) + 0.5)

    def emit_h_segs(segs_x: list[tuple[float, float, float, float, bool]], y_base: float) -> None:
        clean_segs = [s for s in segs_x if s[2] != s[0]]
        if not clean_segs:
            return
        ax1, ax2 = min(min(s[0], s[2]) for s in clean_segs), max(max(s[0], s[2]) for s in clean_segs)
        best_off, best_sc = 220.0, 1e12
        for cand_off in (220.0, -220.0, 340.0, -340.0, 480.0, -480.0, 620.0, -620.0):
            ly_t = y_base + cand_off
            sc = abs(cand_off) * 0.08 + line_penalty_h(ax1, ax2, ly_t, y_base)
            for idx_s, (x1, _, x2, _, _) in enumerate(clean_segs):
                d = length_mm(x2 - x1)
                mx = 0.5 * (x1 + x2)
                ty = ly_t + (TXT_OFF if not (d < 450 and idx_s % 2 == 1) else -TXT_OFF)
                sc += box_penalty(text_box_for("H", mx, ty, str(d)), (mx, ly_t))
            if sc < best_sc:
                best_sc, best_off = sc, cand_off
        ly = y_base + best_off
        dim_lines_h.append((ax1, ax2, ly))
        for idx_s, (x1, y1, x2, y2, is_w) in enumerate(clean_segs):
            d = length_mm(x2 - x1)
            val, mx = (f"{d:.8f}".rstrip("0") if d < 1 else str(d)), 0.5 * (x1 + x2)
            default_pt = (mx, ly + TXT_OFF)
            cpts = [
                default_pt, (mx, ly - TXT_OFF),
                (mx, ly + 3.4 * TXT_OFF), (mx, ly - 3.4 * TXT_OFF),
                (mx, ly + 2.2 * TXT_OFF), (mx, ly - 2.2 * TXT_OFF),
                (mx + 180.0, ly + TXT_OFF), (mx - 180.0, ly + TXT_OFF),
                (mx + 180.0, ly - TXT_OFF), (mx - 180.0, ly - TXT_OFF),
            ]
            extra_positions("H", mx, ly, val, cpts)
            prefer_alt = (d < 450 and idx_s % 2 == 1)
            tx, ty = min(
                cpts,
                key=lambda pt: box_penalty(text_box_for("H", pt[0], pt[1], val), (mx, ly))
                + 0.12 * abs(pt[0] - mx) + 0.04 * abs(pt[1] - ly)
                + (25.0 if (prefer_alt and pt[1] > ly) else (12.0 if ((not prefer_alt) and pt[1] < ly) else 0.0)),
            )
            custom_txt = (abs(tx - default_pt[0]) > 5.0 or abs(ty - default_pt[1]) > 5.0)
            text_boxes.append(text_box_for("H", tx, ty, val))
            dims.append({
                "orient": "H", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "line_coord": ly, "tx": tx, "ty": ty, "custom_txt": custom_txt,
                "val": val, "h": TH_SHEET, "is_wall": is_w,
            })

    def emit_v_segs(segs_y: list[tuple[float, float, float, float, bool]], x_base: float) -> None:
        clean_segs = [s for s in segs_y if s[3] != s[1]]
        if not clean_segs:
            return
        ay1, ay2 = min(min(s[1], s[3]) for s in clean_segs), max(max(s[1], s[3]) for s in clean_segs)
        best_off, best_sc = -230.0, 1e12
        for cand_off in (-230.0, 230.0, -360.0, 360.0, -500.0, 500.0, -640.0, 640.0):
            lx_t = x_base + cand_off
            sc = abs(cand_off) * 0.08 + line_penalty_v(ay1, ay2, lx_t, x_base)
            for idx_s, (_, y1, _, y2, _) in enumerate(clean_segs):
                d = length_mm(y2 - y1)
                my = 0.5 * (y1 + y2)
                tx = lx_t + (-TXT_OFF if not (d < 450 and idx_s % 2 == 1) else TXT_OFF)
                sc += box_penalty(text_box_for("V", tx, my, str(d)), (lx_t, my))
            if sc < best_sc:
                best_sc, best_off = sc, cand_off
        lx = x_base + best_off
        dim_lines_v.append((ay1, ay2, lx))
        for idx_s, (x1, y1, x2, y2, is_w) in enumerate(clean_segs):
            d = length_mm(y2 - y1)
            val, my = (f"{d:.8f}".rstrip("0") if d < 1 else str(d)), 0.5 * (y1 + y2)
            default_pt = (lx - TXT_OFF, my)
            cpts = [
                default_pt, (lx + TXT_OFF, my),
                (lx - 3.4 * TXT_OFF, my), (lx + 3.4 * TXT_OFF, my),
                (lx - 2.2 * TXT_OFF, my), (lx + 2.2 * TXT_OFF, my),
                (lx - TXT_OFF, my + 180.0), (lx - TXT_OFF, my - 180.0),
                (lx + TXT_OFF, my + 180.0), (lx + TXT_OFF, my - 180.0),
            ]
            extra_positions("V", lx, my, val, cpts)
            prefer_alt = (d < 450 and idx_s % 2 == 1)
            tx, ty = min(
                cpts,
                key=lambda pt: box_penalty(text_box_for("V", pt[0], pt[1], val), (lx, my))
                + 0.12 * abs(pt[1] - my) + 0.04 * abs(pt[0] - lx)
                + (25.0 if (prefer_alt and pt[0] < lx) else (12.0 if ((not prefer_alt) and pt[0] > lx) else 0.0)),
            )
            custom_txt = (abs(tx - default_pt[0]) > 5.0 or abs(ty - default_pt[1]) > 5.0)
            text_boxes.append(text_box_for("V", tx, ty, val))
            dims.append({
                "orient": "V", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                "line_coord": lx, "tx": tx, "ty": ty, "custom_txt": custom_txt,
                "val": val, "h": TH_SHEET, "is_wall": is_w,
            })

    # Phase 1: Multi-lamp horizontal chains (CLOSED BOTH WALLS: Wall_L -> L0 -> ... -> Lk -> Wall_R)
    corners = [list(structural_corners(wall_segs, axis)) for axis in (0, 1)]

    caps = [list(wall_caps(wall_segs, axis)) for axis in (0, 1)]

    def outer_return(corner, point, axis):
        # A projecting corner turns away from the lamp. Require the same
        # long wall face in both views AND a ceiling stroke on that datum
        # under the lamp. Dimension to the actual corner, never to a gap.
        cross = 1 - axis
        level, end, lamp = corner[axis], corner[cross], point[cross]

        def spans(lines):
            for seg in lines:
                if (abs(seg[axis] - level) <= JOIN_MM and abs(seg[axis+2] - level) <= JOIN_MM
                        and abs(seg[cross] - seg[cross+2]) >= 240):
                    yield tuple(sorted((seg[cross], seg[cross+2])))

        ceiling = set(spans(ceil_segs or ()))
        shared = ceiling.intersection(spans(plan_segs or ()))
        if not any(end in face and face in shared for face in spans(wall_segs)):
            return False
        return any(lo <= lamp <= hi and max(lo-end, end-hi) <= 110 for lo, hi in ceiling)

    def corner_end(point, axis, sign):
        # Use only a visible, measured end of an adjoining structural wall.
        # The source wall must run past the fixture, with a real return.
        a, b = point[axis], point[1-axis]
        choices = []
        parallel, across = (crosses_v_wall, crosses_h_wall) if axis == 0 else (crosses_h_wall, crosses_v_wall)
        for cap in caps[axis]:
            tip = (cap[axis] + cap[axis+2])/2
            distance = sign*(tip-a)
            lo, hi = sorted((cap[1-axis], cap[3-axis]))
            if lo <= b <= hi and 50 <= distance <= 2600 and not parallel(a, tip, b, include_doors=True):
                choices.append((distance, tip, distance, b, 1))
        outer = []
        for corner, other in corners[axis]:
            tip, lateral = corner[axis], corner[1-axis]
            distance, offset = sign*(tip-a), abs(lateral-b)
            if (50 <= distance <= 2600 and offset <= 1150
                    and not parallel(a, tip, b, include_doors=True)
                    and not across(b, lateral, a, include_doors=True)
                    and not across(b, lateral, tip, include_doors=True)):
                if sign*(other[axis]-a) <= 0:
                    choices.append((distance+offset, tip, distance, lateral, 1))
                elif outer_return(corner, point, axis):
                    outer.append((distance+offset, tip, distance, lateral, 1))
        if not choices:
            choices = outer
        return min(choices)[1:] if choices else None

    def chain_ends(first, last, axis):
        # Resolve each side independently. The signature must contain only
        # references that will actually be emitted, including recovered caps.
        def recover(point, sign, wall):
            if wall and (wall[3] == 1 or (wall[3] == 2 and wall[1] <= 2600)):
                return wall
            return corner_end(point, axis, sign) or jamb(point, axis, sign, long_chain=True)

        left, right = nearest(first, axis, -1), nearest(last, axis, 1)
        a, b = recover(first, -1, left), recover(last, 1, right)
        if a or b:
            return a, b
        # With only weak candidates, keep one measured end, never both.
        if left and (not right or _wall_rank(left) <= _wall_rank(right)):
            return left, None
        return None, right

    drawn_h_ys: dict[tuple, list[float]] = {}
    for ch in sorted([c for c in h_chains if len(c) >= 2], key=lambda c: -c[0][1][1]):
        vc_sig = tuple(fix_to_vc[i] for i, _ in ch)
        y_base = sum(p[1] for _, p in ch) / len(ch)
        p_first, p_last = ch[0][1], ch[-1][1]
        wl, wr = chain_ends(p_first, p_last, 0)
        # L-shaped rooms can share lamp columns while their wall ends differ.
        vc_sig = (vc_sig, wl[0] if wl else None, wr[0] if wr else None)
        if any(abs(py - y_base) <= 2400.0 for py in drawn_h_ys.get(vc_sig, [])):
            cov_x.update(i for i, _ in ch)
            continue
        segs_x: list[tuple[float, float, float, float, bool]] = []
        if wl:
            segs_x.append((wl[0], wl[2], p_first[0], p_first[1], True))
        for a, b in zip(ch, ch[1:]):
            segs_x.append((a[1][0], a[1][1], b[1][0], b[1][1], False))
        if wr:
            segs_x.append((p_last[0], p_last[1], wr[0], wr[2], True))
        emit_h_segs(segs_x, y_base)
        drawn_h_ys.setdefault(vc_sig, []).append(y_base)
        cov_x.update(i for i, _ in ch)

    for ch in x_columns:
        if any(i in cov_x for i, _ in ch):
            cov_x.update(i for i, _ in ch)

    # Phase 2: Remaining vertical columns / isolated lamps get closed wall-to-wall (centered) or single wall-wash X
    for ch in x_columns:
        if all(i in cov_x for i, _ in ch):
            continue
        best_idx, best_sc = 0, 1e12
        for ci, (_, (fx, fy)) in enumerate(ch):
            wl, wr = nearest_v_wall(fx, fy, "L"), nearest_v_wall(fx, fy, "R")
            sc = min(_wall_rank(wl) if wl else 1e9, _wall_rank(wr) if wr else 1e9)
            if sc < best_sc:
                best_sc, best_idx = sc, ci
        _, (fx, fy) = ch[best_idx]
        wl, wr = nearest_v_wall(fx, fy, "L"), nearest_v_wall(fx, fy, "R")
        segs_x = []
        if wl and wr and wl[3] == 1 and wr[3] == 1 and wl[1] <= 2200.0 and wr[1] <= 2200.0 and min(wl[1], wr[1]) > 520.0:
            segs_x.extend([(wl[0], wl[2], fx, fy, True), (fx, fy, wr[0], wr[2], True)])
        else:
            use_left = (_wall_rank(wl, 0. if wl[3] == wr[3] else -150.) <= _wall_rank(wr)) if (wl and wr) else bool(wl)
            if use_left and wl:
                segs_x.append((wl[0], wl[2], fx, fy, True))
            elif wr:
                segs_x.append((fx, fy, wr[0], wr[2], True))
        if segs_x:
            emit_h_segs(segs_x, fy)
            cov_x.update(i for i, _ in ch)

    # Phase 3: Multi-lamp vertical chains (CLOSED TOP-TO-BOTTOM, using tray cove for tray-interior centered lamps!)
    drawn_v_xs: dict[tuple, list[float]] = {}
    for ch in sorted([c for c in v_chains if len(c) >= 2], key=lambda c: c[0][1][0]):
        hc_sig = tuple(fix_to_hc[i] for i, _ in ch)
        x_base = sum(p[0] for _, p in ch) / len(ch)
        p_bot, p_top = ch[0][1], ch[-1][1]
        _, cove_ty, _ = is_inside_ceiling_tray(p_top[0], p_top[1])
        _, _, cove_by = is_inside_ceiling_tray(p_bot[0], p_bot[1])
        wb, wt = chain_ends(p_bot, p_top, 1)
        if cove_by is not None or cove_ty is not None:
            bottom, top = tray_datums(ch, cove_by, cove_ty, rings, cove_h, crosses_h_wall)
            if (bottom is not None and top is not None) or (wb and wt):
                cove_by, cove_ty = bottom, top
        top_anc = (p_top[0], cove_ty) if cove_ty is not None else ((wt[2], wt[0]) if wt else None)
        bot_anc = (p_bot[0], cove_by) if cove_by is not None else ((wb[2], wb[0]) if wb else None)

        hc_sig = (hc_sig, bot_anc[1] if bot_anc else None, top_anc[1] if top_anc else None)
        if any(abs(px - x_base) <= 2400.0 for px in drawn_v_xs.get(hc_sig, [])):
            cov_y.update(i for i, _ in ch)
            continue
        segs_y: list[tuple[float, float, float, float, bool]] = []
        if bot_anc:
            segs_y.append((bot_anc[0], bot_anc[1], p_bot[0], p_bot[1], True))
        for a, b in zip(ch, ch[1:]):
            segs_y.append((a[1][0], a[1][1], b[1][0], b[1][1], False))
        if top_anc:
            segs_y.append((p_top[0], p_top[1], top_anc[0], top_anc[1], True))
        emit_v_segs(segs_y, x_base)
        drawn_v_xs.setdefault(hc_sig, []).append(x_base)
        cov_y.update(i for i, _ in ch)

    for ch in y_rows:
        if any(i in cov_y for i, _ in ch):
            cov_y.update(i for i, _ in ch)

    # Phase 4: Remaining horizontal rows / isolated lamps get closed wall-to-wall or single wall-wash Y
    for ch in y_rows:
        if all(i in cov_y for i, _ in ch):
            continue
        best_idx, best_sc = 0, 1e12
        for ci, (_, (fx, fy)) in enumerate(ch):
            wt, wb = nearest_h_wall(fx, fy, "T"), nearest_h_wall(fx, fy, "B")
            sc = min(_wall_rank(wt) if wt else 1e9, _wall_rank(wb) if wb else 1e9)
            if sc < best_sc:
                best_sc, best_idx = sc, ci
        _, (fx, fy) = ch[best_idx]
        wt, wb = nearest_h_wall(fx, fy, "T"), nearest_h_wall(fx, fy, "B")
        segs_y = []
        if wt and wb and wt[3] == 1 and wb[3] == 1 and wt[1] <= 2400.0 and wb[1] <= 2400.0 and min(wt[1], wb[1]) > 420.0:
            segs_y.extend([(wb[2], wb[0], fx, fy, True), (fx, fy, wt[2], wt[0], True)])
        else:
            use_top = (_wall_rank(wt, 0. if wt[3] == wb[3] else -150.) <= _wall_rank(wb)) if (wt and wb) else bool(wt)
            if use_top and wt:
                segs_y.append((fx, fy, wt[2], wt[0], True))
            elif wb:
                segs_y.append((wb[2], wb[0], fx, fy, True))
        if segs_y:
            emit_v_segs(segs_y, fx)
            cov_y.update(i for i, _ in ch)

    # The last chain can put a line through an earlier number. With all
    # chains known, stagger just the affected text. Keep both definition
    # points and the dimension line fixed, including sub-millimetre spans.
    strokes = []
    for d in dims:
        h = d["orient"] == "H"
        along, normal = ("x", "y") if h else ("y", "x")
        lo, hi = sorted((d[along+"1"], d[along+"2"]))
        level = d["line_coord"]
        strokes.append((lo, level, hi, level) if h else (level, lo, level, hi))
        for end in ("1", "2"):
            x = d[along+end]
            # DIMFXL=4, DIMEXE=1.5, DIMSCALE=30.
            sign = 1 if d[normal+end] > level else -1
            a, b = sorted((level-45.*sign*inv_scale, level+120.*sign*inv_scale))
            strokes.append((x, a, x, b) if h else (a, x, b, x))

    def obstructed(box, horizontal):
        # Use the ink area against dimension strokes, the em box against text.
        px, py = (.14, .12) if horizontal else (.12, .14)
        px, py = px * TH_SHEET * inv_scale, py * TH_SHEET * inv_scale
        ink = (box[0]+px, box[1]+py, box[2]-px, box[3]-py)
        return any(_ov(ink, line) for line in strokes)

    # Try small offsets first. A short span can use the adjacent space.
    moves = sorted(((off, shift)
                    for off in (1., -1., 1.7, -1.7, 2.5, -2.5, 3.4, -3.4, 4.6, -4.6)
                    for shift in range(-600, 601, 30)),
                   key=lambda item: abs(item[1]) + abs(item[0])*112.)
    for i in reversed(range(len(dims))):
        d = dims[i]
        h = d["orient"] == "H"
        if not obstructed(text_boxes[i], h):
            continue
        key = "x" if h else "y"
        mid = (d[key+"1"] + d[key+"2"]) / 2.
        max_shift = max(360., abs(mid-d[key+"1"]) / inv_scale)
        for off, shift in moves:
            if abs(shift) > max_shift:
                continue
            along = mid + shift*inv_scale
            normal = d["line_coord"] + off*TXT_OFF*(1 if h else -1)
            tx, ty = (along, normal) if h else (normal, along)
            box = text_box_for(d["orient"], tx, ty, d["val"])
            if (obstructed(box, h) or any(_ov(box, b) for b in fix_boxes)
                    or any(i != j and _ov(box, b) for j, b in enumerate(text_boxes))):
                continue
            text_boxes[i] = box
            d.update(tx=tx, ty=ty, custom_txt=True)
            break

    n_txt_ov = sum(1 for i in range(len(text_boxes)) for j in range(i + 1, len(text_boxes)) if _ov(text_boxes[i], text_boxes[j]))
    line_hits = sum(obstructed(box, d["orient"] == "H")
                    for box, d in zip(text_boxes, dims, strict=True))
    stats = {
        "total_fixtures": n_fix,
        "total_dims": len(dims),
        **dimension_evidence(fixtures, dims, h_chains, v_chains, wall_segs, cove_h, cove_v,
                             plan_segs or [], ceil_segs or [], wall_source, partitions),
        "text_overlaps": n_txt_ov,
        "line_text_hits": line_hits,
    }
    return dims, stats


def preflight_p008(ctx: ScxProjectContext, *, preview: bool) -> list[dict]:
    """Return exactly the dimensions the renderer may emit after preflight."""
    if not any(page == "P008" for page, _ in ctx.sheets):
        print("[P008 SKIP] page not requested")
        return []
    fixtures = (
        [tuple(map(float, p)) for p in ctx.raw.get("spots_75", [])]
        + [tuple(map(float, p)) for p in ctx.raw.get("spots_55", [])]
        + [tuple(map(float, g["pt"])) for g in ctx.raw.get("grilles", [])]
        + [_parse_chandelier(c)[0] for c in ctx.raw.get("chandeliers", [])]
    )
    if not fixtures:
        print("[P008 SKIP] no fixtures")
        return []
    role = "plan" if ctx.wall_source("plan") else "ceil"
    source = ctx.wall_source(role)
    if not source:
        configured = any(
            cfg.get("meta_json") and ctx._res_path(cfg["meta_json"]).is_file()
            for cfg in (ctx.raw.get("bases", {}).get(key, {}) for key in ("plan", "ceil"))
        )
        if preview and not configured:
            print("[P008 NOT_EVALUATED] demo without wall data. Not cleared for CAD.")
            return []
        raise ValueError("[C08/F04] P008 NO_REFERENCE: no verified wall segments")
    symbols = [(block, float(p.get("rot", 0)) if key == "grilles" else 0.0)
               for key, block in (("spots_75", "SCX_SPOT_75"), ("spots_55", "SCX_SPOT_55"),
                                  ("grilles", "SCX_MAG_GRILLE"), ("chandeliers", "SCX_CHANDELIER"))
               for p in ctx.raw.get(key, [])]
    extents = [ctx._maybe_orig_box(point, None, compute_block_plan_box(
                   name, 1.05, ctx.plan_s, rot=angle, tuck=0, meta=ctx.meta), role="ceil")
               for point, (name, angle) in zip(fixtures, symbols, strict=True)]
    dims, stats = compute_p008_complete_dims(
        fixtures, ctx.load_wall_segments(role), ctx.plan_s, fixture_extents=extents,
        plan_segs=ctx.load_segments("plan"), ceil_segs=ctx.load_segments("ceil"),
        wall_source=f"{role}.{source}",
    )
    ctx.preview_dims = dims
    checks = ("hard_miss_x", "hard_miss_y", "hard_unclosed_x", "hard_unclosed_y",
              "unverified", "duplicates")
    advisory = ("visual_x", "visual_y", "single_side_x", "single_side_y",
                "nested_tray", "paired_bands", "mixed_reference", "partition_end")
    details = " ".join(f"{key}={stats[key]}" for key in checks)
    sources = Counter(s for _, s in stats["anchors"])
    print(f"[P008] fixtures={len(fixtures)} dims={len(dims)} anchors={len(stats['anchors'])} "
          f"sources={dict(sources)} {details} text_overlaps={stats['text_overlaps']} "
          f"line_text_hits={stats['line_text_hits']} (estimate, advisory)")
    review = " ".join(f"{key}={stats[key]}" for key in advisory if stats[key])
    if review:
        print(f"[P008 REVIEW] {review} (verify these references before delivery)")
    if not dims:
        raise ValueError("[F04] P008 NO_DIMENSIONS: no usable measurements")
    if any(stats[key] for key in checks):
        raise ValueError("[F01] P008 INCOMPLETE: check fixture indices and anchor sources above")
    # This compatibility pass is for offline inspection. Keep the existing
    # exact positioning and closure requirements for drawing generation.
    if not preview and any(stats[k] for k in ("miss_x", "miss_y", "unclosed_x", "unclosed_y", "partition_end")):
        raise ValueError("[F01] P008 INCOMPLETE: exact positioning and closure required for CAD")
    if review:
        print("[P008 PASS] no hard failures. Manual review required for the flagged dimensions.")
    else:
        print("[P008 PASS] both axes located, main chains closed")
    return dims


def draw_p008_auto_dims(b: ScxDrawingBuilder, ox: float, ctx: ScxProjectContext,
                        dims: list[dict] | None = None, *, oy: float = 0.0,
                        style_name: str = "睿光标注") -> None:
    """Emit the preflighted dimensions without a second layout pass."""
    if dims is None:
        dims = preflight_p008(ctx, preview=False)
    if not dims:
        return
    layer = "SCX-标注-灯具定位"
    b.ensure_dimstyle_rigvon(plan_s=ctx.plan_s, style_name=style_name, layer=layer, color=220)
    b.sess._forms.append(f'(setvar "CLAYER" "{layer}")')
    b.sess._forms.append('(setvar "CECOLOR" "BYLAYER")')
    for d in dims:
        p1x, p1y = ctx.pt(ox, d["x1"], d["y1"])
        p2x, p2y = ctx.pt(ox, d["x2"], d["y2"])
        p1 = (p1x, p1y + oy)
        p2 = (p2x, p2y + oy)
        if d["orient"] == "H":
            _, ly = ctx.pt(ox, 0.0, d["line_coord"])
            line_pt = (0.5 * (p1[0] + p2[0]), ly + oy)
        else:
            lx, _ = ctx.pt(ox, d["line_coord"], 0.0)
            line_pt = (lx, 0.5 * (p1[1] + p2[1]))
        if d.get("custom_txt"):
            tx_p, ty_p = ctx.pt(ox, d["tx"], d["ty"])
            txt_pt = (tx_p, ty_p + oy)
        else:
            txt_pt = None
        decimals = len(d.get("val", "").partition(".")[2])
        if decimals:
            b.sess._forms.append(f'(setvar "DIMDEC" {decimals})')
        b.add_linear_dim(layer, p1, p2, line_pt, orient=d["orient"], text_pt=txt_pt)
        if decimals:
            b.sess._forms.append('(setvar "DIMDEC" 0)')
    b.sess._forms.append('(setvar "CLAYER" "0")')
    print(f"   P008 generated {len(dims)} native dimensions (ACI 220).")


def _longest_seg_mid(pts: list[tuple[float, float]]) -> tuple[float, float, float]:
    """Return (mid_x, mid_y, rotation_rad) of the longest orthogonal segment for clean cable text annotation."""
    best = (pts[0][0], pts[0][1], 0.0)
    best_l = -1.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        ln = math.hypot(x2 - x1, y2 - y1)
        if ln > best_l:
            best_l = ln
            rot = 0.0 if abs(x2 - x1) >= abs(y2 - y1) else (math.pi / 2.0)
            best = (0.5 * (x1 + x2), 0.5 * (y1 + y2), rot)
    return best


def _fingerprint(ctx, routes, dims):
    if digest(ctx.spec_path) != ctx.spec_hash or read_catalog(ROOT) != ctx.catalog:
        raise ValueError("A12: inputs changed since project loading")
    files = [TPL_DWG, LIN_FILE, ROOT / "autocad-mac-mcp" / "server.py", *sorted((ROOT / "engine").glob("*.py"))]
    for cfg in ctx.raw.get("bases", {}).values():
        if not cfg:
            continue
        files.extend(ctx._res_path(cfg[k]) for k in ("meta_json", "grey_lsp") if cfg.get(k))
    state = [ctx.owner, ctx.draw_date, ctx.cover_date, ctx.spec_hash, ctx.catalog, ctx.keep_orig_icons, ctx.keep_orig_lights, ctx.sheets, ctx.led_base, ctx.extension_blocks, sorted(ctx.retained_lights.items()), routes, dims,
             [digest(p) if p.is_file() else None for p in files]]
    return hashlib.sha256(json.dumps(state, ensure_ascii=False).encode()).hexdigest()


def _check_preview(folder, proof, owner):
    marker = folder / ".scx-preview-owner"
    if (folder.is_symlink() or (folder.exists() and not folder.is_dir())
            or any(p.is_symlink() or (p.exists() and not p.is_file())
                   for p in (marker, proof, *folder.glob("preview_P*.png")))):
        raise ValueError("B06: unsafe preview directory, page, owner or certificate")
    if not marker.exists() and (proof.exists() or (folder / "previews.json").exists()):
        raise ValueError("A12: unowned preview records, preserve them and use a new output directory")
    if marker.exists() and marker.read_text(encoding="ascii") != owner:
        raise ValueError("A12: preview folder belongs to another project")
    _previous_previews(folder)


def _begin_preview(ctx, proof, owner=None):
    owner = owner or ctx.owner
    _check_preview(ctx.out_qa_dir, proof, owner)
    marker = ctx.out_qa_dir / ".scx-preview-owner"
    ctx.out_qa_dir.mkdir(exist_ok=True, parents=True)
    try:
        with marker.open("x", encoding="ascii") as f:
            f.write(owner)
    except FileExistsError:
        if marker.is_symlink() or marker.read_text(encoding="ascii") != owner:
            raise ValueError("A12: preview folder belongs to another project")
    proof.unlink(missing_ok=True)
    _preview_status(ctx, "diagnostic_only")


def _isolate_draft(ctx):
    ctx.out_dir.mkdir(exist_ok=True, parents=True)
    folder = Path(tempfile.mkdtemp(prefix="草稿_", dir=ctx.out_dir))
    ctx.out_dir = folder
    for field in ("out_dwg", "out_merged_pdf", "out_pdf_dir", "out_qa_dir"):
        setattr(ctx, field, folder / getattr(ctx, field).name)
    ctx.out_pdf_dir.mkdir()
    ctx.out_qa_dir.mkdir()
    print(f"[A12] Draft only: {folder}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Rigvon 沈晨笑标准版 v4.0 Generic Config-Driven CAD Builder (Flat + Multi-Floor Villa)")
    ap.add_argument("--spec", type=Path, required=True, help="Path to project_spec.json")
    ap.add_argument("--preview-only", action="store_true", help="1-second offline PIL previews + 5-gate QA only")
    ap.add_argument("--no-pdf", action="store_true", help="Skip PDF export & merge; save editable DWG + Gate 6 extents check only (#13)")
    ap.add_argument("--keep-orig-icons", action="store_true", help="Preserve original DWG device icons & overlay 5-gate wiring + P000..P002 (#14)")
    ap.add_argument("--force", action="store_true", help="Allow CAD build even if QA gates report warnings")
    args = ap.parse_args()

    raw_peek = json.loads(args.spec.read_text(encoding="utf-8"))
    if isinstance(raw_peek, dict) and "floors" in raw_peek:
        from scx_villa import run_villa
        run_villa(args)
        return

    ctx = ScxProjectContext(args.spec, keep_orig_icons=args.keep_orig_icons)
    proof = ctx.out_qa_dir / "preview.sha256"
    if args.preview_only:
        _begin_preview(ctx, proof)
    else:
        validate_bases(ctx)
        if args.force or ctx.partial_sheets or args.no_pdf:
            _isolate_draft(ctx)
    mode_tag = " [KEEP-ORIG-ICONS]" if ctx.keep_orig_icons else ""
    print(f"=== Rigvon SCX v4.0 Runner{mode_tag}: {ctx.project_name} ({len(ctx.sheets)} sheets, auto_fit scale={ctx.plan_s}, center=({ctx.plan_cx},{ctx.plan_cy})) ===")
    t0 = time.time()
    routes = compute_all_routes(ctx)
    print(f"   Computed all routes in {time.time() - t0:.2f}s")
    point_list = json.dumps(routes["p3_eib"], ensure_ascii=False, separators=(",", ":"))
    print(f"[E18] P003 KNX vertices sha256={hashlib.sha256(point_list.encode()).hexdigest()}")
    n_cross, n_ov, n_gap, n_miss, n_lay = run_five_qa_gates(ctx, routes)
    # Always leave a diagnostic image, including failed and partial dimension plans.
    try:
        p008_dims = preflight_p008(ctx, preview=args.preview_only)
    finally:
        if args.preview_only:
            render_previews(ctx, routes)
    ctx.fingerprint = _fingerprint(ctx, routes, p008_dims)

    if args.preview_only:
        if n_cross or n_ov or n_gap or n_miss or n_lay:
            print(f"WARNING: 5-Gate QA NOT clean (cross={n_cross}, overlap={n_ov}, gap={n_gap}, missing={n_miss}, layout={n_lay}). Fix project_spec.json before live CAD build!")
            sys.exit(2)
        try:
            validate_bases(ctx)
            if preflight_p008(ctx, preview=False) != p008_dims:
                raise ValueError("P008 strict replay differs")
        except (OSError, ValueError) as exc:
            print(f"[F04 DIAGNOSTIC ONLY] {exc}. No CAD preview certificate.")
        else:
            atomic_write(proof, ctx.fingerprint.encode())
            _preview_status(ctx, "signed")
        print("ALL 5 QA GATES PASSED (offline hard checks). Review advisories and P008 status separately.")
        return

    if (n_cross or n_ov or n_gap or n_miss or n_lay) and not args.force:
        raise SystemExit(
            f"Refusing to run AutoCAD build while 5-Gate QA fails "
            f"(cross={n_cross}, overlap={n_ov}, gap={n_gap}, missing={n_miss}, layout={n_lay}). "
            "Fix project_spec.json first, or pass --force explicitly."
        )

    if not args.force and (proof.is_symlink() or not proof.is_file() or proof.read_text() != ctx.fingerprint):
        raise ValueError("A12: run --preview-only again, inputs or routes changed")
    import server
    from cad_engine import RigvonCadSession, owned_copy, _lsp_str

    with server.session_lease("scx_build", agent="scx_project_runner"), server.batch_focus():
        if server.is_doc_open(ctx.out_dwg):
            raise RuntimeError("A05: delivery drawing already open")
        if ctx.fingerprint != _fingerprint(ctx, routes, p008_dims):
            raise ValueError("A12: project changed after preflight")
        with owned_copy(server, TPL_DWG, STAGES, "build") as (work, close):
            work_name = work.name
            sess = RigvonCadSession(work_name=work.name, work_dir=work.parent)
            ctx.scratch = work.parent

            def finish():
                close()
                if server.missing_references() or ctx.fingerprint != _fingerprint(ctx, routes, p008_dims):
                    raise RuntimeError("A08/A12: unverified references or changed inputs")
                validate_bases(ctx)

            sess.before_publish = finish
            stage_lin = work.parent / "rigvon_scx.lin"
            shutil.copy2(LIN_FILE, stage_lin)

            with temporary_lisp("custom") as cblk_lsp:
                custom = build_all_custom_blocks_lisp(inherit_dot=BRANCH in ctx.linetypes)
                if ctx.extension_blocks:
                    missing = " ".join(f'"{name}"' for name in ALL_49_BLOCKS)
                    custom = f"""(if (member nil (mapcar '(lambda (n) (tblsearch "BLOCK" n)) '({missing})))
                      (progn {custom}))
                    {build_villa_extension_blocks_lisp(ctx.extension_blocks)}"""
                cblk_lsp.write_text('(setvar "CMDECHO" 0)\n(setvar "EXPERT" 5)\n' + custom + '\n"ok"\n', encoding="utf-8")

                line_names = " ".join(f'"{name}"' for name in ctx.linetypes)
                block_names = " ".join(f'"{name}"' for name in (*ALL_49_BLOCKS, *ctx.extension_blocks))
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
                (foreach _lt '({line_names})
                  (command "_.-LINETYPE" "_L" _lt {_lsp_str(str(stage_lin))} ""))
                (if (member nil (mapcar '(lambda (n) (tblsearch "BLOCK" n)) '({block_names}))) (load {_lsp_str(str(cblk_lsp))}))
                (if (tblsearch "LAYER" "SCX-底图-灰阶") (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" ""))
                (if (tblsearch "LAYER" "SCX-标注-灯具定位") (command "_.-LAYER" "_C" "220" "SCX-标注-灯具定位" ""))
                (setvar "LWDEFAULT" 9)
                (setvar "LTSCALE" 10.0)
                (setvar "CELTSCALE" 0.3)
                (setvar "INSUNITS" 4)
                (setvar "CLAYER" "0")
                (if (or (member nil (mapcar '(lambda (n) (tblsearch "BLOCK" n)) '({block_names})))
                        (member nil (mapcar '(lambda (n) (tblsearch "LTYPE" n)) '({line_names}))))
                  "MISSING_TEMPLATE_SYMBOL" (strcat "init_ok|TILEMODE=" (itoa (getvar "TILEMODE"))))
                """
                receipt = server.run_lisp(init_lisp, timeout=120, expected_path=sess.work_dwg).strip().strip('"')
            if receipt != "init_ok|TILEMODE=1":
                raise RuntimeError(f"G03: template initialization failed: {receipt}")
            print("2. Initialized environment:", receipt)

            _run_live_sheets(ctx, sess, routes, p008_dims, args, work_name)


def draw_plan_sheet(
    b: ScxDrawingBuilder,
    ox: float,
    oy: float,
    sno: str,
    role_code: str,
    title: str,
    ctx: ScxProjectContext,
    routes: dict,
    p008_dims: list[dict],
    built_bases: dict[str, str],
    *,
    dim_style: str = "睿光标注",
    villa_blocks: bool = False,
) -> str | None:
    """Render one floorplan sheet (P003..P008 / NETWORK / SOCKETS) at (ox, oy) in Modelspace.

    Shared by single-floor flats (_run_live_sheets) and multi-floor villas (scx_villa.py).
    Returns the base block name placed on this sheet for require_page() verification.
    """
    sess = b.sess
    villa_blocks = bool(ctx.extension_blocks)  # derive from the actual load manifest, including flat projects

    def _place_base(bkey: str, show_rooms: bool = False, caption=None) -> str:
        blk = built_bases[bkey]
        b.place_block(blk, ox + ctx.plan_cx, oy + ctx.plan_cy, sx=ctx.plan_s, layer="SCX-底图-灰阶")
        # Stop the staged load on missing definition or failed INSERT, before saving a blank page.
        insert = sess._forms[-1]
        sess._forms[-1] = f'(if (and (tblsearch "BLOCK" "{blk}") {insert}) T (exit))'
        if show_rooms:
            for rl in ctx.raw.get("room_labels", []):
                pos = ctx.pt(ox, float(rl["pt"][0]), float(rl["pt"][1]), oy=oy)
                if caption:
                    pos = caption(*pos, rl["text"], 195., None)
                b.add_mtext("SCX-图例与文字", *pos, rl["text"], height=195.0, attach=5, color=8)
        return blk

    k_range = hatch_label(ctx.ac_hatches)

    def legend(rows, **kwargs):
        if not ctx.ac_hatches:
            rows = [item for item in rows if item.get("block") != "SCX_AC_HATCH"]
        b.draw_left_legend(ox, oy, rows, **kwargs)

    hubs_cfg = ctx.raw.get("hubs", {})

    def _draw_hub_label(hub_key: str, pt: tuple[float, float], box: tuple[float, ...], caption=None) -> None:
        hcfg = hubs_cfg.get(hub_key) or {}
        lbl = hcfg.get("label")
        if not lbl:
            return
        hx, hy = ctx.pt(ox, *pt, oy=oy)
        off = max(_unpack_box(box)) * ctx.plan_s + 85.0
        pos = caption(hx, hy, str(lbl), 110., off, corners=True) if caption else (hx, hy - off)
        b.add_mtext("SCX-图例与文字", *pos, str(lbl), height=110.0, attach=2, color=4 if hub_key == "smart_box" else 150, bold=True)

    n_open = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind", "open") == "open")
    n_roll = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind") == "roller")

    if role_code == "P003":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        _, devices, _, wires = _p003_geometry(ctx, routes)
        caption = _device_captions(ctx, ox, devices, wires, oy=oy)
        base_blk = _place_base("plan", show_rooms=True, caption=caption)
        smart_leg = (hubs_cfg.get("smart_box") or {}).get("legend_label") or "智能机箱（预留网线）"
        leg3_raw: list[dict] = [{"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "label": smart_leg}]
        if ctx.weak_box:
            weak_leg = (hubs_cfg.get("weak_box") or {}).get("legend_label") or "弱电箱（引CAT6入机箱）"
            leg3_raw.append({"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "label": weak_leg})
        leg3_raw.append({"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "label": f"空调检修口（{k_range}）"})
        p3_panel_counts: dict[int, int] = {}
        for p in ctx.raw.get("panels", []):
            kk = int(p.get("keys", 8))
            nk = 1 if kk <= 1 else (2 if kk == 2 else (3 if kk == 3 else (4 if kk <= 4 else (6 if kk <= 6 else 8))))
            p3_panel_counts[nk] = p3_panel_counts.get(nk, 0) + 1
        for kk in (1, 2, 3, 4, 6, 8):
            if p3_panel_counts.get(kk, 0) > 0:
                leg3_raw.append({"kind": "block", "block": panel_block_name(kk), "scale": 3.80, "label": f"KNX {kk}键智能面板（{p3_panel_counts[kk]}块）"})
        if n_open:
            leg3_raw.append({"kind": "block", "block": "SCX_OPEN_CURTAIN_MOTOR", "scale": 2.00, "label": f"开合帘电机（{n_open}台）"})
        if n_roll:
            leg3_raw.append({"kind": "block", "block": "SCX_ROLLER_MOTOR", "scale": 2.00, "label": f"卷帘电机（{n_roll}台）"})
        if ctx.raw.get("sensors"):
            leg3_raw.append({"kind": "block", "block": "SCX_PRESENCE_SENSOR", "scale": 1.45, "label": f"人在传感器（{len(ctx.raw['sensors'])}只）", "color": 252})
        if any(str(a.get("kind", "")).strip().lower() == "ipad" and a.get("show_on_p003", True) for a in ctx.raw.get("aux_220v_devices", [])):
            leg3_raw.append({"kind": "block", "block": "SCX_IPAD_WALL", "scale": 1.85, "label": "iPad上墙（预留220V强电）"})
        if villa_blocks and any(str(a.get("kind", "")).strip().lower() == "garden_box" and a.get("show_on_p003", True) for a in ctx.raw.get("aux_220v_devices", [])):
            leg3_raw.append({"kind": "block", "block": "SCX_GARDEN_BOX", "scale": 1.15, "label": "花园/室外控制箱"})
        leg3_raw.extend([
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.20, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "Dali通讯主线 RVVSP 2*1.5"},
            {"kind": "wire", "layer": "SCX-布线-KNX通讯线", "color": 100, "ltype": "KNX_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "KNX通讯线 EIB四芯屏蔽"},
        ])
        if ctx.weak_box and routes.get("p3_cat6"):
            leg3_raw.append({"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 4, "ltype": "CAT6_LINE", "ltscale": 0.85, "width": 30.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "六类网线 CAT6"})
        n_l3 = len(leg3_raw)
        l3_step = min(1380.0, (16000.0 - 2000.0) / max(1, n_l3 - 1))
        leg3 = []
        for li, item in enumerate(leg3_raw):
            item["y"] = round(16000.0 - li * l3_step, 1)
            leg3.append(item)
        legend(leg3, icon_cx=1450.0, text_x=2200.0, text_h=200.0)
        if ctx.raw.get("p003_note"):
            b.add_mtext("SCX-图例与文字", ox + 880.0, oy + 1450.0, str(ctx.raw["p003_note"]), height=160.0, width=5400.0, attach=1, color=7)
        for wp in routes["p3_cat6"]:
            b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, wp, oy=oy), color=4, ltype="CAT6_LINE", ltscale=0.85, const_width=30.0)
        for _, wp in routes["p3_dali"]:
            b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, wp, oy=oy), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.20, const_width=20.0)
        for _, wp in routes["p3_eib"]:
            b.add_lwpoly("SCX-布线-KNX通讯线", ctx.pts(ox, wp, oy=oy), color=100, ltype="KNX_LINE", ltscale=1.0, const_width=20.0)
        if not ctx.keep_orig_icons:
            b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box, oy=oy), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
            _draw_hub_label("smart_box", ctx.smart_box, ctx.box_smart, caption)
            if ctx.weak_box:
                b.place_block("SCX_WEAK_BOX", *ctx.pt(ox, *ctx.weak_box, oy=oy), sx=0.88, rot=ctx.weak_rot, layer="SCX-设备-智能点位")
                _draw_hub_label("weak_box", ctx.weak_box, ctx.box_weak, caption)
            _draw_hatches(ctx, b, ox, caption, oy=oy)
            for p in ctx.raw.get("panels", []):
                b.place_block(panel_block_name(p.get("keys", 8)), *ctx.pt(ox, *p["pt"], oy=oy), sx=2.0, rot=float(p.get("rot", 0.0)), layer="SCX-设备-智能点位")
            for s in ctx.raw.get("sensors", []):
                sx_p, sy_p = ctx.pt(ox, *s["pt"], oy=oy)
                b.place_block("SCX_PRESENCE_SENSOR", sx_p, sy_p, sx=0.95, layer="SCX-设备-智能点位", color=252)
                pos = caption(sx_p, sy_p, "人在传感器", 115., 230.)
                b.add_mtext("SCX-图例与文字", *pos, "人在传感器", height=115.0, attach=2, color=1)
            for c in ctx.raw.get("curtains", []):
                blk = "SCX_OPEN_CURTAIN_MOTOR" if c.get("kind", "open") == "open" else "SCX_ROLLER_MOTOR"
                b.place_block(blk, *ctx.pt(ox, *c["pt"], oy=oy), sx=1.05, rot=float(c.get("rot", 0.0)), layer="SCX-设备-智能点位")
            for aux in ctx.raw.get("aux_220v_devices", []):
                if not aux.get("show_on_p003", True):
                    continue
                ax_p, ay_p = ctx.pt(ox, *aux["pt"], oy=oy)
                akind = str(aux.get("kind", "ipad")).strip().lower()
                if akind == "ipad":
                    b.place_block("SCX_IPAD_WALL", ax_p, ay_p, sx=0.95, rot=float(aux.get("rot", 0.0)), layer="SCX-设备-智能点位")
                    b.add_mtext("SCX-图例与文字", ax_p, ay_p - 210.0, aux.get("label", "iPad(预留220V)"), height=110.0, attach=2, color=200, bold=True)
                elif akind == "garden_box" and villa_blocks:
                    b.place_block("SCX_GARDEN_BOX", ax_p, ay_p, sx=0.95, rot=float(aux.get("rot", 0.0)), layer="SCX-设备-智能点位")
                    b.add_mtext("SCX-图例与文字", ax_p, ay_p - 290.0, aux.get("label", "花园设备控制箱"), height=115.0, attach=2, color=1, bold=True)
                else:
                    b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 130.0, color=200)
                    b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 75.0, color=200)
                    b.add_mtext("SCX-图例与文字", ax_p, ay_p - 190.0, aux.get("label", "HomePod(预留220V)"), height=110.0, attach=2, color=200, bold=True)
        return base_blk

    if role_code == "P004":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        base_blk = _place_base("plan", show_rooms=True)
        pwr_leg = (hubs_cfg.get("power_box") or {}).get("legend_label") or "强电箱（原建筑Q）"
        smt_leg = (hubs_cfg.get("smart_box") or {}).get("legend_label") or "智能机箱"
        has_bvr4 = bool(routes.get("p4_bvr4"))
        leg4_raw = [
            {"kind": "block", "block": "SCX_POWER_BOX", "scale": 1.65, "label": pwr_leg},
            {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "label": smt_leg},
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "label": f"空调检修口（{k_range}）"},
        ]
        if any(str(item.get("kind", "")).strip().lower() == "garden_box" for item in ctx.raw.get("aux_220v_devices", [])):
            leg4_raw.append({"kind": "block", "block": "SCX_GARDEN_BOX", "scale": 1.05, "label": "花园设备控制箱"})
        if has_bvr4:
            leg4_raw.append({"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 1, "ltype": "BVR2X4_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "照明主进线 BVR 2*4"})
        leg4_raw.append({"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 30, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": f"照明电源零火线 {ctx.p004_feeder_cable}"})
        if routes.get("p4_aux_220v"):
            leg4_raw.append({"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 200, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "设备预留220V强电线 BV 2*2.5"})
        leg4 = []
        top4 = 8650.0
        for li, item in enumerate(leg4_raw):
            item["y"] = round(top4 - li * 1320.0, 1)
            leg4.append(item)
        legend(leg4, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
        if ctx.raw.get("p004_note"):
            b.add_mtext("SCX-图例与文字", ox + 880.0, oy + 1300.0, str(ctx.raw["p004_note"]), height=165.0, width=5400.0, attach=1, color=7)
        if has_bvr4:
            b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, routes["p4_bvr4"], oy=oy), color=1, ltype="BVR2X4_LINE", ltscale=1.6, const_width=22.0)
        for _, fd in routes["p4_feeders"]:
            b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, fd, oy=oy), color=30, ltype="Continuous", const_width=20.0)
        for _, axw in routes.get("p4_aux_220v", []):
            b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, axw, oy=oy), color=200, ltype="Continuous", const_width=20.0)
        if not ctx.keep_orig_icons:
            cap4 = _hatch_captions(ctx, ox, "P004", routes, oy=oy)
            b.place_block("SCX_POWER_BOX", *ctx.pt(ox, *ctx.power_box, oy=oy), sx=0.95, rot=ctx.power_rot, layer="SCX-设备-智能点位")
            _draw_hub_label("power_box", ctx.power_box, ctx.box_power, cap4)
            b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box, oy=oy), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
            _draw_hub_label("smart_box", ctx.smart_box, ctx.box_smart, cap4)
            _draw_hatches(ctx, b, ox, cap4, oy=oy)
            for aux in ctx.raw.get("aux_220v_devices", []):
                ax_p, ay_p = ctx.pt(ox, *aux["pt"], oy=oy)
                akind = str(aux.get("kind", "ipad")).strip().lower()
                if akind == "ipad":
                    b.place_block("SCX_IPAD_WALL", ax_p, ay_p, sx=0.95, rot=float(aux.get("rot", 0.0)), layer="SCX-设备-智能点位")
                    b.add_mtext("SCX-图例与文字", ax_p, ay_p - 210.0, aux.get("label", "iPad(预留220V强电)"), height=115.0, attach=2, color=200, bold=True)
                elif akind == "garden_box" and villa_blocks:
                    b.place_block("SCX_GARDEN_BOX", ax_p, ay_p, sx=0.95, rot=float(aux.get("rot", 0.0)), layer="SCX-设备-智能点位")
                    b.add_mtext("SCX-图例与文字", ax_p, ay_p - 290.0, aux.get("label", "花园设备控制箱"), height=115.0, attach=2, color=1, bold=True)
                else:
                    b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 130.0, color=200)
                    b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 75.0, color=200)
                    b.add_mtext("SCX-图例与文字", ax_p, ay_p - 190.0, aux.get("label", "HomePod(预留220V强电)"), height=115.0, attach=2, color=200, bold=True)
        return base_blk

    if role_code == "P005":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        base_blk = _place_base("ceil", show_rooms=False)
        leg5 = [{"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 8250.0, "label": f"空调检修口（{k_range}）"}]
        if ctx.raw.get("spots_75"):
            leg5.append({"kind": "block", "block": "SCX_SPOT_75", "scale": 2.40, "y": 6900.0, "label": f"75射灯（{len(ctx.raw['spots_75'])}只）"})
        if ctx.raw.get("spots_55"):
            leg5.append({"kind": "block", "block": "SCX_SPOT_55", "scale": 2.60, "y": 5600.0, "label": f"55射灯（{len(ctx.raw['spots_55'])}只）"})
        if ctx.raw.get("grilles"):
            leg5.append({"kind": "block", "block": "SCX_MAG_GRILLE", "scale": 1.25, "rot": math.pi / 2, "y": 4300.0, "label": f"磁吸格栅灯（{len(ctx.raw['grilles'])}只）"})
        leg5.extend([
            {"kind": "wire", "layer": "SCX-布线-照明电源1.5", "color": 30, "ltype": "BV2X1.5_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2900.0, "label": "照明电源零火线 BV 2*1.5"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": ctx.branch_linetype, "ltscale": 0.10, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1700.0, "label": "Dali通讯线 RVVP 2*0.75"},
        ])
        legend(leg5, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
        for _, op, bp in routes["p5_pairs"]:
            b.add_lwpoly("SCX-布线-照明电源1.5", ctx.pts(ox, op, oy=oy), color=30, ltype="BV2X1.5_LINE", ltscale=1.00, const_width=20.0)
            b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, bp, oy=oy), color=170, ltype=ctx.branch_linetype, ltscale=0.10, const_width=20.0)
        if not ctx.keep_orig_icons:
            _draw_hatches(ctx, b, ox, _hatch_captions(ctx, ox, "P005", routes, oy=oy), oy=oy)
            _draw_lights(ctx, b, ox, oy, "P005")
        return base_blk

    if role_code == "P006":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        base_blk = _place_base(ctx.led_base, show_rooms=False)
        p6_meta = routes.get("p6_loop_meta", {})
        leg6, has_rgbw5 = p006_legend(ctx, p6_meta, k_range)
        legend(leg6, icon_cx=1450.0, text_x=2200.0, text_h=190.0 if len(leg6) >= 5 else (195.0 if has_rgbw5 else 205.0))
        if ctx.raw.get("p006_note"):
            b.add_mtext("SCX-图例与文字", ox + 880.0, oy + 1250.0, str(ctx.raw["p006_note"]), height=160.0, width=5400.0, attach=1, color=7)
        for lnm, dot_pt, lp in routes["p6_loops"]:
            meta_l = p6_meta.get(lnm) or p6_meta.get(lnm.split("_")[0], {})
            is_5c = int(meta_l.get("cores", 3)) >= 5
            lcol = 200 if is_5c else 140
            b.add_lwpoly("SCX-布线-灯带回路线", ctx.pts(ox, lp, oy=oy), color=lcol, ltype="Continuous", const_width=24.0 if is_5c else 20.0)
            b.place_block("SCX_LED_START_DOT", *ctx.pt(ox, *dot_pt, oy=oy), sx=1.0, layer="SCX-设备-智能点位", color=lcol)
            if is_5c:
                lpt = meta_l.get("label_pt")
                if lpt:
                    lx_p, ly_p = ctx.pt(ox, float(lpt[0]), float(lpt[1]), oy=oy)
                else:
                    lx_p, ly_p = ctx.pt(ox, *dot_pt, oy=oy)
                    ly_p += 260.0
                wlbl = meta_l.get("label") or "RGBW五芯线(RVV 5*1.0)"
                b.add_mtext("SCX-图例与文字", lx_p, ly_p, wlbl, height=135.0, attach=5, color=200, bold=True)
        for st in ctx.raw.get("leds_ceiling", []):
            p1, p2 = st["p1"], st["p2"]
            st_col = 200 if int(st.get("cores", 3)) >= 5 else 1
            if st.get("kind") == "RECT":
                c1 = ctx.pt(ox, p1[0], p1[1], oy=oy)
                c2 = ctx.pt(ox, p2[0], p1[1], oy=oy)
                c3 = ctx.pt(ox, p2[0], p2[1], oy=oy)
                c4 = ctx.pt(ox, p1[0], p2[1], oy=oy)
                b.add_lwpoly("SCX-灯带-吊顶与木作", [c1, c2, c3, c4], closed=True, color=st_col, ltype="LED_LINE", ltscale=1.2, const_width=0.0)
            else:
                q1, q2 = ctx.pt(ox, *p1, oy=oy), ctx.pt(ox, *p2, oy=oy)
                b.add_line("SCX-灯带-吊顶与木作", q1[0], q1[1], q2[0], q2[1], color=st_col, ltype="LED_LINE", ltscale=1.2)
        _draw_core_labels(ctx, b, ox, oy, routes, "p6")
        for _, path in routes.get("p6_decor_chains", []):
            b.add_lwpoly("SCX-布线-灯带回路线", ctx.pts(ox, path, oy=oy), color=140, ltype="Continuous", const_width=20.)
        if not ctx.keep_orig_icons:
            _draw_lights(ctx, b, ox, oy, "P006")
            for dl in ctx.raw.get("decor_lamps", []):
                dkind = str(dl.get("kind", "sconce")).strip().lower()
                dblk = "SCX_WALL_SCONCE" if dkind == "sconce" else "SCX_PENDANT_LAMP"
                pts_chain = [tuple(map(float, dl["pt"]))] + [tuple(map(float, ep)) for ep in dl.get("extra_pts", [])]
                if villa_blocks:
                    for p_lamp in pts_chain:
                        b.place_block(dblk, *ctx.pt(ox, *p_lamp, oy=oy), sx=1.0, rot=float(dl.get("rot", 0.0)), layer="SCX-设备-智能点位")
            _draw_hatches(ctx, b, ox, _hatch_captions(ctx, ox, "P006", routes, oy=oy), oy=oy)
        return base_blk

    if role_code == "P007":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        base_blk = _place_base("plan", show_rooms=True)
        leg7 = []
        w_led_lbl = str(ctx.raw.get("p007_led_label", "木作柜体/低位灯带 LED"))
        w_cores = [int(st.get("cores", 3)) for st in ctx.raw.get("leds_wood", [])]
        w_wire_lbl = (
            "木作/低位灯带两芯线 RVV 2*0.75"
            if (w_cores and all(c == 2 for c in w_cores))
            else "木作/低位灯带回路线 RVV 3*0.75"
        )
        if set(w_cores) == {2, 3}:
            w_wire_lbl = "木作回路线 RVV 2*0.75 / RVV 3*0.75"
        _draw_core_labels(ctx, b, ox, oy, routes, "p7")
        if routes.get("p7_loops"):
            leg7.append({"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 5850.0, "label": f"空调检修口（{k_range} 驱动位）"})
            leg7.append({"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4300.0, "label": w_led_lbl})
            leg7.append({"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 140, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3100.0, "label": w_wire_lbl})
        else:
            leg7.append({"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3550.0, "label": w_led_lbl})
        legend(leg7, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
        p7_note = str(ctx.raw.get("p007_note", "注：木作及低位灯带预留220V照明电源及Dali信号线，驱动置于就近检修口"))
        b.add_mtext("SCX-图例与文字", ox + 880.0, oy + 2250.0, p7_note, height=185.0, width=5400.0, attach=1, color=7)
        for _, dot_pt, lp in routes.get("p7_loops", []):
            b.add_lwpoly("SCX-布线-灯带回路线", ctx.pts(ox, lp, oy=oy), color=140, ltype="Continuous", const_width=20.0)
            b.place_block("SCX_LED_START_DOT", *ctx.pt(ox, *dot_pt, oy=oy), sx=1.0, layer="SCX-设备-智能点位", color=140)
        for st in ctx.raw.get("leds_wood", []):
            q1, q2 = ctx.pt(ox, *st["p1"], oy=oy), ctx.pt(ox, *st["p2"], oy=oy)
            b.add_line("SCX-灯带-吊顶与木作", q1[0], q1[1], q2[0], q2[1], color=1, ltype="LED_LINE", ltscale=1.1)
        if routes.get("p7_loops") and not ctx.keep_orig_icons:
            _draw_hatches(ctx, b, ox, _hatch_captions(ctx, ox, "P007", routes, oy=oy), oy=oy)
        return base_blk

    if role_code == "P008":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        base_blk = _place_base("ceil", show_rooms=False)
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
        legend(leg8, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
        if not ctx.keep_orig_icons:
            _draw_lights(ctx, b, ox, oy, "P008")
        draw_p008_auto_dims(b, ox, ctx, p008_dims, oy=oy, style_name=dim_style)
        return base_blk

    if role_code == "NETWORK":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        caption = _device_captions(ctx, ox, _network_devices(ctx), routes.get("p9_cat6", []), network=True, oy=oy)
        base_blk = _place_base("plan", show_rooms=True, caption=caption)
        net_cfg = ctx.network_cfg
        leg_net, p9_note = network_legend(ctx, routes)
        if villa_blocks:
            if net_cfg.get("aps"):
                leg_net.append({"kind": "block", "block": "SCX_CEILING_AP", "scale": 1.65, "y": 0.0, "label": f"吸顶 Wi-Fi AP（{len(net_cfg['aps'])}台）"})
            if net_cfg.get("poe_cameras"):
                leg_net.append({"kind": "block", "block": "SCX_POE_CAMERA", "scale": 1.65, "y": 0.0, "label": f"PoE 监控摄像机（{len(net_cfg['poe_cameras'])}台）"})
            if net_cfg.get("lan_ports"):
                leg_net.append({"kind": "block", "block": "SCX_LAN_PORT", "scale": 1.65, "y": 0.0, "label": f"有线网络插座（{len(net_cfg['lan_ports'])}口）"})
            n_ln = len(leg_net)
            top_n = min(14600.0, 3200.0 + (n_ln - 1) * 1350.0) if n_ln > 4 else 9800.0
            step_n = (top_n - 3200.0) / max(1, n_ln - 1) if n_ln > 1 else 0.0
            for idx_n, row_n in enumerate(leg_net):
                row_n["y"] = round(top_n - idx_n * step_n, 1)
        legend(leg_net, icon_cx=1450.0, text_x=2200.0, text_h=195.0 if len(leg_net) >= 6 else 200.0)
        min_leg_y = min((r["y"] for r in leg_net), default=5400.0)
        note_y = min(3950.0, min_leg_y - 1050.0) if villa_blocks else 3950.0
        b.add_mtext("SCX-图例与文字", ox + 880.0, oy + note_y, p9_note, height=180.0, width=5400.0, attach=1, color=7)
        for _, wp in routes.get("p9_cat6", []):
            wpts = ctx.pts(ox, wp, oy=oy)
            b.add_lwpoly("SCX-布线-DALI通讯线", wpts, color=150, ltype="CAT6_LINE", ltscale=1.6, const_width=20.0)
        if not ctx.keep_orig_icons:
            if ctx.weak_box:
                b.place_block("SCX_WEAK_BOX", *ctx.pt(ox, *ctx.weak_box, oy=oy), sx=0.88, rot=ctx.weak_rot, layer="SCX-设备-智能点位")
                _draw_hub_label("weak_box", ctx.weak_box, ctx.box_weak, caption)
            if net_cfg.get("include_smart_box", True):
                b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box, oy=oy), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
                _draw_hub_label("smart_box", ctx.smart_box, ctx.box_smart, caption)
            if net_cfg.get("show_ac_hatches"):
                _draw_hatches(ctx, b, ox, caption, oy=oy)
        hl_r = 480.0 * ctx.plan_s
        for idx, ap in enumerate(net_cfg.get("aps", [])):
            px, py = ctx.pt(ox, float(ap["pt"][0]), float(ap["pt"][1]), oy=oy)
            b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
            if not ctx.keep_orig_icons:
                if villa_blocks:
                    b.place_block("SCX_CEILING_AP", px, py, sx=1.15 * ctx.plan_s, layer="SCX-设备-智能点位")
                else:
                    b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=150)
            lbl = ap.get("label", f"吸顶AP{idx+1}")
            pos = caption(px, py, lbl, 120., hl_r + 90.)
            b.add_mtext("SCX-图例与文字", *pos, lbl, height=120.0, attach=2, color=1, bold=True)
        for idx, cam in enumerate(net_cfg.get("poe_cameras", [])):
            px, py = ctx.pt(ox, float(cam["pt"][0]), float(cam["pt"][1]), oy=oy)
            b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
            if not ctx.keep_orig_icons:
                if villa_blocks:
                    b.place_block("SCX_POE_CAMERA", px, py, sx=1.15 * ctx.plan_s, layer="SCX-设备-智能点位")
                else:
                    b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=170)
            lbl = cam.get("label", f"室外PoE监控{idx+1}")
            pos = caption(px, py, lbl, 120., hl_r + 90.)
            b.add_mtext("SCX-图例与文字", *pos, lbl, height=120.0, attach=2, color=1, bold=True)
        for idx, lp in enumerate(net_cfg.get("lan_ports", [])):
            px, py = ctx.pt(ox, float(lp["pt"][0]), float(lp["pt"][1]), oy=oy)
            b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
            if not ctx.keep_orig_icons:
                if villa_blocks:
                    b.place_block("SCX_LAN_PORT", px, py, sx=1.15 * ctx.plan_s, layer="SCX-设备-智能点位")
                else:
                    b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=150)
            lbl = lp.get("label", f"有线网口{idx+1}")
            pos = caption(px, py, lbl, 120., hl_r + 90.)
            b.add_mtext("SCX-图例与文字", *pos, lbl, height=120.0, attach=2, color=1, bold=True)
        for idx, wcam in enumerate(net_cfg.get("wireless_cameras", [])):
            px, py = ctx.pt(ox, float(wcam["pt"][0]), float(wcam["pt"][1]), oy=oy)
            b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
            if not ctx.keep_orig_icons:
                b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=30)
            lbl = wcam.get("label", f"室内无线监控{idx+1}")
            if "220V" not in lbl:
                lbl = f"{lbl}\\P预留220V电源"
            pos = caption(px, py, lbl, 115., hl_r + 90.)
            b.add_mtext("SCX-图例与文字", *pos, lbl, height=115.0, attach=2, color=1, bold=True)
        return base_blk

    if role_code == "SOCKETS":
        b.draw_sheet_frame(ox, oy, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
        base_blk = _place_base("plan", show_rooms=True)
        for sk in ctx.raw.get("sockets", []):
            blk = sk.get("block", "SCX_SOCKET_STD")
            if not ctx.keep_orig_icons:
                b.place_block(blk, *ctx.pt(ox, *sk["pt"], oy=oy), sx=float(sk.get("scale", 22.0)), rot=float(sk.get("rot", 0.0)), layer="SCX-设备-智能点位")
            if sk.get("label"):
                px, py = ctx.pt(ox, *sk["pt"], oy=oy)
                b.add_mtext("SCX-图例与文字", px, py - 210.0, sk["label"], height=110.0, attach=2, color=1)
        return base_blk

    raise ValueError(f"Unsupported plan sheet role_code: {role_code}")


def _run_live_sheets(ctx: ScxProjectContext, sess, routes: dict, p008_dims: list[dict], args, work_name: str) -> None:
    import server  # noqa: E402
    from scx_bases import file_hash, required_bases, verify_base_program
    from cad_engine import require_page

    # P005, P006 and P008 use the grey ceiling only. No implicit plan substitution.
    bases_cfg = ctx.raw.get("bases", {})
    built_bases: dict[str, str] = {}
    for bkey in required_bases(ctx):
        blk_name = f"SCX_BASE_{bkey.upper()}_GREY"
        cfg = bases_cfg[bkey]
        src_lsp = ctx._res_path(cfg["grey_lsp"])
        metadata = json.loads(ctx._res_path(cfg["meta_json"]).read_text(encoding="utf-8"))
        if file_hash(src_lsp) != metadata["grey_sha256"]:
            raise RuntimeError(f"C02: {bkey} base changed after preflight")
        with temporary_lisp(f"runner_{bkey}") as norm_lsp:
            _ensure_thin_base_lsp(src_lsp, norm_lsp, col_solid=8, col_dashed=252, lw_code=5)
            verify_base_program(norm_lsp, metadata["geometry_count"])
            orig_c = ctx.resolve_orig_center(cfg)
            n_ent = sess.build_base_block_from_lsp(blk_name, norm_lsp, orig_c)
        if n_ent <= 0 or n_ent != metadata["geometry_count"]:
            raise RuntimeError(f"C02: incomplete {bkey} block ({n_ent}/{metadata['geometry_count']})")
        built_bases[bkey] = blk_name
        print(f"   Base block {blk_name}: {n_ent} entities (orig_center={orig_c})")

    b = ScxDrawingBuilder(sess)
    page_counts = {}
    for idx, (sno, title) in enumerate(ctx.sheets):
        start = len(sess._forms)
        ox = idx * SHEET_PITCH_X
        base = None
        if sno == "P000":
            b.draw_cover_sheet(ox, 0.0, ctx.project_name, ctx.designer, ctx.reviewer, ctx.cover_date, ctx.phone)
        elif sno == "P001":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            draw_p001_cabinet(b, ox, ctx)
        elif sno == "P002":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            draw_p002_standard(b, ox, ctx)
        else:
            role_code = "NETWORK" if sno == ctx.net_sheet_no else ("SOCKETS" if sno == ctx.sock_sheet_no else sno)
            base = draw_plan_sheet(b, ox, 0.0, sno, role_code, title, ctx, routes, p008_dims, built_bases)
        page_counts[sno] = require_page(sno, sess._forms[start:], base, len(p008_dims) if sno == "P008" else 0)
    n_queued = sum(page_counts.values())
    t_fl = time.time()
    print(f"3. Flushing {n_queued} native CAD entities into {work_name} (multi-line staged .lsp)...")
    created = sess.flush(regen=True)
    actual = server.run_lisp(
        """(setq _scx_ss (ssget "_X" '((410 . "Model")))) (if _scx_ss (sslength _scx_ss) 0)""",
        timeout=60, expected_path=sess.work_dwg)
    if created != n_queued or actual.strip() != str(n_queued):
        raise RuntimeError(f"A09: model entity count mismatch, expected {page_counts}")
    print(f"   Created {created}/{n_queued} entities cleanly in {time.time() - t_fl:.2f}s!")

    # Live Gate 6 (#01): Verify EXTMIN/EXTMAX stay strictly inside expected sheets (blocks 200m base-map drift!)
    last_ox = (len(ctx.sheets) - 1) * SHEET_PITCH_X
    ext_ok, ext_msg, _ = sess.verify_extents(last_ox + SHEET_W, SHEET_H, pad=300.0)
    print(f"[QA GATE 6 — Live EXTMIN/EXTMAX] {'PASS' if ext_ok else 'FAIL'}: {ext_msg}")
    if not ext_ok and not args.force:
        raise SystemExit(f"Gate 6 FAILED (base map drifted outside sheets!): {ext_msg}")

    jobs = []
    titles = []
    if not args.no_pdf:
        for idx, (sno, title) in enumerate(ctx.sheets):
            ox = idx * SHEET_PITCH_X
            w, h = (27131.65, 19185.95) if sno == "P000" else (SHEET_W, SHEET_H)
            jobs.append((ctx.out_pdf_dir / f"{sno}.pdf", (ox, 0.0, ox+w, h)))
            titles.append(f"{sno} {title}")
    page_types = {ctx.net_sheet_no: "NETWORK", ctx.sock_sheet_no: "SOCKETS"}
    sess.save_and_export_batch(ctx.out_dwg, jobs, owner=ctx.owner, fingerprint=ctx.fingerprint,
                               roles={k: page_types.get(k, k) for k, _ in ctx.sheets} if jobs else None,
                               merged_pdf=ctx.out_merged_pdf if jobs else None, titles=titles,
                               qa_dir=ctx.out_qa_dir, network_page=ctx.net_sheet_no)
    print(f"Verified delivery: {ctx.out_dwg}, {len(jobs)} PDFs. Review the current QA images.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        print(f"SCX preflight failed: {exc}", file=sys.stderr)
        sys.exit(2)

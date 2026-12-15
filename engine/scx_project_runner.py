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
import json
import math
import os
import re
import shutil
import sys
import time
from collections import deque
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from scx_auto_router import (  # noqa: E402
    auto_route_knx_hand_in_hand,
    auto_route_network_balanced,
    auto_route_p005_lighting,
    auto_route_p006_loops,
    auto_route_star_planar,
    OrthogonalGridRouter,
)
from scx_builder import (  # noqa: E402
    SHEET_H,
    SHEET_PITCH_X,
    SHEET_W,
    ScxDrawingBuilder,
    _pt_dist_to_rect,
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
from scx_custom_symbols import build_all_custom_blocks_lisp  # noqa: E402
from qa_render import render_qa_from_pdf_dir  # noqa: E402

TPL_DWG = ROOT / "templates" / "rigvon_scx_standard.dwg"
LIN_FILE = ROOT / "templates" / "rigvon_scx.lin"
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)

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


def panel_block_name(keys: int | str) -> str:
    """Map panel key count (1/2/3/4/6/8) to its exact 120x120 square v3.3 block."""
    k = int(keys)
    if k <= 1:
        return "SCX_KNX_PANEL_1"
    if k == 2:
        return "SCX_KNX_PANEL_2"
    if k == 3:
        return "SCX_KNX_PANEL_3"
    if k <= 4:
        return "SCX_KNX_PANEL_4"
    if k <= 6:
        return "SCX_KNX_PANEL_6"
    return "SCX_KNX_PANEL_8"


def _parse_chandelier(item) -> tuple[tuple[float, float], str | None]:
    """Accept either [x, y] or {'pt': [x, y], 'hatch': 'K4'} (#07)."""
    if isinstance(item, dict):
        return (float(item["pt"][0]), float(item["pt"][1])), item.get("hatch")
    return (float(item[0]), float(item[1])), None


def _safe_project_file_stem(project_name: str, fallback: str = "rigvon_scx_project") -> str:
    """Format project name for canonical output filename: （项目名称）KNX智能施工图.{dwg|pdf}.
    Strips spaces (including spaces around '·') and replaces filesystem-illegal characters with '-'."""
    s = re.sub(r"\s+", "", str(project_name or "").strip())
    s = re.sub(r'[\\/:*?"<>|]+', "-", s).strip("-._")
    return s or fallback


class ScxProjectContext:
    """Parsed & validated project specification with auto-fit canvas & auto-computed exact block trim boxes."""

    def __init__(self, spec_path: Path, keep_orig_icons: bool = False) -> None:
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
        self.keep_orig_icons: bool = bool(keep_orig_icons or proj.get("keep_orig_icons", False))
        self.wood_loops_enabled: bool = bool(proj.get("wood_loops", True))

        # Output paths (v3.3.3 canonical filename: （项目名称）KNX智能施工图.dwg / .pdf)
        out_cfg = self.raw.get("outputs", {})
        self.out_dir = self._res_path(out_cfg.get("dir", "./outputs"))
        self.out_dir.mkdir(parents=True, exist_ok=True)
        safe_slug = proj.get("slug", "rigvon_scx_project")
        self.file_stem = _safe_project_file_stem(self.project_name, fallback=safe_slug)
        self.out_dwg = self.out_dir / f"{self.file_stem}KNX智能施工图.dwg"
        self.out_pdf_dir = self.out_dir / f"{safe_slug}_pdfs"
        self.out_pdf_dir.mkdir(parents=True, exist_ok=True)
        self.out_qa_dir = self.out_dir / f"{safe_slug}_qa"
        self.out_qa_dir.mkdir(parents=True, exist_ok=True)

        # Sheets enabled: P000-P008 + optional Network & Security (P009) + optional Sockets (P009/P010) (#15)
        self.network_cfg: dict = self.raw.get("network") or {}
        has_net = bool(
            self.network_cfg.get("aps")
            or self.network_cfg.get("poe_cameras")
            or self.network_cfg.get("wireless_cameras")
        )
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
        self.sheets: list[tuple[str, str]] = [(s[0], s[1]) for s in self.raw.get("sheets", default_sheets)]
        self.out_merged_pdf = self.out_dir / f"{self.file_stem}KNX智能施工图.pdf"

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

        # Auto-fit floorplan cleanly inside safe A3 canvas so it NEVER collides into right titleblock or left legend!
        self.plan_s, self.plan_cx, self.plan_cy = self._compute_auto_fit(proj)

        # Optional measured original icon bounding boxes for --keep-orig-icons mode (#14)
        self._orig_icon_boxes: list[dict] = self._load_orig_icon_boxes()

        # Exact AutoCAD-measured 4-way boxes for EVERY symbol at this project's PLAN_S!
        self.box_smart = self._maybe_orig_box(self.smart_box, hubs["smart_box"].get("box"), compute_block_plan_box("SCX_SMART_BOX", 0.88, self.plan_s, rot=self.smart_rot, meta=self.meta))
        self.box_power = self._maybe_orig_box(self.power_box, hubs["power_box"].get("box"), compute_block_plan_box("SCX_POWER_BOX", 0.95, self.plan_s, rot=self.power_rot, meta=self.meta))
        self.box_weak = self._maybe_orig_box(self.weak_box, hubs.get("weak_box", {}).get("box") if hubs.get("weak_box") else None, compute_block_plan_box("SCX_WEAK_BOX", 0.88, self.plan_s, rot=self.weak_rot, meta=self.meta))
        self.box_hatch = compute_block_plan_box("SCX_AC_HATCH", 0.95, self.plan_s, rot=0.0, meta=self.meta)
        self.box_panel_sq = compute_block_plan_box("SCX_KNX_PANEL_4", 2.0, self.plan_s, rot=0.0, meta=self.meta)
        self.box_panel4 = self.box_panel_sq
        self.box_sensor = compute_block_plan_box("SCX_PRESENCE_SENSOR", 0.95, self.plan_s, rot=0.0, meta=self.meta)
        self.box_net_node = (180.0, 180.0, 180.0, 180.0)

        # v3.3: Snap wall-mounted KNX panels flush (0.00mm gap, zero wall straddling) against wall surfaces!
        self._snap_panels_to_walls()

    def _snap_panels_to_walls(self) -> None:
        """Snap KNX panels so their back edge sits 0.00mm flush against structural wall/cabinet faces."""
        if self.keep_orig_icons:
            return
        # Exact outer bezel half-size in plan-relative mm (120x120 square at sx=2.0 -> half=60*2.0/plan_s)
        half_sz = (60.0 * 2.0) / self.plan_s
        wall_segs = self.load_wall_segments("plan")
        snapped = 0
        for p in self.raw.get("panels", []):
            px, py = float(p["pt"][0]), float(p["pt"][1])
            wside = str(p.get("wall_side", "")).upper().strip()
            if "wall_x" in p and wside in ("W", "E"):
                wx = float(p["wall_x"])
                p["pt"] = [round(wx + half_sz if wside == "W" else wx - half_sz, 1), round(py, 1)]
                snapped += 1
            elif "wall_y" in p and wside in ("S", "N"):
                wy = float(p["wall_y"])
                p["pt"] = [round(px, 1), round(wy + half_sz if wside == "S" else wy - half_sz, 1)]
                snapped += 1
            elif p.get("snap_to_wall") and wall_segs:
                # Auto-detect nearest structural wall segment within 480mm
                best = None
                for ax, ay, bx, by in wall_segs:
                    if abs(ax - bx) < 3.0 and abs(by - ay) >= 250.0:
                        ylo, yhi = min(ay, by), max(ay, by)
                        if ylo - 120.0 <= py <= yhi + 120.0:
                            d = abs(ax - px)
                            if d <= 480.0 and (best is None or d < best[0]):
                                side = wside if wside in ("W", "E") else ("W" if px >= ax else "E")
                                best = (d, "V", ax, side)
                    elif abs(ay - by) < 3.0 and abs(bx - ax) >= 250.0:
                        xlo, xhi = min(ax, bx), max(ax, bx)
                        if xlo - 120.0 <= px <= xhi + 120.0:
                            d = abs(ay - py)
                            if d <= 480.0 and (best is None or d < best[0]):
                                side = wside if wside in ("S", "N") else ("S" if py >= ay else "N")
                                best = (d, "H", ay, side)
                if best is not None:
                    _, orient, coord, side = best
                    if orient == "V":
                        p["pt"] = [round(coord + half_sz if side == "W" else coord - half_sz, 1), round(py, 1)]
                    else:
                        p["pt"] = [round(px, 1), round(coord + half_sz if side == "S" else coord - half_sz, 1)]
                    snapped += 1
        if snapped:
            print(f"   [Wall-Snap v3.3] Snapped {snapped}/{len(self.raw.get('panels', []))} KNX panels 0.0mm flush to walls (half={half_sz:.1f}mm)")

    def _load_orig_icon_boxes(self) -> list[dict]:
        out: list[dict] = []
        if not self.keep_orig_icons:
            return out
        for bkey in ("plan", "ceil"):
            binfo = self.raw.get("bases", {}).get(bkey, {})
            mpath = binfo.get("meta_json")
            if mpath:
                mp = self._res_path(mpath)
                if mp.exists():
                    data = json.loads(mp.read_text(encoding="utf-8"))
                    out.extend(data.get("orig_icon_boxes", []))
        return out

    def _maybe_orig_box(
        self,
        pt: tuple[float, float] | None,
        explicit_box,
        default_box: tuple[float, float, float, float],
    ) -> tuple[float, float, float, float]:
        """Resolve real measured bounding box for --keep-orig-icons mode (#14)."""
        if explicit_box and len(explicit_box) in (2, 4):
            return _unpack_box(tuple(map(float, explicit_box)))
        if self.keep_orig_icons and pt is not None and self._orig_icon_boxes:
            best = None
            best_d = 240.0
            for item in self._orig_icon_boxes:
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
                data = json.loads(mp.read_text(encoding="utf-8"))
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
        # Gather bounds from extracted plan/ceil meta if available
        for bkey in ("plan", "ceil"):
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
        for nk in ("aps", "poe_cameras", "wireless_cameras"):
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
        max_safe_s = round(min(avail_w / rw, avail_h / rh, 1.0), 3)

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

    def load_wall_segments(self, key: str) -> list[tuple[float, float, float, float]]:
        binfo = self.raw.get("bases", {}).get(key, {})
        mpath = binfo.get("meta_json")
        if mpath:
            mp = self._res_path(mpath)
            if mp.exists():
                data = json.loads(mp.read_text(encoding="utf-8"))
                ws = data.get("wall_segments") or data.get("segments") or []
                return [tuple(map(float, s)) for s in ws]
        return []

    def curtain_box(self, cur: dict) -> tuple[float, float, float, float]:
        blk = "SCX_OPEN_CURTAIN_MOTOR" if cur.get("kind", "open") == "open" else "SCX_ROLLER_MOTOR"
        dflt = compute_block_plan_box(blk, 1.05, self.plan_s, rot=float(cur.get("rot", 0.0)), meta=self.meta)
        return self._maybe_orig_box(tuple(map(float, cur["pt"])), cur.get("box"), dflt)

    def sensor_box(self, sen: dict) -> tuple[float, float, float, float]:
        return self._maybe_orig_box(tuple(map(float, sen["pt"])), sen.get("box"), self.box_sensor)

    def aux_220v_box(self, aux: dict) -> tuple[float, float, float, float]:
        kind = str(aux.get("kind", "ipad")).lower()
        if kind == "ipad":
            dflt = compute_block_plan_box("SCX_IPAD_WALL", 0.95, self.plan_s, rot=float(aux.get("rot", 0.0)), meta=self.meta)
        else:
            r = 145.0 / self.plan_s
            dflt = (r, r, r, r)
        return self._maybe_orig_box(tuple(map(float, aux["pt"])), aux.get("box"), dflt)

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
    if ctx.weak_box:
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

    # --- P003 DALI Star ---
    if routes_cfg.get("p003_dali"):
        p3_dali_named = []
        for k, raw in routes_cfg["p003_dali"].items():
            pts = [tuple(map(float, p)) for p in raw]
            tr = trim_polyline_endpoints(pts, start_half=ctx.box_smart, end_half=ctx.box_hatch, margin=0.0, start_center=ctx.smart_box, end_center=ctx.ac_hatches[k])
            p3_dali_named.append((k, tr))
    else:
        p3_dali_named = auto_route_star_planar(
            "SMART_BOX", ctx.smart_box, ctx.box_smart, ctx.ac_hatches, ctx.box_hatch, p3_all_obs, clearance=55.0, pre_reserved=cat6_routes
        )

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
        eib_routes = auto_route_knx_hand_in_hand("SMART_BOX", ctx.smart_box, ctx.box_smart, knx_devs, p3_all_obs, clearance=55.0)

    # --- P004 Power ---
    aux_220v_list = ctx.raw.get("aux_220v_devices", [])
    aux_220v_obs = [(f"AUX_{a['id']}", tuple(map(float, a["pt"])), ctx.aux_220v_box(a)) for a in aux_220v_list]
    p4_obs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)] + hatches_obs + aux_220v_obs
    if routes_cfg.get("p004_bvr4"):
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
            clearance=60.0, pre_reserved=[bvr4], busy_sides=bvr_busy,
        )

    # --- P004 Auxiliary 220V Reserved Circuits (iPad wall power / HomePod ceiling power from POWER_BOX!) ---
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
            p4_pre = [bvr4] + [wp for _, wp in p4_feeders_named]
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
            # Route each aux 220V device from POWER_BOX with exact port injection & planar reservation
            all_p4_pts = [pt for _, pt, _ in p4_obs]
            bnds4_a = (
                min(x for x, _ in all_p4_pts) - 1600.0,
                min(y for _, y in all_p4_pts) - 1600.0,
                max(x for x, _ in all_p4_pts) + 1600.0,
                max(y for _, y in all_p4_pts) + 1600.0,
            )
            ex_xs = [ctx.power_box[0]] + [float(a["pt"][0]) for a in aux_220v_list]
            ex_ys = [ctx.power_box[1]] + [float(a["pt"][1]) for a in aux_220v_list]
            r_aux = OrthogonalGridRouter(bnds4_a, p4_obs, step=85.0, dev_clearance=55.0, exact_xs=ex_xs, exact_ys=ex_ys)
            p4_existing_named: list[tuple[str, list[tuple[float, float]]]] = [("BVR4", bvr4)] + [(f"FEEDER_{k}", wp) for k, wp in p4_feeders_named]
            for rw in p4_pre:
                r_aux.reserve_path(rw, halo=1)
            for aux in sorted(aux_220v_list, key=lambda a: math.hypot(a["pt"][0] - ctx.power_box[0], a["pt"][1] - ctx.power_box[1])):
                aid = aux["id"]
                apt = tuple(map(float, aux["pt"]))
                abx = ctx.aux_220v_box(aux)
                path = r_aux.route(
                    "POWER_BOX", ctx.power_box, ctx.box_power, f"AUX_{aid}", apt, abx,
                    start_side="W" if "W" not in bvr_pwr_busy else None,
                    existing_named=p4_existing_named,
                )
                r_aux.reserve_path(path, halo=1)
                p4_existing_named.append((f"AUX220_{aid}", path))
                p4_aux_named.append((aid, path))

    # --- P005 Dual-Track DALI Lighting ---
    if routes_cfg.get("p005_chains"):
        from scx_auto_router import _make_dual_pair
        p5_pairs = []
        for idx, ch in enumerate(routes_cfg["p005_chains"]):
            kname = ch["hatch"]
            op, bp = _make_dual_pair([tuple(map(float, p)) for p in ch["pts"]], ctx.ac_hatches[kname], ctx.box_hatch, offset_dist=float(ch.get("offset", 75.0)))
            p5_pairs.append((f"{kname}_{idx}", op, bp))
    else:
        dali_fix = (
            [tuple(map(float, p)) for p in ctx.raw.get("spots_75", [])]
            + [tuple(map(float, p)) for p in ctx.raw.get("spots_55", [])]
            + [tuple(map(float, g["pt"])) for g in ctx.raw.get("grilles", [])]
        )
        p5_pairs = auto_route_p005_lighting(ctx.ac_hatches, ctx.box_hatch, dali_fix, offset_dist=75.0)

    def _resolve_led_start_pt(st: dict) -> tuple[float, float]:
        """Linear LED strips MUST be powered at a physical endpoint (p1 or p2), never mid-strip!"""
        p1 = tuple(map(float, st["p1"]))
        p2 = tuple(map(float, st["p2"]))
        is_rect = str(st.get("kind", "LINE")).upper() == "RECT"
        if is_rect or st.get("allow_mid_tap"):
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
    p6_loop_meta: dict[str, dict] = {}
    if routes_cfg.get("p006_loops"):
        p6_loops = []
        for idx, lp in enumerate(routes_cfg["p006_loops"]):
            kname = lp["hatch"]
            raw = simplify_ortho_polyline([tuple(map(float, p)) for p in lp["pts"]])
            tr = trim_polyline_endpoints(raw, start_half=(0.0, 0.0), end_half=ctx.box_hatch, margin=0.0, end_center=ctx.ac_hatches[kname])
            lnm = f"L{idx}_{kname}"
            p6_loops.append((lnm, raw[0], tr))
            p6_loop_meta[lnm] = {"cores": int(lp.get("cores", 3)), "label": str(lp.get("wire_label", ""))}
    else:
        starts: list[tuple[str, tuple[float, float], str | None]] = []
        p6_strip_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
        for idx, st in enumerate(ctx.raw.get("leds_ceiling", [])):
            lnm = f"LED{idx}"
            starts.append((lnm, _resolve_led_start_pt(st), st.get("hatch")))
            p6_loop_meta[lnm] = {"cores": int(st.get("cores", 3)), "label": str(st.get("wire_label", "")), "label_pt": st.get("label_pt")}
            if str(st.get("kind", "LINE")).upper() != "RECT":
                p6_strip_lines.append((tuple(map(float, st["p1"])), tuple(map(float, st["p2"]))))
        for idx, ch in enumerate(ctx.raw.get("chandeliers", [])):
            cpt, ch_hatch = _parse_chandelier(ch)
            lnm = f"CH{idx}"
            starts.append((lnm, cpt, ch_hatch))
            p6_loop_meta[lnm] = {"cores": 3, "label": ""}
        p6_loops = auto_route_p006_loops(ctx.ac_hatches, ctx.box_hatch, starts, clearance=40.0, strip_lines=p6_strip_lines)

    # --- P007 Woodwork LED Independent Sky-Blue Loops (#09) ---
    p7_loops: list[tuple[str, tuple[float, float], list[tuple[float, float]]]] = []
    if ctx.wood_loops_enabled and ctx.raw.get("leds_wood"):
        if routes_cfg.get("p007_loops"):
            for idx, lp in enumerate(routes_cfg["p007_loops"]):
                kname = lp["hatch"]
                raw = simplify_ortho_polyline([tuple(map(float, p)) for p in lp["pts"]])
                tr = trim_polyline_endpoints(raw, start_half=(0.0, 0.0), end_half=ctx.box_hatch, margin=0.0, end_center=ctx.ac_hatches[kname])
                p7_loops.append((f"WL{idx}_{kname}", raw[0], tr))
        else:
            w_starts: list[tuple[str, tuple[float, float], str | None]] = []
            p7_strip_lines: list[tuple[tuple[float, float], tuple[float, float]]] = []
            for idx, st in enumerate(ctx.raw.get("leds_wood", [])):
                w_starts.append((f"WLED{idx}", _resolve_led_start_pt(st), st.get("hatch")))
                if str(st.get("kind", "LINE")).upper() != "RECT":
                    p7_strip_lines.append((tuple(map(float, st["p1"])), tuple(map(float, st["p2"]))))
            p7_loops = auto_route_p006_loops(ctx.ac_hatches, ctx.box_hatch, w_starts, clearance=40.0, strip_lines=p7_strip_lines)

    # --- P009 Network & Security Balanced 3-Side CAT6 Fanout (#15) ---
    p9_cat6: list[tuple[str, list[tuple[float, float]]]] = []
    if ctx.net_sheet_no and ctx.weak_box:
        net_cfg = ctx.network_cfg
        wired_nodes: list[tuple[str, tuple[float, float], tuple[float, ...]]] = []
        net_obs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = [("WEAK_BOX", ctx.weak_box, ctx.box_weak)]
        if net_cfg.get("include_smart_box", True):
            wired_nodes.append(("SMART_BOX", ctx.smart_box, ctx.box_smart))
            net_obs.append(("SMART_BOX", ctx.smart_box, ctx.box_smart))
        for idx, ap in enumerate(net_cfg.get("aps", [])):
            nid = ap.get("id", f"AP{idx+1}")
            pt = tuple(map(float, ap["pt"]))
            bx = ctx._maybe_orig_box(pt, ap.get("box"), ctx.box_net_node)
            wired_nodes.append((nid, pt, bx))
            net_obs.append((nid, pt, bx))
        for idx, cam in enumerate(net_cfg.get("poe_cameras", [])):
            nid = cam.get("id", f"POE{idx+1}")
            pt = tuple(map(float, cam["pt"]))
            bx = ctx._maybe_orig_box(pt, cam.get("box"), ctx.box_net_node)
            wired_nodes.append((nid, pt, bx))
            net_obs.append((nid, pt, bx))
        for idx, wcam in enumerate(net_cfg.get("wireless_cameras", [])):
            nid = wcam.get("id", f"WCAM{idx+1}")
            pt = tuple(map(float, wcam["pt"]))
            bx = ctx._maybe_orig_box(pt, wcam.get("box"), ctx.box_net_node)
            net_obs.append((nid, pt, bx))
        if routes_cfg.get("p009_cat6"):
            nmap = {nid: (pt, bx) for nid, pt, bx in wired_nodes}
            for nid, raw in routes_cfg["p009_cat6"].items():
                if nid in nmap:
                    pt, bx = nmap[nid]
                    tr = trim_polyline_endpoints([tuple(map(float, p)) for p in raw], start_half=ctx.box_weak, end_half=bx, margin=0.0, start_center=ctx.weak_box, end_center=pt)
                    p9_cat6.append((f"CAT6_{nid}", tr))
        else:
            p9_cat6 = auto_route_network_balanced("WEAK_BOX", ctx.weak_box, ctx.box_weak, wired_nodes, net_obs, clearance=45.0)

    return {
        "p3_cat6": cat6_routes,
        "p3_dali": p3_dali_named,
        "p3_eib": eib_routes,
        "p4_bvr4": bvr4,
        "p4_feeders": p4_feeders_named,
        "p4_aux_220v": p4_aux_named,
        "p5_pairs": p5_pairs,
        "p6_loops": p6_loops,
        "p6_loop_meta": p6_loop_meta,
        "p7_loops": p7_loops,
        "p9_cat6": p9_cat6,
    }


def run_five_qa_gates(ctx: ScxProjectContext, r: dict) -> tuple[int, int, int, int, int]:
    """Run ALL FIVE hard geometric & engineering QA gates before touching AutoCAD!

    Returns (crossings, wire_device_overlaps, endpoint_gaps, missing_coverage, layout_violations).
    """
    hatches_devs = [(k, pt, ctx.box_hatch) for k, pt in ctx.ac_hatches.items()]
    p3_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = [("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    if ctx.weak_box:
        p3_devs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
    p3_devs.extend(hatches_devs)
    for p in ctx.raw.get("panels", []):
        p3_devs.append((f"PANEL_{p['id']}", tuple(map(float, p["pt"])), ctx.panel_box(p)))
    for s in ctx.raw.get("sensors", []):
        p3_devs.append((f"SENSOR_{s['id']}", tuple(map(float, s["pt"])), ctx.sensor_box(s)))
    for c in ctx.raw.get("curtains", []):
        p3_devs.append((f"CURTAIN_{c['id']}", tuple(map(float, c["pt"])), ctx.curtain_box(c)))
    for aux in ctx.raw.get("aux_220v_devices", []):
        if aux.get("show_on_p003", True):
            p3_devs.append((f"AUX_{aux['id']}", tuple(map(float, aux["pt"])), ctx.aux_220v_box(aux)))

    p3_all = (
        [(f"CAT6_{i}", wp) for i, wp in enumerate(r["p3_cat6"])]
        + [(f"DALI_{k}", wp) for k, wp in r["p3_dali"]]
        + [(f"EIB_{nm}", wp) for nm, wp in r["p3_eib"]]
    )
    p4_aux_devs = [(f"AUX_{a['id']}", tuple(map(float, a["pt"])), ctx.aux_220v_box(a)) for a in ctx.raw.get("aux_220v_devices", [])]
    p4_devs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)] + hatches_devs + p4_aux_devs
    p4_all = (
        [("BVR4", r["p4_bvr4"])]
        + [(f"FEEDER_{k}", wp) for k, wp in r["p4_feeders"]]
        + [(f"AUX220_{aid}", wp) for aid, wp in r.get("p4_aux_220v", [])]
    )
    p5_all = []
    for nm, op, bp in r["p5_pairs"]:
        p5_all.append((f"O_{nm}", op))
        p5_all.append((f"B_{nm}", bp))
    p6_all = [(nm, lp) for nm, _, lp in r["p6_loops"]]
    p7_all = [(nm, lp) for nm, _, lp in r.get("p7_loops", [])]
    p9_all = [(nm, wp) for nm, wp in r.get("p9_cat6", [])]
    p9_devs: list[tuple[str, tuple[float, float], tuple[float, ...]]] = []
    if ctx.net_sheet_no and ctx.weak_box:
        p9_devs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
        if ctx.network_cfg.get("include_smart_box", True):
            p9_devs.append(("SMART_BOX", ctx.smart_box, ctx.box_smart))
        for idx, ap in enumerate(ctx.network_cfg.get("aps", [])):
            pt = tuple(map(float, ap["pt"]))
            p9_devs.append((ap.get("id", f"AP{idx+1}"), pt, ctx._maybe_orig_box(pt, ap.get("box"), ctx.box_net_node)))
        for idx, cam in enumerate(ctx.network_cfg.get("poe_cameras", [])):
            pt = tuple(map(float, cam["pt"]))
            p9_devs.append((cam.get("id", f"POE{idx+1}"), pt, ctx._maybe_orig_box(pt, cam.get("box"), ctx.box_net_node)))
        for idx, wcam in enumerate(ctx.network_cfg.get("wireless_cameras", [])):
            pt = tuple(map(float, wcam["pt"]))
            p9_devs.append((wcam.get("id", f"WCAM{idx+1}"), pt, ctx._maybe_orig_box(pt, wcam.get("box"), ctx.box_net_node)))

    # --- GATE 1: Intra-system Wire Crossings + Single-Polyline 180-deg Self-Overlaps (#08) ---
    x_p3k = find_ortho_crossings([(nm, wp) for nm, wp in r["p3_eib"]])
    x_p3d = find_ortho_crossings([(k, wp) for k, wp in r["p3_dali"]])
    x_p3_cross_sys = [
        c for c in find_ortho_crossings(p3_all)
        if c[0].split("_", 1)[0] != c[1].split("_", 1)[0]
    ]
    x_p4 = find_ortho_crossings(p4_all)
    x_p5 = find_ortho_crossings(p5_all)
    x_p6 = find_ortho_crossings(p6_all)
    x_p7 = find_ortho_crossings(p7_all)
    x_p9 = find_ortho_crossings(p9_all)
    n_cross = len(x_p3k) + len(x_p3d) + len(x_p4) + len(x_p5) + len(x_p6) + len(x_p7) + len(x_p9)
    print(f"[QA GATE 1 — Crossings & Self-180] P003_KNX={len(x_p3k)}, P003_DALI={len(x_p3d)}, P003_CROSS_SYS={len(x_p3_cross_sys)} (advisory), P004={len(x_p4)}, P005={len(x_p5)}, P006={len(x_p6)}, P007={len(x_p7)}, P009={len(x_p9)}")
    for tag, xs in (("P003_KNX", x_p3k), ("P003_DALI", x_p3d), ("P003_CROSS_SYS", x_p3_cross_sys), ("P004", x_p4), ("P005", x_p5), ("P006", x_p6), ("P007", x_p7), ("P009", x_p9)):
        for a, bn, cx, cy in xs[:8]:
            print(f"   [CROSS {tag}] {a} x {bn} @ ({cx:.0f}, {cy:.0f})")

    # --- GATE 2: Wire vs Non-Target Device Overlaps ---
    ov_p3 = find_wire_device_overlaps(p3_all, p3_devs, clearance=40.0)
    ov_p4 = find_wire_device_overlaps(p4_all, p4_devs, clearance=45.0)
    ov_p5 = find_wire_device_overlaps(p5_all, hatches_devs, clearance=30.0)
    ov_p6 = find_wire_device_overlaps(p6_all, hatches_devs, clearance=30.0)
    ov_p7 = find_wire_device_overlaps(p7_all, hatches_devs, clearance=30.0)
    ov_p9 = find_wire_device_overlaps(p9_all, p9_devs, clearance=25.0) if p9_all else []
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
    for wn, _, lp in r.get("p7_loops", []):
        dn, d = _nearest_gap(lp[-1], hatches_devs)
        if d > 4.0:
            gaps.append(("P007", f"{wn}.end", dn, d))
    for wn, wp in p9_all:
        for side, ep in (("start", wp[0]), ("end", wp[-1])):
            dn, d = _nearest_gap(ep, p9_devs)
            if d > 4.0:
                gaps.append(("P009", f"{wn}.{side}", dn, d))
    print(f"[QA GATE 3 — Endpoint Gaps >4mm] total={len(gaps)}")
    for tag, wn, dn, d in gaps[:8]:
        print(f"   [GAP {tag}] {wn} -> {dn}: {d:.1f}mm")

    # --- GATE 4: 100% Engineering Coverage (BLOCKS unwired spotlights/devices!) ---
    missing: list[str] = []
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
    adj: dict[str, set[str]] = {"SMART_BOX": set()}
    knx_only_devs = [("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    for dn, pt, bx in p3_devs:
        if dn.startswith(("PANEL_", "SENSOR_", "CURTAIN_")):
            knx_only_devs.append((dn, pt, bx))
            adj[dn] = set()
    for _, wp in r["p3_eib"]:
        d_a, da = _nearest_gap(wp[0], knx_only_devs)
        d_b, db = _nearest_gap(wp[-1], knx_only_devs)
        if da <= 18.0 and db <= 18.0 and d_a != d_b:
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

    # 4d. P006 & P007: every ceiling LED/chandelier and enabled wood LED must have a sky-blue loop!
    exp_p6 = len(ctx.raw.get("leds_ceiling", [])) + len(ctx.raw.get("chandeliers", []))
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
        )
        if len(r.get("p9_cat6", [])) < exp_p9:
            missing.append(f"P009 CAT6={len(r.get('p9_cat6', []))} < expected {exp_p9}")

    print(f"[QA GATE 4 — 100% Coverage] missing={len(missing)} (P005 unwired lights={len(unwired_lights)})")
    for m in missing[:10]:
        print(f"   [MISSING] {m}")

    # --- Terminal Dogleg Diagnostic (#03) ---
    doglegs = find_terminal_doglegs(p3_all + p4_all + p6_all + p7_all + p9_all, max_dogleg=85.0)
    print(f"[QA INFO — Terminal Doglegs <85mm] count={len(doglegs)}")
    for dnm, dlen, dx, dy in doglegs[:6]:
        print(f"   [DOGLEG] {dnm} step={dlen:.1f}mm @ ({dx:.0f}, {dy:.0f})")

    # --- GATE 5: Layout Integrity (Device-vs-Device Overlaps + Safe A3 Canvas Bounds!) ---
    layout_errs: list[str] = []
    # 5a. Device-vs-device overlaps on P003, P004 AND globally across all 3 wall cabinets (POWER/SMART/WEAK)
    wall_hubs = [("POWER_BOX", ctx.power_box, ctx.box_power), ("SMART_BOX", ctx.smart_box, ctx.box_smart)]
    if ctx.weak_box:
        wall_hubs.append(("WEAK_BOX", ctx.weak_box, ctx.box_weak))
    for tag, devs in (("HUBS", wall_hubs), ("P003", p3_devs), ("P004", p4_devs)):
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
    for dn, (rx, ry), bx in p3_devs + p4_devs:
        lx, by, rx_b, ty = _unpack_box(bx)
        px0, py0 = ctx.pt(0.0, rx - lx, ry - by)
        px1, py1 = ctx.pt(0.0, rx + rx_b, ry + ty)
        if px0 < SAFE_XMIN - 150 or px1 > SAFE_XMAX + 150 or py0 < SAFE_YMIN - 150 or py1 > SAFE_YMAX + 150:
            layout_errs.append(f"Out of safe A3 canvas: {dn} -> X=[{px0:.0f}..{px1:.0f}] Y=[{py0:.0f}..{py1:.0f}]")

    print(f"[QA GATE 5 — Layout Integrity (No Stacked Devices / Inside Frame)] issues={len(layout_errs)}")
    for le in layout_errs[:10]:
        print(f"   [LAYOUT] {le}")

    return n_cross, n_ov, len(gaps), len(missing), len(layout_errs)


def render_previews(ctx: ScxProjectContext, r: dict) -> None:
    from PIL import Image, ImageDraw

    plan_segs = ctx.load_segments("plan")
    ceil_segs = ctx.load_segments("ceil") or plan_segs
    W, H = 1800, 1500
    all_xs = [ctx.smart_box[0], ctx.power_box[0]] + [p[0] for p in ctx.ac_hatches.values()] + [s[0] for s in plan_segs] + [s[2] for s in plan_segs]
    all_ys = [ctx.smart_box[1], ctx.power_box[1]] + [p[1] for p in ctx.ac_hatches.values()] + [s[1] for s in plan_segs] + [s[3] for s in plan_segs]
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
    im.save(ctx.out_qa_dir / "preview_P003.png")

    im, dr = _base(plan_segs)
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
    im.save(ctx.out_qa_dir / "preview_P004.png")

    im, dr = _base(ceil_segs)
    for _, op, bp in r["p5_pairs"]:
        dr.line([tp(p) for p in op], fill=(245, 120, 0), width=3)
        dr.line([tp(p) for p in bp], fill=(30, 60, 220), width=2)
    for sp in ctx.raw.get("spots_75", []) + ctx.raw.get("spots_55", []):
        x, y = tp(tuple(sp))
        dr.ellipse([x - 7, y - 7, x + 7, y + 7], outline=(240, 130, 0), width=2)
    for pt in ctx.ac_hatches.values():
        x, y = tp(pt)
        dr.rectangle([x - 18, y - 18, x + 18, y + 18], outline=(220, 0, 0), width=2)
    im.save(ctx.out_qa_dir / "preview_P005.png")

    im, dr = _base(ceil_segs)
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
    im.save(ctx.out_qa_dir / "preview_P006.png")

    saved_tags = ["preview_P003..P006.png"]
    if r.get("p7_loops"):
        im, dr = _base(plan_segs)
        for st in ctx.raw.get("leds_wood", []):
            dr.line([tp(tuple(st["p1"])), tp(tuple(st["p2"]))], fill=(230, 0, 0), width=2)
        for _, dot_pt, lp in r["p7_loops"]:
            dr.line([tp(p) for p in lp], fill=(0, 130, 240), width=2)
            dx, dy = tp(dot_pt)
            dr.ellipse([dx - 5, dy - 5, dx + 5, dy + 5], fill=(0, 130, 240))
        for pt in ctx.ac_hatches.values():
            _draw_box(dr, pt, ctx.box_hatch, (220, 0, 0))
        im.save(ctx.out_qa_dir / "preview_P007.png")
        saved_tags.append("preview_P007.png")

    if ctx.net_sheet_no and ctx.weak_box:
        im, dr = _base(plan_segs)
        for _, wp in r.get("p9_cat6", []):
            dr.line([tp(p) for p in wp], fill=(0, 130, 220), width=3)
        _draw_box(dr, ctx.weak_box, ctx.box_weak, (0, 140, 220))
        if ctx.network_cfg.get("include_smart_box", True):
            _draw_box(dr, ctx.smart_box, ctx.box_smart, (0, 180, 180))
        for nk in ("aps", "poe_cameras", "wireless_cameras"):
            for item in ctx.network_cfg.get(nk, []):
                cx_, cy_ = tp(tuple(map(float, item["pt"])))
                rr = max(14.0, 480.0 * S)
                dr.ellipse([cx_ - rr, cy_ - rr, cx_ + rr, cy_ + rr], outline=(230, 0, 0), width=2)
                dr.ellipse([cx_ - 6, cy_ - 6, cx_ + 6, cy_ + 6], fill=(0, 110, 220) if nk != "wireless_cameras" else (220, 120, 0))
        im.save(ctx.out_qa_dir / f"preview_{ctx.net_sheet_no}.png")
        saved_tags.append(f"preview_{ctx.net_sheet_no}.png")
    print(f"Saved offline route previews -> {ctx.out_qa_dir}/ ({', '.join(saved_tags)})")


def draw_p001_cabinet(b: ScxDrawingBuilder, ox: float, ctx: ScxProjectContext) -> None:
    """Real-width DIN-rail cabinet auto-layout with automatic row wrapping across Rows 1/2/3 (NEVER overflows!)."""
    cab = ctx.raw.get("cabinet", {})
    DIN_SC = 21.083916
    RAIL_LEFT, RAIL_RIGHT = 8050.0, 17200.0
    ROW_YS = [12328.4, 8741.4, 5154.4]

    b.place_block("SCX_CABINET_3ROW", ox + 12632.4, 9173.0, sx=DIN_SC, layer="SCX-设备-智能点位")
    b.add_mtext("SCX-图例与文字", ox + 12632.4, 17350.0, cab.get("title", "智能机柜：三排54位DIN导轨箱"), height=250.0, attach=5, color=7, bold=True)

    # Support either unified `modules` list or explicit `row1`/`row2`/`row3` (each still auto-wraps if wide!)
    explicit_rows = [
        (0, cab.get("row1", [])),
        (1, cab.get("row2", [])),
        (2, cab.get("row3", [])),
    ]
    if not any(arr for _, arr in explicit_rows):
        explicit_rows = [(0, cab.get("modules", [
            {"block": "SCX_MOD_2P_VIGI", "label": "照明单片漏保"},
            {"block": "SCX_MOD_MEANWELL_24V", "label": "24V辅助电源\\PHDR-100-24N"},
            {"block": "SCX_MOD_HDL_KNX_PSU", "label": "KNX电源模块\\PHDL M/P960.1"},
            {"block": "SCX_MOD_HDL_DALI", "label": "DALI调光模块1\\PHDL M/DALI.1.03C"},
            {"block": "SCX_MOD_HDL_DALI", "label": "DALI调光模块2\\PHDL M/DALI.1.03C"},
            {"block": "SCX_MOD_YCZNWL_GW", "label": "KNX融合网关\\PYcznwl AI"},
        ]))]

    row_cursor = [RAIL_LEFT, RAIL_LEFT, RAIL_LEFT]
    for start_row, mods in explicit_rows:
        r_idx = start_row
        for m in mods:
            blk = m["block"]
            w_mm = float(ctx.meta.get(blk, {}).get("width", 72.0))
            h_mm = float(ctx.meta.get(blk, {}).get("height", 90.0))
            w_draw = w_mm * DIN_SC
            # Wrap to next DIN rail row if this module would exceed the cabinet right border!
            while r_idx < 2 and row_cursor[r_idx] + w_draw > RAIL_RIGHT:
                r_idx += 1
            mx = row_cursor[r_idx] + 0.5 * w_draw
            my = ROW_YS[r_idx]
            b.place_block(blk, ox + mx, my, sx=DIN_SC, layer="SCX-设备-智能点位")
            lbl_y = my - 0.5 * h_mm * DIN_SC - 180.0
            b.add_mtext("SCX-图例与文字", ox + mx, lbl_y, m["label"], height=112.0, attach=2, color=1, bold=True)
            row_cursor[r_idx] += w_draw + 45.0

    for r_i in range(3):
        if row_cursor[r_i] == RAIL_LEFT:
            b.add_mtext("SCX-图例与文字", ox + 12632.4, ROW_YS[r_i], "预留 DIN 导轨扩展位（电源/弱电理线区）", height=190.0, attach=5, color=8)
    if cab.get("note"):
        b.add_mtext("SCX-图例与文字", ox + 12632.4, 1250.0, cab["note"], height=185.0, attach=5, color=7)


def draw_p002_standard(b: ScxDrawingBuilder, ox: float, ctx: ScxProjectContext) -> None:
    """Dynamic 沈晨笑标准版 v3.1 KNX System Diagram: omits 0-count loads, native 4/6/8-key panels, 0.00mm flush joints."""
    W_MAIN, W_WIRE = 22.0, 18.0
    sys_cfg = ctx.raw.get("system_diagram", {})
    n_k = len(ctx.ac_hatches)
    k_range = f"K1-K{n_k}" if n_k > 1 else "K1"
    n_s75 = len(ctx.raw.get("spots_75", []))
    n_s55 = len(ctx.raw.get("spots_55", []))
    n_gr = len(ctx.raw.get("grilles", []))
    n_ch = len(ctx.raw.get("chandeliers", []))
    n_p4 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) <= 4)
    n_p6 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) == 6)
    n_p8 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) >= 8)
    n_sen = len(ctx.raw.get("sensors", []))
    n_open = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind", "open") == "open")
    n_roll = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind") == "roller")
    n_c_drv = int(sys_cfg.get("ceiling_led_drivers", len(ctx.raw.get("leds_ceiling", []))))
    n_w_drv = int(sys_cfg.get("wood_led_drivers", len(ctx.raw.get("leds_wood", []))))
    n_dr = int(sys_cfg.get("dr_relay_count", max(1, n_ch)))

    # Strong Power Box -> 2P Leakage Breaker -> Main Switch (0.00mm flush!)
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

    # Box 1: Dynamic DALI-2 loads (omit any 0-count circles cleanly!)
    dual_ch_single_dali = bool(sys_cfg.get("dual_ch_single_dali_module", False))
    n_rgbw_drv = int(sys_cfg.get("rgbw_led_drivers", 0))
    mods = sys_cfg.get("cabinet_modules_p002", [
        "KNX电源\\PHDL M/P960.1",
        "辅助电源24V\\PHDR-100-24N",
        "DALI模块1\\PHDL M/DALI.1.03C",
        "DALI模块2\\PHDL M/DALI.1.03C",
        "KNX融合网关\\PYcznwl AI",
    ])
    n_mods = max(1, len(mods))
    if n_mods == 5:
        m_xs = [5950.0, 7850.0, 9800.0, 11750.0, 13750.0]
        m_hw = 780.0
    else:
        slot_w = 9600.0 / n_mods
        m_xs = [round(5150.0 + (i + 0.5) * slot_w, 1) for i in range(n_mods)]
        m_hw = min(780.0, round(slot_w * 0.43, 1))
    # Auto-resolve DALI module tap coordinates from actual module positions so wires land 0.00mm flush!
    dali_slots = [i for i, ml in enumerate(mods) if "DALI" in ml.upper()]
    if dual_ch_single_dali and dali_slots:
        dm_x = m_xs[dali_slots[0]]
        dali1_x = round(dm_x - min(380.0, m_hw * 0.55), 1)
        dali2_x = round(dm_x + min(380.0, m_hw * 0.55), 1)
    elif len(dali_slots) >= 2:
        dali1_x, dali2_x = m_xs[dali_slots[0]], m_xs[dali_slots[1]]
    elif len(dali_slots) == 1:
        dm_x = m_xs[dali_slots[0]]
        dali1_x, dali2_x = round(dm_x - 320.0, 1), round(dm_x + 320.0, 1)
    else:
        dali1_x = 9350.0 if dual_ch_single_dali else 9850.0
        dali2_x = 10250.0 if dual_ch_single_dali else 11800.0
    box1_items: list[str] = []
    if n_s75: box1_items.append(f"75射灯\\P({n_s75}只)")
    if n_s55: box1_items.append(f"55射灯\\P({n_s55}只)")
    if n_gr: box1_items.append(f"格栅灯\\P({n_gr}只)")
    if n_c_drv: box1_items.append(f"吊顶灯带\\P({n_c_drv}驱)")
    if not box1_items:
        box1_items = ["DALI调光\\P照明回路"]
    b1_xs = [16750.0 + i * (5350.0 / max(1, len(box1_items) - 1)) for i in range(len(box1_items))] if len(box1_items) > 1 else [19325.0]
    b1_last = b1_xs[-1]

    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 12800.0), (ox + 22950.0, 12800.0), (ox + 22950.0, 16250.0), (ox + 15700.0, 16250.0)], closed=True, color=3, const_width=W_WIRE)
    b1_hdr_parts = [f"射灯{n_s75+n_s55}"]
    if n_gr:
        b1_hdr_parts.append(f"格栅{n_gr}")
    if n_c_drv:
        b1_hdr_parts.append(f"吊顶灯带{n_c_drv}驱")
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 15980.0, f"DALI-2 双色温调光（{' / '.join(b1_hdr_parts)}）", height=175.0, attach=1, color=3, bold=True)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13915.0, 14100.0), (ox + b1_last - 95.0 + 9.0, 14100.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 13915.0, 13750.0), (ox + b1_last + 9.0, 13750.0)], color=1, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 14420.0, "BV 1*1.5 零", height=160.0, attach=5, color=5)
    b.add_mtext("SCX-图例与文字", ox + 14820.0, 13450.0, "BV 1*1.5 火", height=160.0, attach=5, color=1)
    b.add_lwpoly("SCX-图例与文字", [(ox + dali1_x, 6250.0), (ox + dali1_x, 13200.0), (ox + b1_last + 95.0 + 9.0, 13200.0)], color=7, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + dali1_x - 360.0, 11400.0, "DALI总线1\\PRVVP 2*0.75屏蔽线", height=180.0, attach=6, color=170)

    cy1, r_cir = 14880.0, 340.0
    y_ch95 = cy1 - math.sqrt(r_cir**2 - 95.0**2)
    for fx, lbl in zip(b1_xs, box1_items):
        b.add_circle("SCX-图例与文字", ox + fx, cy1, r_cir, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, cy1, lbl, height=130.0, attach=5, color=1)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx - 95.0, y_ch95), (ox + fx - 95.0, 14100.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx, cy1 - r_cir), (ox + fx, 13750.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx + 95.0, y_ch95), (ox + fx + 95.0, 13200.0)], color=7, const_width=W_WIRE)

    # Box 2: Dynamic Woodwork/Low LED + RGBW 5-Core LED + DR Switching Relay OR Panel-Relay Switched Loads
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 8850.0), (ox + 22950.0, 8850.0), (ox + 22950.0, 12150.0), (ox + 15700.0, 12150.0)], closed=True, color=3, const_width=W_WIRE)
    b2_circles: list[tuple[float, str, bool]] = []
    if n_dr > 0:
        b2_hdr = f"木作柜体调光灯带（驱动×{n_w_drv}）& 雷特DR开闭模块（×{n_dr}）" if n_w_drv > 0 else f"普通开关吊灯/壁灯 & 雷特DR开闭模块（×{n_dr}）"
        if n_w_drv > 0:
            b2_circles.append((17300.0, f"立面/木作灯带\\P({n_w_drv}只驱)", True))
        b2_circles.append((19550.0 if n_w_drv > 0 else 18250.0, f"普通吊灯\\P({max(1, n_ch)}盏/DR)", True))
        b2_dali_end, b2_n_end, b2_l_end = 21869.0, 21669.0, 21759.0
    else:
        b2_specs: list[tuple[str, bool]] = []
        hdr_parts: list[str] = []
        if n_w_drv > 0:
            b2_specs.append((f"木作/低位灯带\\P({n_w_drv}只驱)", True))
            hdr_parts.append(f"木作/低位灯带（驱动×{n_w_drv}）")
        if n_rgbw_drv > 0:
            b2_specs.append((f"RGBW彩光灯带\\P({n_rgbw_drv}驱/五芯)", True))
            hdr_parts.append(f"电竞室RGBW彩光（{n_rgbw_drv}驱/五芯线）")
        if n_ch > 0:
            b2_specs.append((f"普通开闭灯\\P({n_ch}盏/面板控)", False))
            hdr_parts.append(f"面板继电器开闭灯（×{n_ch}）")
        if not b2_specs:
            b2_specs.append(("备用DALI回路", True))
            hdr_parts.append("DALI-2 扩展调光回路")
        b2_hdr = " & ".join(hdr_parts)
        if len(b2_specs) == 1:
            b2_xs = [19325.0]
        elif len(b2_specs) == 2:
            b2_xs = [17650.0, 21000.0]
        else:
            b2_xs = [17100.0, 19325.0, 21550.0]
        for bx_c, (lbl_c, use_d) in zip(b2_xs, b2_specs):
            b2_circles.append((bx_c, lbl_c, use_d))
        last_dali_x = max((fx for fx, _, use_d in b2_circles if use_d), default=b2_circles[-1][0])
        last_all_x = b2_circles[-1][0]
        b2_dali_end = last_dali_x + 99.0
        b2_n_end = last_all_x - 81.0
        b2_l_end = last_all_x + 9.0
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 11880.0, b2_hdr, height=175.0, attach=1, color=3, bold=True)
    cy2 = 10950.0
    y_ch90 = cy2 - math.sqrt(r_cir**2 - 90.0**2)
    b.add_lwpoly("SCX-图例与文字", [(ox + dali2_x, 6250.0), (ox + dali2_x, 9350.0), (ox + b2_dali_end, 9350.0)], color=7, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + dali2_x + 250.0, 8950.0, "DALI总线2\\PRVVP 2*0.75屏蔽线", height=175.0, attach=1, color=170)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11500.0, 14100.0), (ox + 11500.0, 10150.0), (ox + b2_n_end, 10150.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 11100.0, 13750.0), (ox + 11100.0, 9850.0), (ox + b2_l_end, 9850.0)], color=1, const_width=W_WIRE)
    for fx, lbl, use_dali in b2_circles:
        b.add_circle("SCX-图例与文字", ox + fx, cy2, r_cir, color=1)
        b.add_mtext("SCX-图例与文字", ox + fx, cy2, lbl, height=122.0, attach=5, color=1)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx - 90.0, y_ch90), (ox + fx - 90.0, 10150.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + fx, cy2 - r_cir), (ox + fx, 9850.0)], color=1, const_width=W_WIRE)
        if use_dali:
            b.add_lwpoly("SCX-图例与文字", [(ox + fx + 90.0, y_ch90), (ox + fx + 90.0, 9350.0)], color=7, const_width=W_WIRE)
    if n_dr > 0:
        b.place_block("SCX_MOD_DR_RELAY", ox + 21750.0, 10850.0, sx=16.0, layer="SCX-设备-智能点位")
        b.add_lwpoly("SCX-图例与文字", [(ox + 21660.0, 10410.0), (ox + 21660.0, 10150.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + 21750.0, 10410.0), (ox + 21750.0, 9850.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + 21860.0, 10410.0), (ox + 21860.0, 9350.0)], color=7, const_width=W_WIRE)

    # Bottom-left Green Box: Smart Cabinet Modules (dynamic N-slot auto-layout!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 4950.0, 4650.0), (ox + 14950.0, 4650.0), (ox + 14950.0, 6750.0), (ox + 4950.0, 6750.0)], closed=True, color=3, const_width=W_WIRE)
    lbl_h_m = 130.0 if n_mods <= 5 else 112.0
    for mx, mlbl in zip(m_xs, mods):
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - m_hw, 4920.0), (ox + mx + m_hw, 4920.0), (ox + mx + m_hw, 6250.0), (ox + mx - m_hw, 6250.0)], closed=True, color=3, const_width=14.0)
        b.add_mtext("SCX-图例与文字", ox + mx, 5600.0, mlbl, height=lbl_h_m, attach=5, color=7, bold=True)

    tap_dx = min(200.0, round(m_hw * 0.28, 1))
    b.add_lwpoly("SCX-图例与文字", [(ox + 5350.0, 12773.0), (ox + 5350.0, 7200.0), (ox + m_xs[-1] - tap_dx + 9.0, 7200.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 5750.0, 12773.0), (ox + 5750.0, 6950.0), (ox + m_xs[-1] + tap_dx + 9.0, 6950.0)], color=1, const_width=W_WIRE)
    for mx in m_xs:
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - tap_dx, 7200.0), (ox + mx - tap_dx, 6250.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mx + tap_dx, 6950.0), (ox + mx + tap_dx, 6250.0)], color=1, const_width=W_WIRE)

    for mx in m_xs[2:]:
        b.add_lwpoly("SCX-图例与文字", [(ox + mx - 70.0, 4920.0), (ox + mx - 70.0, 4150.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mx + 70.0, 4920.0), (ox + mx + 70.0, 3950.0)], color=7, const_width=W_WIRE)
    aux24_x = m_xs[1] if len(m_xs) >= 2 else m_xs[0]
    gw_slots = [i for i, ml in enumerate(mods) if any(k in ml.upper() for k in ("YCZNWL", "THINKA", "HOMEKIT", "融合", "网关", "K19", "空调"))]
    aux24_end = m_xs[gw_slots[-1]] - 220.0 if gw_slots else (m_xs[-1] - 220.0)
    b.add_lwpoly("SCX-图例与文字", [(ox + aux24_x, 4920.0), (ox + aux24_x, 3550.0), (ox + aux24_end, 3550.0), (ox + aux24_end, 4920.0)], color=2, const_width=16.0)
    for gwi in gw_slots[:-1]:
        gx = m_xs[gwi] - 220.0
        if gx > aux24_x + 100.0:
            b.add_lwpoly("SCX-图例与文字", [(ox + gx, 3550.0), (ox + gx, 4920.0)], color=2, const_width=16.0)
    b.add_mtext("SCX-图例与文字", ox + 9800.0, 3300.0, "24V辅助供电 + EIB四芯屏蔽总线", height=175.0, attach=2, color=100)

    # Merged Lower-Right Green Box: Dynamic 4/6/8-Key Panels, Sensors & 4-Wire Curtain Motors (omits any 0-count items #11!)
    b.add_lwpoly("SCX-图例与文字", [(ox + 15700.0, 920.0), (ox + 22950.0, 920.0), (ox + 22950.0, 8250.0), (ox + 15700.0, 8250.0)], closed=True, color=3, const_width=W_WIRE)
    b.add_mtext("SCX-图例与文字", ox + 15900.0, 7950.0, "KNX 智能面板 / 人体存在传感器 / 智能窗帘电机", height=180.0, attach=1, color=3, bold=True)

    knx_top_items: list[tuple[str, float, str, float]] = []
    panel_counts: dict[int, int] = {}
    for p in ctx.raw.get("panels", []):
        kk = int(p.get("keys", 8))
        norm_k = 1 if kk <= 1 else (2 if kk == 2 else (3 if kk == 3 else (4 if kk <= 4 else (6 if kk <= 6 else 8))))
        panel_counts[norm_k] = panel_counts.get(norm_k, 0) + 1
    p_sc = 4.4 if (len(panel_counts) + (1 if n_sen else 0)) <= 3 else 3.8
    p_ybot = 6150.0 - 60.0 * p_sc
    for kk in (1, 2, 3, 4, 6, 8):
        if panel_counts.get(kk, 0) > 0:
            knx_top_items.append((panel_block_name(kk), p_sc, f"{kk}键面板×{panel_counts[kk]}", p_ybot))
    if n_sen > 0:
        knx_top_items.append(("SCX_PRESENCE_SENSOR", 2.2, f"人在传感器×{n_sen}", 5829.0))
    if not knx_top_items:
        knx_top_items.append(("SCX_KNX_PANEL_8", 4.4, "KNX智能面板", 5886.0))

    if len(knx_top_items) == 1:
        top_xs = [19325.0]
    elif len(knx_top_items) == 2:
        top_xs = [17600.0, 21050.0]
    elif len(knx_top_items) == 3:
        top_xs = [16850.0, 19150.0, 21450.0]
    else:
        n_ti = len(knx_top_items)
        span_x = 5400.0
        top_xs = [16600.0 + i * (span_x / (n_ti - 1)) for i in range(n_ti)]

    cur_items: list[tuple[str, str]] = []
    if n_open > 0:
        cur_items.append(("SCX_OPEN_CURTAIN_MOTOR", f"开合帘电机×{n_open}"))
    if n_roll > 0:
        cur_items.append(("SCX_ROLLER_MOTOR", f"卷帘电机×{n_roll}"))
    if not cur_items:
        cur_items = [("SCX_OPEN_CURTAIN_MOTOR", "预留窗帘电机")]
    cur_xs = [19325.0] if len(cur_items) == 1 else [17250.0, 21150.0]

    eib_red_end = max(top_xs[-1] - 70.0, cur_xs[-1] + 110.0) + 9.0
    eib_blk_end = max(top_xs[-1] + 70.0, cur_xs[-1] - 110.0) + 9.0
    b.add_lwpoly("SCX-图例与文字", [(ox + m_xs[0] - 80.0, 4920.0), (ox + m_xs[0] - 80.0, 4150.0), (ox + eib_red_end, 4150.0)], color=1, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + m_xs[0] + 80.0, 4920.0), (ox + m_xs[0] + 80.0, 3950.0), (ox + eib_blk_end, 3950.0)], color=7, const_width=W_WIRE)

    for (blk, sc, lbl, y_bot), dx in zip(knx_top_items, top_xs):
        b.place_block(blk, ox + dx, 6150.0, sx=sc, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox + dx, 7050.0, lbl, height=160.0, attach=2, color=7)
        b.add_lwpoly("SCX-图例与文字", [(ox + dx - 70.0, y_bot), (ox + dx - 70.0, 4150.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + dx + 70.0, y_bot), (ox + dx + 70.0, 3950.0)], color=7, const_width=W_WIRE)

    mot_y = 2900.0
    for (cblk, clbl), mcx in zip(cur_items, cur_xs):
        b.place_block(cblk, ox + mcx, mot_y, sx=2.4, rot=0.0, layer="SCX-设备-智能点位")
        b.add_mtext("SCX-图例与文字", ox + mcx, 1680.0, clbl, height=160.0, attach=2, color=7)
    b.add_mtext("SCX-图例与文字", ox + 19325.0, 1220.0, "KNX 智能窗帘电机（EIB总线直控 + 预留220V电源）", height=175.0, attach=5, color=3, bold=True)

    last_cur_x = cur_xs[-1]
    b.add_lwpoly("SCX-图例与文字", [(ox + 2450.0, 9150.0), (ox + 2450.0, 1850.0), (ox + last_cur_x - 101.0, 1850.0)], color=5, const_width=W_WIRE)
    b.add_lwpoly("SCX-图例与文字", [(ox + 3050.0, 9600.0), (ox + 3050.0, 2050.0), (ox + last_cur_x + 119.0, 2050.0)], color=1, const_width=W_WIRE)
    for mcx in cur_xs:
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx - 110.0, 3950.0), (ox + mcx - 110.0, mot_y + 57.0)], color=7, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx + 110.0, 4150.0), (ox + mcx + 110.0, mot_y + 57.0)], color=1, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx - 110.0, 1850.0), (ox + mcx - 110.0, mot_y - 57.0)], color=5, const_width=W_WIRE)
        b.add_lwpoly("SCX-图例与文字", [(ox + mcx + 110.0, 2050.0), (ox + mcx + 110.0, mot_y - 57.0)], color=1, const_width=W_WIRE)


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
) -> tuple[list[dict], dict]:
    """Compute human-calibrated v3.3.4 P008 closed wall-to-wall X & Y lighting dimensions for native AutoCAD DIMENSIONs.

    Features:
      - Closed wall-to-wall continuous collinear chains (Wall_A -> L0 -> ... -> Lk -> Wall_B) for site self-check
      - Tray/cove inner-border anchoring for fixtures centered strictly inside a closed recessed ceiling tray
      - Doorway bridging (including short >=120mm jambs) so lamps never chain across room doorways
      - Automatic narrow-segment (<450mm) alternate-side text stagger (zero '350350' crowding!)
    """
    n_fix = len(fixtures)
    if n_fix == 0:
        return [], {"total_fixtures": 0, "total_dims": 0, "miss_x": [], "miss_y": [], "text_overlaps": 0}

    all_walls = list(wall_segs)
    if plan_segs and ceil_segs:
        all_walls.extend(_detect_shared_double_line_partitions(plan_segs, ceil_segs))

    v_walls = [s for s in all_walls if abs(s[0] - s[2]) < 8.0 and abs(s[3] - s[1]) >= 240.0]
    h_walls = [s for s in all_walls if abs(s[1] - s[3]) < 8.0 and abs(s[2] - s[0]) >= 240.0]
    v_jambs = [s for s in all_walls if abs(s[0] - s[2]) < 8.0 and abs(s[3] - s[1]) >= 120.0]
    h_jambs = [s for s in all_walls if abs(s[1] - s[3]) < 8.0 and abs(s[2] - s[0]) >= 120.0]
    cove_v, cove_h = _extract_cove_only_borders(plan_segs or [], ceil_segs or [])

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
        c_t = [wy for wx1, wy, wx2, _ in cove_h if wx1 <= fx <= wx2 and 350.0 <= (wy - fy) <= 2600.0 and not crosses_h_wall(wy, fy, fx, include_doors=True)]
        c_b = [wy for wx1, wy, wx2, _ in cove_h if wx1 <= fx <= wx2 and 350.0 <= (fy - wy) <= 2600.0 and not crosses_h_wall(wy, fy, fx, include_doors=True)]
        if c_l and c_r and c_t and c_b:
            near_t, near_b = min(c_t), max(c_b)
            t_outer = max(y for y in c_t if y <= near_t + 180.0)
            b_outer = min(y for y in c_b if y >= near_b - 180.0)
            return True, t_outer, b_outer
        return False, None, None

    def nearest_v_wall(fx: float, fy: float, side: str, max_d_cap: float = 6800.0) -> tuple[float, float, float, int] | None:
        for tier, (span_tol, max_d) in enumerate(((110.0, max_d_cap), (650.0, min(3600.0, max_d_cap)), (1400.0, max_d_cap)), start=1):
            cands = []
            for wx, wy1, _, wy2 in v_walls:
                ylo, yhi = min(wy1, wy2), max(wy1, wy2)
                if ylo - span_tol <= fy <= yhi + span_tol:
                    d = (fx - wx) if side == "L" else (wx - fx)
                    if 50.0 <= d <= max_d and not crosses_v_wall(wx, fx, fy, include_doors=True):
                        cands.append((d, wx, min(max(fy, ylo), yhi)))
            if cands:
                d_b, wx_b, ry_b = min(cands, key=lambda t: t[0])
                return wx_b, d_b, ry_b, tier
        return None

    def nearest_h_wall(fx: float, fy: float, side: str, max_d_cap: float = 6800.0) -> tuple[float, float, float, int] | None:
        for tier, (span_tol, max_d) in enumerate(((110.0, max_d_cap), (650.0, min(3600.0, max_d_cap)), (1400.0, max_d_cap)), start=1):
            cands = []
            for wx1, wy, wx2, _ in h_walls:
                xlo, xhi = min(wx1, wx2), max(wx1, wx2)
                if xlo - span_tol <= fx <= xhi + span_tol:
                    d = (wy - fy) if side == "T" else (fy - wy)
                    if 50.0 <= d <= max_d and not crosses_h_wall(wy, fy, fx, include_doors=True):
                        cands.append((d, wy, min(max(fx, xlo), xhi)))
            if cands:
                d_b, wy_b, rx_b = min(cands, key=lambda t: t[0])
                return wy_b, d_b, rx_b, tier
        return None

    def _wall_rank(res: tuple[float, float, float, int], bias: float = 0.0) -> float:
        return res[1] + (0.0 if res[3] == 1 else (1150.0 if res[3] == 2 else 2800.0)) + bias

    indexed = list(enumerate(fixtures))
    rows: list[list[tuple[int, tuple[float, float]]]] = []
    for item in sorted(indexed, key=lambda t: (t[1][1], t[1][0])):
        if not rows or abs(item[1][1] - rows[-1][0][1][1]) > 34.0:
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
        if not cols or abs(item[1][0] - cols[-1][0][1][0]) > 34.0:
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

    fix_to_hc = {idx_f: cid for cid, ch in enumerate(h_chains) for idx_f, _ in ch}
    fix_to_vc = {idx_f: cid for cid, ch in enumerate(v_chains) for idx_f, _ in ch}

    TH_SHEET = 165.0  # Matches DIMSTYLE '睿光标注' (DIMTXT=5.5 * DIMSCALE=30 = 165mm, ~2.6mm on A3)
    TXT_OFF = 112.0 / max(0.5, plan_s)
    fix_boxes = [(fx - 105.0, fy - 105.0, fx + 105.0, fy + 105.0) for fx, fy in fixtures]
    text_boxes: list[tuple[float, float, float, float]] = []
    dim_lines_h: list[tuple[float, float, float]] = []
    dim_lines_v: list[tuple[float, float, float]] = []

    def _ov(a: tuple[float, float, float, float], b: tuple[float, float, float, float]) -> bool:
        return a[0] < b[2] and a[2] > b[0] and a[1] < b[3] and a[3] > b[1]

    def text_box_for(orient: str, tx: float, ty: float, val: str, th: float = TH_SHEET) -> tuple[float, float, float, float]:
        k = 1.0 / max(0.5, plan_s)
        hl, hh = (0.34 * len(val) + 0.25) * th * k, 0.58 * th * k
        return (tx - hl, ty - hh, tx + hl, ty + hh) if orient == "H" else (tx - hh, ty - hl, tx + hh, ty + hl)

    def box_penalty(bx: tuple[float, float, float, float], anchor_xy: tuple[float, float] | None = None) -> float:
        pen = 0.0
        for tb in text_boxes:
            if _ov(bx, tb):
                pen += 1200.0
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
        for dx1, dx2, dy in dim_lines_h:
            if bx[1] < dy < bx[3] and bx[0] < max(dx1, dx2) and bx[2] > min(dx1, dx2):
                pen += 140.0
        for dy1, dy2, dx in dim_lines_v:
            if bx[0] < dx < bx[2] and bx[1] < max(dy1, dy2) and bx[3] > min(dy1, dy2):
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
        for fx, fy in fixtures:
            if lo + 30.0 < fx < hi - 30.0 and abs(fy - ly) < 95.0:
                pen += 250.0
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
        for fx, fy in fixtures:
            if lo + 30.0 < fy < hi - 30.0 and abs(fx - lx) < 95.0:
                pen += 250.0
        for dy1, dy2, dx in dim_lines_v:
            if abs(dx - lx) < 120.0 and lo < max(dy1, dy2) and hi > min(dy1, dy2):
                pen += 250.0
        return pen

    dims: list[dict] = []
    cov_x: set[int] = set()
    cov_y: set[int] = set()

    def emit_h_segs(segs_x: list[tuple[float, float, float, float, bool]], y_base: float) -> None:
        clean_segs = [s for s in segs_x if round(abs(s[2] - s[0])) >= 40]
        if not clean_segs:
            return
        ax1, ax2 = min(min(s[0], s[2]) for s in clean_segs), max(max(s[0], s[2]) for s in clean_segs)
        best_off, best_sc = 220.0, 1e12
        for cand_off in (220.0, -220.0, 340.0, -340.0, 480.0, -480.0, 620.0, -620.0):
            ly_t = y_base + cand_off
            sc = abs(cand_off) * 0.08 + line_penalty_h(ax1, ax2, ly_t, y_base)
            for idx_s, (x1, _, x2, _, _) in enumerate(clean_segs):
                d = round(abs(x2 - x1))
                mx = 0.5 * (x1 + x2)
                ty = ly_t + (TXT_OFF if not (d < 450 and idx_s % 2 == 1) else -TXT_OFF)
                sc += box_penalty(text_box_for("H", mx, ty, str(d)), (mx, ly_t))
            if sc < best_sc:
                best_sc, best_off = sc, cand_off
        ly = y_base + best_off
        dim_lines_h.append((ax1, ax2, ly))
        for idx_s, (x1, y1, x2, y2, is_w) in enumerate(clean_segs):
            d = round(abs(x2 - x1))
            val, mx = str(d), 0.5 * (x1 + x2)
            default_pt = (mx, ly + TXT_OFF)
            cpts = [
                default_pt, (mx, ly - TXT_OFF),
                (mx, ly + 2.2 * TXT_OFF), (mx, ly - 2.2 * TXT_OFF),
                (mx + 180.0, ly + TXT_OFF), (mx - 180.0, ly + TXT_OFF),
                (mx + 180.0, ly - TXT_OFF), (mx - 180.0, ly - TXT_OFF),
            ]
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
        clean_segs = [s for s in segs_y if round(abs(s[3] - s[1])) >= 40]
        if not clean_segs:
            return
        ay1, ay2 = min(min(s[1], s[3]) for s in clean_segs), max(max(s[1], s[3]) for s in clean_segs)
        best_off, best_sc = -230.0, 1e12
        for cand_off in (-230.0, 230.0, -360.0, 360.0, -500.0, 500.0, -640.0, 640.0):
            lx_t = x_base + cand_off
            sc = abs(cand_off) * 0.08 + line_penalty_v(ay1, ay2, lx_t, x_base)
            for idx_s, (_, y1, _, y2, _) in enumerate(clean_segs):
                d = round(abs(y2 - y1))
                my = 0.5 * (y1 + y2)
                tx = lx_t + (-TXT_OFF if not (d < 450 and idx_s % 2 == 1) else TXT_OFF)
                sc += box_penalty(text_box_for("V", tx, my, str(d)), (lx_t, my))
            if sc < best_sc:
                best_sc, best_off = sc, cand_off
        lx = x_base + best_off
        dim_lines_v.append((ay1, ay2, lx))
        for idx_s, (x1, y1, x2, y2, is_w) in enumerate(clean_segs):
            d = round(abs(y2 - y1))
            val, my = str(d), 0.5 * (y1 + y2)
            default_pt = (lx - TXT_OFF, my)
            cpts = [
                default_pt, (lx + TXT_OFF, my),
                (lx - 2.2 * TXT_OFF, my), (lx + 2.2 * TXT_OFF, my),
                (lx - TXT_OFF, my + 180.0), (lx - TXT_OFF, my - 180.0),
                (lx + TXT_OFF, my + 180.0), (lx + TXT_OFF, my - 180.0),
            ]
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
    drawn_h_ys: dict[tuple[int, ...], list[float]] = {}
    for ch in sorted([c for c in h_chains if len(c) >= 2], key=lambda c: -c[0][1][1]):
        vc_sig = tuple(fix_to_vc[i] for i, _ in ch)
        y_base = sum(p[1] for _, p in ch) / len(ch)
        if any(abs(py - y_base) <= 2400.0 for py in drawn_h_ys.get(vc_sig, [])):
            cov_x.update(i for i, _ in ch)
            continue
        p_first, p_last = ch[0][1], ch[-1][1]
        wl, wr = nearest_v_wall(p_first[0], p_first[1], "L"), nearest_v_wall(p_last[0], p_last[1], "R")
        segs_x: list[tuple[float, float, float, float, bool]] = []
        if wl and (wl[1] <= 2600.0 or not wr):
            segs_x.append((wl[0], wl[2], p_first[0], p_first[1], True))
        for a, b in zip(ch, ch[1:]):
            segs_x.append((a[1][0], a[1][1], b[1][0], b[1][1], False))
        if wr and ((wr[3] <= 2 and wr[1] <= 2600.0) or not wl):
            segs_x.append((p_last[0], p_last[1], wr[0], wr[2], True))
        emit_h_segs(segs_x, y_base)
        drawn_h_ys.setdefault(vc_sig, []).append(y_base)
        cov_x.update(i for i, _ in ch)

    for ch in v_chains:
        if any(i in cov_x for i, _ in ch):
            cov_x.update(i for i, _ in ch)

    # Phase 2: Remaining vertical columns / isolated lamps get closed wall-to-wall (centered) or single wall-wash X
    for ch in v_chains:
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
            use_left = (_wall_rank(wl, -150.0) <= _wall_rank(wr, 0.0)) if (wl and wr) else bool(wl)
            if use_left and wl:
                segs_x.append((wl[0], wl[2], fx, fy, True))
            elif wr:
                segs_x.append((fx, fy, wr[0], wr[2], True))
        if segs_x:
            emit_h_segs(segs_x, fy)
            cov_x.update(i for i, _ in ch)

    # Phase 3: Multi-lamp vertical chains (CLOSED TOP-TO-BOTTOM, using tray cove for tray-interior centered lamps!)
    drawn_v_xs: dict[tuple[int, ...], list[float]] = {}
    for ch in sorted([c for c in v_chains if len(c) >= 2], key=lambda c: c[0][1][0]):
        hc_sig = tuple(fix_to_hc[i] for i, _ in ch)
        x_base = sum(p[0] for _, p in ch) / len(ch)
        if any(abs(px - x_base) <= 2400.0 for px in drawn_v_xs.get(hc_sig, [])):
            cov_y.update(i for i, _ in ch)
            continue
        p_bot, p_top = ch[0][1], ch[-1][1]
        in_tray_top, cove_ty, _ = is_inside_ceiling_tray(p_top[0], p_top[1])
        in_tray_bot, _, cove_by = is_inside_ceiling_tray(p_bot[0], p_bot[1])
        wb, wt = nearest_h_wall(p_bot[0], p_bot[1], "B"), nearest_h_wall(p_top[0], p_top[1], "T")

        top_anc = (p_top[0], cove_ty) if (in_tray_top and cove_ty is not None) else ((wt[2], wt[0]) if (wt and ((wt[3] <= 2 and wt[1] <= 2600.0) or not wb)) else None)
        bot_anc = (p_bot[0], cove_by) if (in_tray_bot and cove_by is not None) else ((wb[2], wb[0]) if (wb and ((wb[3] <= 2 and wb[1] <= 2600.0) or not wt)) else None)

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

    for ch in h_chains:
        if any(i in cov_y for i, _ in ch):
            cov_y.update(i for i, _ in ch)

    # Phase 4: Remaining horizontal rows / isolated lamps get closed wall-to-wall or single wall-wash Y
    for ch in h_chains:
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
            use_top = (_wall_rank(wt, -150.0) <= _wall_rank(wb, 0.0)) if (wt and wb) else bool(wt)
            if use_top and wt:
                segs_y.append((fx, fy, wt[2], wt[0], True))
            elif wb:
                segs_y.append((wb[2], wb[0], fx, fy, True))
        if segs_y:
            emit_v_segs(segs_y, fx)
            cov_y.update(i for i, _ in ch)

    n_txt_ov = sum(1 for i in range(len(text_boxes)) for j in range(i + 1, len(text_boxes)) if _ov(text_boxes[i], text_boxes[j]))
    stats = {
        "total_fixtures": n_fix,
        "total_dims": len(dims),
        "miss_x": [i for i in range(n_fix) if i not in cov_x],
        "miss_y": [i for i in range(n_fix) if i not in cov_y],
        "text_overlaps": n_txt_ov,
    }
    return dims, stats


def draw_p008_auto_dims(b: ScxDrawingBuilder, ox: float, ctx: ScxProjectContext) -> None:
    """Emit native editable AutoCAD DIMENSIONs ('睿光标注', ACI 220 magenta, DIMFXLON=1, _ArchTick,
    DIMLFAC=1/plan_scale) with closed wall-to-wall chains & zero overlapping labels (v3.3.4)."""
    fixtures = (
        [tuple(map(float, p)) for p in ctx.raw.get("spots_75", [])]
        + [tuple(map(float, p)) for p in ctx.raw.get("spots_55", [])]
        + [tuple(map(float, g["pt"])) for g in ctx.raw.get("grilles", [])]
        + [_parse_chandelier(c)[0] for c in ctx.raw.get("chandeliers", [])]
    )
    if not fixtures:
        return
    wall_segs = ctx.load_wall_segments("plan") or ctx.load_wall_segments("ceil")
    plan_segs = ctx.load_segments("plan")
    ceil_segs = ctx.load_segments("ceil")
    dims, stats = compute_p008_complete_dims(fixtures, wall_segs, ctx.plan_s, plan_segs=plan_segs, ceil_segs=ceil_segs)
    if not dims:
        return

    layer = "SCX-标注-灯具定位"
    b.ensure_dimstyle_rigvon(plan_s=ctx.plan_s, style_name="睿光标注", layer=layer, color=220)
    b.sess._forms.append(f'(setvar "CLAYER" "{layer}")')
    b.sess._forms.append('(setvar "CECOLOR" "BYLAYER")')
    for d in dims:
        p1 = ctx.pt(ox, d["x1"], d["y1"])
        p2 = ctx.pt(ox, d["x2"], d["y2"])
        if d["orient"] == "H":
            _, ly = ctx.pt(ox, 0.0, d["line_coord"])
            line_pt = (0.5 * (p1[0] + p2[0]), ly)
        else:
            lx, _ = ctx.pt(ox, d["line_coord"], 0.0)
            line_pt = (lx, 0.5 * (p1[1] + p2[1]))
        txt_pt = ctx.pt(ox, d["tx"], d["ty"]) if d.get("custom_txt") else None
        b.add_linear_dim(layer, p1, p2, line_pt, orient=d["orient"], text_pt=txt_pt)
    b.sess._forms.append('(setvar "CLAYER" "0")')
    print(
        f"   P008 auto-generated {stats['total_dims']} native '睿光标注' DIMENSIONs (ACI 220, DIMLFAC={1.0/max(0.05, ctx.plan_s):.4f}, "
        f"{stats['total_fixtures']} lamps, miss_x={len(stats['miss_x'])}, miss_y={len(stats['miss_y'])}, text_ov={stats['text_overlaps']})."
    )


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


def main() -> None:
    ap = argparse.ArgumentParser(description="Rigvon 沈晨笑标准版 v3.2 Generic Config-Driven CAD Builder")
    ap.add_argument("--spec", type=Path, required=True, help="Path to project_spec.json")
    ap.add_argument("--preview-only", action="store_true", help="1-second offline PIL previews + 5-gate QA only")
    ap.add_argument("--no-pdf", action="store_true", help="Skip PDF export & merge; save editable DWG + Gate 6 extents check only (#13)")
    ap.add_argument("--keep-orig-icons", action="store_true", help="Preserve original DWG device icons & overlay 5-gate wiring + P000..P002 (#14)")
    ap.add_argument("--force", action="store_true", help="Allow CAD build even if QA gates report warnings")
    args = ap.parse_args()

    ctx = ScxProjectContext(args.spec, keep_orig_icons=args.keep_orig_icons)
    mode_tag = " [KEEP-ORIG-ICONS]" if ctx.keep_orig_icons else ""
    print(f"=== Rigvon SCX v3.3 Runner{mode_tag}: {ctx.project_name} ({len(ctx.sheets)} sheets, auto_fit scale={ctx.plan_s}, center=({ctx.plan_cx},{ctx.plan_cy})) ===")
    t0 = time.time()
    routes = compute_all_routes(ctx)
    print(f"   Computed all routes in {time.time() - t0:.2f}s")
    n_cross, n_ov, n_gap, n_miss, n_lay = run_five_qa_gates(ctx, routes)
    render_previews(ctx, routes)

    if args.preview_only:
        if n_cross or n_ov or n_gap or n_miss or n_lay:
            print(f"WARNING: 5-Gate QA NOT clean (cross={n_cross}, overlap={n_ov}, gap={n_gap}, missing={n_miss}, layout={n_lay}). Fix project_spec.json before live CAD build!")
            sys.exit(2)
        print("ALL 5 QA GATES PASSED (0 / 0 / 0 / 0 / 0)! Ready for live AutoCAD build.")
        return

    if (n_cross or n_ov or n_gap or n_miss or n_lay) and not args.force:
        raise SystemExit(
            f"Refusing to run AutoCAD build while 5-Gate QA fails "
            f"(cross={n_cross}, overlap={n_ov}, gap={n_gap}, missing={n_miss}, layout={n_lay}). "
            "Fix project_spec.json first, or pass --force explicitly."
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
    print("1. Opened 49-block master template:", server.autocad_target(str(sess.work_dwg)))

    stage_lin = STAGES / "rigvon_scx.lin"
    shutil.copy2(LIN_FILE, stage_lin)
    lin_s = str(stage_lin).replace("\\", "/")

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
    (if (or (not (tblsearch "BLOCK" "SCX_KNX_PANEL_1")) (not (tblsearch "BLOCK" "SCX_MOD_ABB_DALI")) (not (tblsearch "BLOCK" "SCX_MOD_HUIFENG_K19")) (not (tblsearch "BLOCK" "SCX_MOD_THINKA"))) (load "{str(cblk_lsp).replace(chr(92), '/')}"))
    (if (tblsearch "LAYER" "SCX-底图-灰阶") (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" ""))
    (if (tblsearch "LAYER" "SCX-标注-灯具定位") (command "_.-LAYER" "_C" "220" "SCX-标注-灯具定位" ""))
    (setvar "LWDEFAULT" 9)
    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    (strcat "init_ok|METALMODE=" (itoa (getvar "METALMODE")))
    """
    print("2. Initialized environment:", server.run_lisp(init_lisp, timeout=120))

    # Build architectural base blocks (v3.2 #01 auto-resolve orig_center from meta_json + #04 crisp grey P008 base!)
    bases_cfg = ctx.raw.get("bases", {})
    built_bases: dict[str, str] = {}
    for bkey, blk_name, lw, c1, c2 in [
        ("plan", "SCX_BASE_PLAN_GREY", 5, 8, 252),
        ("ceil", "SCX_BASE_CEIL_GREY", 5, 8, 252),
        ("ceil_color", "SCX_BASE_CEIL_COLOR", 9, 8, 252),
    ]:
        cfg = bases_cfg.get(bkey) or (bases_cfg.get("ceil") if bkey == "ceil_color" else None)
        if not cfg:
            continue
        src_lsp = ctx._res_path(cfg.get("color_lsp" if bkey == "ceil_color" else "grey_lsp"))
        if not src_lsp.exists():
            continue
        norm_lsp = STAGES / f"_runner_{bkey}.lsp"
        _ensure_thin_base_lsp(src_lsp, norm_lsp, col_solid=c1, col_dashed=c2, lw_code=lw)
        orig_c = ctx.resolve_orig_center(cfg)
        n_ent = sess.build_base_block_from_lsp(blk_name, norm_lsp, orig_c)
        built_bases[bkey] = blk_name
        print(f"   Base block {blk_name}: {n_ent} entities (orig_center={orig_c})")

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
    n_p6 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) == 6)
    n_p8 = sum(1 for p in ctx.raw.get("panels", []) if int(p.get("keys", 8)) >= 8)
    n_open = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind", "open") == "open")
    n_roll = sum(1 for c in ctx.raw.get("curtains", []) if c.get("kind") == "roller")

    for idx, (sno, title) in enumerate(ctx.sheets):
        ox = idx * SHEET_PITCH_X
        if sno == "P000":
            b.draw_cover_sheet(ox, 0.0, ctx.project_name, ctx.designer, ctx.reviewer, ctx.cover_date, ctx.phone)
        elif sno == "P001":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            draw_p001_cabinet(b, ox, ctx)
        elif sno == "P002":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            draw_p002_standard(b, ox, ctx)
        elif sno == "P003":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            leg3_raw: list[dict] = [{"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "label": "智能机箱（预留网线）"}]
            if ctx.weak_box:
                leg3_raw.append({"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "label": "弱电箱（引CAT6入机箱）"})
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
            if any(str(a.get("kind", "")).lower() == "ipad" and a.get("show_on_p003", True) for a in ctx.raw.get("aux_220v_devices", [])):
                leg3_raw.append({"kind": "block", "block": "SCX_IPAD_WALL", "scale": 1.85, "label": "iPad上墙（预留220V强电）"})
            leg3_raw.extend([
                {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.20, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "Dali通讯线 RVVP 2*0.75"},
                {"kind": "wire", "layer": "SCX-布线-KNX通讯线", "color": 100, "ltype": "KNX_LINE", "ltscale": 1.00, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "KNX通讯线 EIB四芯屏蔽"},
            ])
            if ctx.weak_box:
                leg3_raw.append({"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 4, "ltype": "CAT6_LINE", "ltscale": 0.85, "width": 30.0, "line_x1": 850.0, "line_x2": 2050.0, "label": "六类网线 CAT6"})
            # Dynamically space legend rows from y=16000 down to >=2000 so 1..6 panel types NEVER crowd!
            n_l3 = len(leg3_raw)
            l3_step = min(1380.0, (16000.0 - 2000.0) / max(1, n_l3 - 1))
            leg3 = []
            for li, item in enumerate(leg3_raw):
                item["y"] = round(16000.0 - li * l3_step, 1)
                leg3.append(item)
            b.draw_left_legend(ox, 0.0, leg3, icon_cx=1450.0, text_x=2200.0, text_h=200.0)
            if ctx.raw.get("p003_note"):
                b.add_mtext("SCX-图例与文字", ox + 880.0, 1450.0, str(ctx.raw["p003_note"]), height=160.0, width=5400.0, attach=1, color=7)
            for wp in routes["p3_cat6"]:
                b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, wp), color=4, ltype="CAT6_LINE", ltscale=0.85, const_width=30.0)
            for _, wp in routes["p3_dali"]:
                b.add_lwpoly("SCX-布线-DALI通讯线", ctx.pts(ox, wp), color=170, ltype="RVVSP2X1_5_LONG", ltscale=0.20, const_width=20.0)
            for _, wp in routes["p3_eib"]:
                b.add_lwpoly("SCX-布线-KNX通讯线", ctx.pts(ox, wp), color=100, ltype="KNX_LINE", ltscale=1.0, const_width=20.0)
            if not ctx.keep_orig_icons:
                b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
                if ctx.weak_box:
                    b.place_block("SCX_WEAK_BOX", *ctx.pt(ox, *ctx.weak_box), sx=0.88, rot=ctx.weak_rot, layer="SCX-设备-智能点位")
                for kpt in ctx.ac_hatches.values():
                    b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
                for p in ctx.raw.get("panels", []):
                    b.place_block(panel_block_name(p.get("keys", 8)), *ctx.pt(ox, *p["pt"]), sx=2.0, rot=float(p.get("rot", 0.0)), layer="SCX-设备-智能点位")
                for s in ctx.raw.get("sensors", []):
                    sx_p, sy_p = ctx.pt(ox, *s["pt"])
                    b.place_block("SCX_PRESENCE_SENSOR", sx_p, sy_p, sx=0.95, layer="SCX-设备-智能点位", color=252)
                    b.add_mtext("SCX-图例与文字", sx_p, sy_p - 230.0, "人在传感器", height=115.0, attach=2, color=1)
                for c in ctx.raw.get("curtains", []):
                    blk = "SCX_OPEN_CURTAIN_MOTOR" if c.get("kind", "open") == "open" else "SCX_ROLLER_MOTOR"
                    b.place_block(blk, *ctx.pt(ox, *c["pt"]), sx=1.05, rot=float(c.get("rot", 0.0)), layer="SCX-设备-智能点位")
                for aux in ctx.raw.get("aux_220v_devices", []):
                    if not aux.get("show_on_p003", True):
                        continue
                    ax_p, ay_p = ctx.pt(ox, *aux["pt"])
                    if str(aux.get("kind", "ipad")).lower() == "ipad":
                        b.place_block("SCX_IPAD_WALL", ax_p, ay_p, sx=0.95, rot=float(aux.get("rot", 0.0)), layer="SCX-设备-智能点位")
                        b.add_mtext("SCX-图例与文字", ax_p, ay_p - 210.0, aux.get("label", "iPad(预留220V)"), height=110.0, attach=2, color=200, bold=True)
                    else:
                        b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 130.0, color=200)
                        b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 75.0, color=200)
                        b.add_mtext("SCX-图例与文字", ax_p, ay_p - 190.0, aux.get("label", "HomePod(预留220V)"), height=110.0, attach=2, color=200, bold=True)
        elif sno == "P004":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            leg4 = [
                {"kind": "block", "block": "SCX_POWER_BOX", "scale": 1.65, "y": 8650.0, "label": "强电箱（原建筑Q）"},
                {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 7250.0, "label": "智能机箱"},
                {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 5850.0, "label": f"空调检修口（{k_range}）"},
                {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 1, "ltype": "BVR2X4_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4450.0, "label": "照明主进线 BVR 2*4"},
                {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 30, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3250.0, "label": "照明电源零火线 BV 2*2.5"},
            ]
            if routes.get("p4_aux_220v"):
                leg4.append({"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 200, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 2050.0, "label": "设备预留220V强电线 BV 2*2.5"})
            b.draw_left_legend(ox, 0.0, leg4, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
            if ctx.raw.get("p004_note"):
                b.add_mtext("SCX-图例与文字", ox + 880.0, 1300.0, str(ctx.raw["p004_note"]), height=165.0, width=5400.0, attach=1, color=7)
            b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, routes["p4_bvr4"]), color=1, ltype="BVR2X4_LINE", ltscale=1.6, const_width=22.0)
            for _, fd in routes["p4_feeders"]:
                b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, fd), color=30, ltype="Continuous", const_width=20.0)
            for _, axw in routes.get("p4_aux_220v", []):
                b.add_lwpoly("SCX-布线-照明电源2.5", ctx.pts(ox, axw), color=200, ltype="Continuous", const_width=20.0)
            if not ctx.keep_orig_icons:
                b.place_block("SCX_POWER_BOX", *ctx.pt(ox, *ctx.power_box), sx=0.95, rot=ctx.power_rot, layer="SCX-设备-智能点位")
                b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
                for kpt in ctx.ac_hatches.values():
                    b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
                for aux in ctx.raw.get("aux_220v_devices", []):
                    ax_p, ay_p = ctx.pt(ox, *aux["pt"])
                    if str(aux.get("kind", "ipad")).lower() == "ipad":
                        b.place_block("SCX_IPAD_WALL", ax_p, ay_p, sx=0.95, rot=float(aux.get("rot", 0.0)), layer="SCX-设备-智能点位")
                        b.add_mtext("SCX-图例与文字", ax_p, ay_p - 210.0, aux.get("label", "iPad(预留220V强电)"), height=115.0, attach=2, color=200, bold=True)
                    else:
                        b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 130.0, color=200)
                        b.add_circle("SCX-设备-智能点位", ax_p, ay_p, 75.0, color=200)
                        b.add_mtext("SCX-图例与文字", ax_p, ay_p - 190.0, aux.get("label", "HomePod(预留220V强电)"), height=115.0, attach=2, color=200, bold=True)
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
            if not ctx.keep_orig_icons:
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
            p6_meta = routes.get("p6_loop_meta", {})
            has_rgbw5 = any(int(m.get("cores", 3)) >= 5 for m in p6_meta.values())
            leg6 = [{"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 7050.0 if has_rgbw5 else 5850.0, "label": f"空调检修口（{k_range} 驱动位）"}]
            if ctx.raw.get("chandeliers"):
                ch_tag = "DR开闭" if int(ctx.raw.get("system_diagram", {}).get("dr_relay_count", 1)) > 0 else "面板控"
                leg6.append({"kind": "block", "block": "SCX_CHANDELIER", "scale": 1.05, "y": 5700.0 if has_rgbw5 else 4450.0, "label": f"普通开闭灯（{len(ctx.raw['chandeliers'])}盏，{ch_tag}）"})
            leg6.extend([
                {"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4350.0 if has_rgbw5 else 3100.0, "label": "高位/中位/低位灯带 LED"},
                {"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 140, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3150.0 if has_rgbw5 else 1900.0, "label": "双色温灯带三芯线 RVV 3*0.75"},
            ])
            if has_rgbw5:
                leg6.append({"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 200, "ltype": "Continuous", "ltscale": 0.30, "width": 24.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 1950.0, "label": "RGBW彩光五芯线 RVV 5*1.0"})
            b.draw_left_legend(ox, 0.0, leg6, icon_cx=1450.0, text_x=2200.0, text_h=195.0 if has_rgbw5 else 205.0)
            if ctx.raw.get("p006_note"):
                b.add_mtext("SCX-图例与文字", ox + 880.0, 1250.0, str(ctx.raw["p006_note"]), height=160.0, width=5400.0, attach=1, color=7)
            for lnm, dot_pt, lp in routes["p6_loops"]:
                meta_l = p6_meta.get(lnm) or p6_meta.get(lnm.split("_")[0], {})
                is_5c = int(meta_l.get("cores", 3)) >= 5
                lcol = 200 if is_5c else 140
                b.add_lwpoly("SCX-布线-灯带回路线", ctx.pts(ox, lp), color=lcol, ltype="Continuous", const_width=24.0 if is_5c else 20.0)
                b.place_block("SCX_LED_START_DOT", *ctx.pt(ox, *dot_pt), sx=1.0, layer="SCX-设备-智能点位", color=lcol)
                if is_5c:
                    lpt = meta_l.get("label_pt")
                    if lpt:
                        lx_p, ly_p = ctx.pt(ox, float(lpt[0]), float(lpt[1]))
                    else:
                        lx_p, ly_p = ctx.pt(ox, *dot_pt)
                        ly_p += 260.0
                    wlbl = meta_l.get("label") or "RGBW五芯线(RVV 5*1.0)"
                    b.add_mtext("SCX-图例与文字", lx_p, ly_p, wlbl, height=135.0, attach=5, color=200, bold=True)
            for st in ctx.raw.get("leds_ceiling", []):
                p1, p2 = st["p1"], st["p2"]
                st_col = 200 if int(st.get("cores", 3)) >= 5 else 1
                if st.get("kind") == "RECT":
                    c1, c2, c3, c4 = ctx.pt(ox, p1[0], p1[1]), ctx.pt(ox, p2[0], p1[1]), ctx.pt(ox, p2[0], p2[1]), ctx.pt(ox, p1[0], p2[1])
                    b.add_lwpoly("SCX-灯带-吊顶与木作", [c1, c2, c3, c4], closed=True, color=st_col, ltype="LED_LINE", ltscale=1.2, const_width=0.0)
                else:
                    q1, q2 = ctx.pt(ox, *p1), ctx.pt(ox, *p2)
                    b.add_line("SCX-灯带-吊顶与木作", q1[0], q1[1], q2[0], q2[1], color=st_col, ltype="LED_LINE", ltscale=1.2)
            if not ctx.keep_orig_icons:
                for ch in ctx.raw.get("chandeliers", []):
                    cpt, _ = _parse_chandelier(ch)
                    b.place_block("SCX_CHANDELIER", *ctx.pt(ox, *cpt), sx=1.0, layer="SCX-设备-智能点位")
                for kpt in ctx.ac_hatches.values():
                    b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
        elif sno == "P007":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            leg7 = []
            w_led_lbl = str(ctx.raw.get("p007_led_label", "木作柜体/低位灯带 LED"))
            if routes.get("p7_loops"):
                leg7.append({"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.65, "y": 5850.0, "label": f"空调检修口（{k_range} 驱动位）"})
                leg7.append({"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 4300.0, "label": w_led_lbl})
                leg7.append({"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 140, "ltype": "Continuous", "ltscale": 0.30, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3100.0, "label": "木作/低位灯带回路线 RVV 3*0.75"})
            else:
                leg7.append({"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "LED_LINE", "ltscale": 1.60, "width": 0.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 3550.0, "label": w_led_lbl})
            b.draw_left_legend(ox, 0.0, leg7, icon_cx=1450.0, text_x=2200.0, text_h=205.0)
            p7_note = str(ctx.raw.get("p007_note", "注：木作及低位灯带预留220V照明电源及Dali信号线，驱动置于就近检修口"))
            b.add_mtext("SCX-图例与文字", ox + 880.0, 2250.0, p7_note, height=185.0, width=5400.0, attach=1, color=7)
            for _, dot_pt, lp in routes.get("p7_loops", []):
                b.add_lwpoly("SCX-布线-灯带回路线", ctx.pts(ox, lp), color=140, ltype="Continuous", const_width=20.0)
                b.place_block("SCX_LED_START_DOT", *ctx.pt(ox, *dot_pt), sx=1.0, layer="SCX-设备-智能点位", color=140)
            for st in ctx.raw.get("leds_wood", []):
                q1, q2 = ctx.pt(ox, *st["p1"]), ctx.pt(ox, *st["p2"])
                b.add_line("SCX-灯带-吊顶与木作", q1[0], q1[1], q2[0], q2[1], color=1, ltype="LED_LINE", ltscale=1.1)
            if routes.get("p7_loops") and not ctx.keep_orig_icons:
                for kpt in ctx.ac_hatches.values():
                    b.place_block("SCX_AC_HATCH", *ctx.pt(ox, *kpt), sx=0.95, layer="SCX-设备-智能点位")
        elif sno == "P008":
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            # #04: Crisp grey ceiling base so yellow positioning dimensions (ACI 44) pop cleanly!
            _place_base(ox, "ceil", show_rooms=False)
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
            if not ctx.keep_orig_icons:
                for sp in ctx.raw.get("spots_75", []):
                    b.place_block("SCX_SPOT_75", *ctx.pt(ox, *sp), sx=1.05, layer="SCX-设备-智能点位")
                for sp in ctx.raw.get("spots_55", []):
                    b.place_block("SCX_SPOT_55", *ctx.pt(ox, *sp), sx=1.05, layer="SCX-设备-智能点位")
                for g in ctx.raw.get("grilles", []):
                    b.place_block("SCX_MAG_GRILLE", *ctx.pt(ox, *g["pt"]), sx=1.05, rot=float(g.get("rot", 0.0)), layer="SCX-设备-智能点位")
                for ch in ctx.raw.get("chandeliers", []):
                    cpt, _ = _parse_chandelier(ch)
                    b.place_block("SCX_CHANDELIER", *ctx.pt(ox, *cpt), sx=1.05, layer="SCX-设备-智能点位")
            draw_p008_auto_dims(b, ox, ctx)
        elif sno == ctx.net_sheet_no:
            # #15: Dedicated Network & Security Weak-Current Cabling Sheet (3-side balanced CAT6 + PoE/Wireless + Red Circles!)
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            net_cfg = ctx.network_cfg
            n_ap = len(net_cfg.get("aps", []))
            n_poe = len(net_cfg.get("poe_cameras", []))
            n_wcam = len(net_cfg.get("wireless_cameras", []))
            leg_net = []
            if ctx.weak_box:
                leg_net.append({"kind": "block", "block": "SCX_WEAK_BOX", "scale": 1.65, "y": 9800.0, "label": "弱电机柜（路由器/PoE交换机）"})
            if net_cfg.get("include_smart_box", True):
                leg_net.append({"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.05, "y": 8400.0, "label": "智能机箱（接入1路CAT6）"})
            hl_parts = []
            if n_ap: hl_parts.append(f"AP×{n_ap}")
            if n_poe: hl_parts.append(f"PoE×{n_poe}")
            if n_wcam: hl_parts.append(f"无线×{n_wcam}")
            hl_summary = " / ".join(hl_parts) or "网络监控"
            leg_net.extend([
                {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 150, "ltype": "CAT6_LINE", "ltscale": 1.60, "width": 20.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 6800.0, "label": f"CAT6 六类网线（共{len(routes.get('p9_cat6', []))}路一对一放射）"},
                {"kind": "wire", "layer": "SCX-灯带-吊顶与木作", "color": 1, "ltype": "Continuous", "ltscale": 1.00, "width": 16.0, "line_x1": 850.0, "line_x2": 2050.0, "y": 5400.0, "label": f"网络/监控高亮圈（{hl_summary}）"},
            ])
            b.draw_left_legend(ox, 0.0, leg_net, icon_cx=1450.0, text_x=2200.0, text_h=200.0)
            p9_note = (
                "注：吸顶AP与室外PoE监控由弱电机柜一对一拉CAT6六类网线；室内无线监控仅预留220V电源，不拉网线。"
                if n_wcam > 0
                else "注：吸顶AP（近空调检修口）与室外PoE监控/门铃均由弱电机柜一对一放射敷设CAT6六类网线。"
            )
            b.add_mtext("SCX-图例与文字", ox + 880.0, 3950.0, p9_note, height=180.0, width=5400.0, attach=1, color=7)
            for _, wp in routes.get("p9_cat6", []):
                wpts = ctx.pts(ox, wp)
                b.add_lwpoly("SCX-布线-DALI通讯线", wpts, color=150, ltype="CAT6_LINE", ltscale=1.6, const_width=20.0)
            if not ctx.keep_orig_icons:
                if ctx.weak_box:
                    b.place_block("SCX_WEAK_BOX", *ctx.pt(ox, *ctx.weak_box), sx=0.88, rot=ctx.weak_rot, layer="SCX-设备-智能点位")
                if net_cfg.get("include_smart_box", True):
                    b.place_block("SCX_SMART_BOX", *ctx.pt(ox, *ctx.smart_box), sx=0.88, rot=ctx.smart_rot, layer="SCX-设备-智能点位")
            hl_r = 480.0 * ctx.plan_s
            for idx, ap in enumerate(net_cfg.get("aps", [])):
                px, py = ctx.pt(ox, float(ap["pt"][0]), float(ap["pt"][1]))
                b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
                if not ctx.keep_orig_icons:
                    b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=150)
                b.add_mtext("SCX-图例与文字", px, py - hl_r - 90.0, ap.get("label", f"吸顶AP{idx+1}"), height=120.0, attach=2, color=1, bold=True)
            for idx, cam in enumerate(net_cfg.get("poe_cameras", [])):
                px, py = ctx.pt(ox, float(cam["pt"][0]), float(cam["pt"][1]))
                b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
                if not ctx.keep_orig_icons:
                    b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=170)
                b.add_mtext("SCX-图例与文字", px, py - hl_r - 90.0, cam.get("label", f"室外PoE监控{idx+1}"), height=120.0, attach=2, color=1, bold=True)
            for idx, wcam in enumerate(net_cfg.get("wireless_cameras", [])):
                px, py = ctx.pt(ox, float(wcam["pt"][0]), float(wcam["pt"][1]))
                b.add_circle("SCX-设备-智能点位", px, py, hl_r, color=1)
                if not ctx.keep_orig_icons:
                    b.add_circle("SCX-设备-智能点位", px, py, 120.0 * ctx.plan_s, color=30)
                lbl = wcam.get("label", f"室内无线监控{idx+1}")
                if "220V" not in lbl:
                    lbl = f"{lbl}\\P预留220V电源"
                b.add_mtext("SCX-图例与文字", px, py - hl_r - 90.0, lbl, height=115.0, attach=2, color=1, bold=True)
        elif sno == ctx.sock_sheet_no:
            b.draw_sheet_frame(ox, 0.0, ctx.project_name, title, sno, ctx.draw_date, ctx.designer, ctx.reviewer)
            _place_base(ox, "plan", show_rooms=True)
            for sk in ctx.raw.get("sockets", []):
                blk = sk.get("block", "SCX_SOCKET_STD")
                if not ctx.keep_orig_icons:
                    b.place_block(blk, *ctx.pt(ox, *sk["pt"]), sx=float(sk.get("scale", 22.0)), rot=float(sk.get("rot", 0.0)), layer="SCX-设备-智能点位")
                if sk.get("label"):
                    px, py = ctx.pt(ox, *sk["pt"])
                    b.add_mtext("SCX-图例与文字", px, py - 210.0, sk["label"], height=110.0, attach=2, color=1)

    n_queued = len(sess._forms)
    t_fl = time.time()
    print(f"3. Flushing {n_queued} native CAD entities into {work_name} (multi-line staged .lsp)...")
    created = sess.flush(regen=True)
    print(f"   Created {created}/{n_queued} entities cleanly in {time.time() - t_fl:.2f}s!")

    # Live Gate 6 (#01): Verify EXTMIN/EXTMAX stay strictly inside expected sheets (blocks 200m base-map drift!)
    last_ox = (len(ctx.sheets) - 1) * SHEET_PITCH_X
    ext_ok, ext_msg, _ = sess.verify_extents(last_ox + SHEET_W, SHEET_H, pad=300.0)
    print(f"[QA GATE 6 — Live EXTMIN/EXTMAX] {'PASS' if ext_ok else 'FAIL'}: {ext_msg}")
    if not ext_ok and not args.force:
        raise SystemExit(f"Gate 6 FAILED (base map drifted outside sheets!): {ext_msg}")

    if args.no_pdf:
        print("4. [--no-pdf] Saving editable DWG only (skipping ISO A3 PDF export)...")
        sess.save_and_export_batch(ctx.out_dwg, [], ctb="acad.ctb")
        print(f"5. Saved editable DWG -> {ctx.out_dwg} ({ctx.out_dwg.stat().st_size:,} bytes)")
        return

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

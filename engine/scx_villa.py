"""Rigvon CAD v4.0 Multi-Floor Villa Orchestrator (沈晨笑标准版 多楼层别墅引擎).

Composes cleanly on top of the battle-tested single-floor ScxProjectContext,
auto-router, 5-gate QA, native P008 dimension engine, and atomic delivery pipeline:

  - Supports arbitrary floor counts (e.g. 2F duplex, 3F townhouse, 6F villa -2F/-1F/1F/2F/3F/阁楼)
  - Supports 3-row (Q-54/72) and 4-row (Matech Q-96, 96-pos) DIN cabinets, plus multi-cabinet villas
  - Consolidates full-house multi-floor BOM into one Shen-Chenxiao Multi-Floor System Diagram (P002)
  - Supports 2D Matrix Modelspace layout (rows = systems, cols = floors) or Single Row layout
  - Auto-numbers sequential sheets P000..P0xx with floor-prefixed titles & A3 PDF bookmarks
  - Runs independent auto-fit, wall-snap, routing, 5-Gate QA, and native P008 per floor
  - Reuses flat-project schemas with stricter registration and support validation
"""
from __future__ import annotations

import hashlib
import json
import math
import re
import shutil
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from scx_bases import file_hash, required_bases, validate_bases, verify_base_program
from scx_builder import (
    DEFAULT_CONTACT,
    SHEET_H,
    SHEET_PITCH_X,
    SHEET_PITCH_Y,
    SHEET_W,
    ScxDrawingBuilder,
    load_scx_blocks_meta,
)
from scx_custom_symbols import (
    VILLA_EXTENSION_BLOCKS,
    build_all_custom_blocks_lisp,
    build_villa_extension_blocks_lisp,
)
from scx_system import (
    chandelier_control,
    cabinet_layout,
    cabinet_rows,
    hatch_label,
    resolve_system,
)
from scx_template import (
    ALL_49_BLOCKS,
    BRANCH,
    TRUNK,
    atomic_write,
    digest,
    read_catalog,
    temporary_lisp,
)
from scx_validation import panel_block_name
import scx_project_runner as runner

# Canonical floor sheet roles (in Shen Chenxiao standard engineering order)
FLOOR_SHEET_ROLES: tuple[tuple[str, str, str], ...] = (
    ("knx", "P003", "KNX设备布线图"),
    ("power", "P004", "照明电源布线图"),
    ("spots", "P005", "灯具布线图"),
    ("leds_ceil", "P006", "吊顶灯带布线图"),
    ("leds_wood", "P007", "木作灯带布线图"),
    ("dims", "P008", "灯具定位图"),
    ("network", "NETWORK", "网络监控弱电布线图"),
    ("sockets", "SOCKETS", "插座布置图"),
)
ROLE_ALIAS_TO_CANON: dict[str, tuple[str, str, str]] = {}
for _k, _rc, _t in FLOOR_SHEET_ROLES:
    ROLE_ALIAS_TO_CANON[_k] = (_k, _rc, _t)
    ROLE_ALIAS_TO_CANON[_rc.lower()] = (_k, _rc, _t)


def _safe_floor_tag(floor_id: str, idx: int) -> str:
    """Return an AutoCAD-safe ASCII/Unicode identifier for block/dimstyle names."""
    cleaned = re.sub(r"[^A-Za-z0-9_]+", "_", floor_id.replace("-", "B").strip()).strip("_")
    return f"F{idx}_{cleaned}" if cleaned else f"F{idx}"


@dataclass
class FloorEntry:
    index: int
    floor_id: str
    floor_name: str
    tag: str
    ctx: runner.ScxProjectContext
    active_roles: list[tuple[str, str, str]]  # [(key, role_code, base_title), ...]
    routes: dict | None = None
    p008_dims: list[dict] | None = None
    qa_tuple: tuple[int, int, int, int, int] = (0, 0, 0, 0, 0)


@dataclass
class SheetSlot:
    sno: str              # Sequential "P000", "P001", ...
    title: str            # Full title shown in titleblock & PDF bookmark
    kind: str             # "cover" | "cabinet" | "system" | "floor"
    ox: float
    oy: float
    row: int
    col: int
    floor_idx: int | None = None
    role_code: str | None = None  # "P003".."P008", "NETWORK", "SOCKETS"
    cabinet_idx: int | None = None


def _floor_active_roles(fraw: dict, ctx: runner.ScxProjectContext, auto_skip: bool, *, automatic=False) -> list[tuple[str, str, str]]:
    """Determine which sheets a floor needs, preserving Shen Chenxiao order."""
    explicit = fraw.get("floor_sheets")
    if not automatic and "floor_sheets" in fraw:
        available = {key for key, _, _ in _floor_active_roles(fraw, ctx, True, automatic=True)}
        if not isinstance(explicit, list) or not explicit:
            raise ValueError(f"[V01] floor {ctx.floor_id} floor_sheets 必须为非空数组")
        out = []
        seen = set()
        for entry in explicit:
            if isinstance(entry, list) and len(entry) == 2:
                rk, custom_title = str(entry[0]).strip().lower(), str(entry[1]).strip()
            else:
                rk, custom_title = str(entry).strip().lower(), None
            if rk not in ROLE_ALIAS_TO_CANON:
                raise ValueError(f"[V01] floor {ctx.floor_id} 未知图页类型 {rk!r}")
            canon_k, rc, default_t = ROLE_ALIAS_TO_CANON[rk]
            if canon_k not in available:
                raise ValueError(f"[V01] floor {ctx.floor_id} floor_sheets 指定空页 {canon_k!r}")
            if canon_k in seen:
                raise ValueError(f"[V01] floor {ctx.floor_id} 重复图页类型 {canon_k!r}")
            seen.add(canon_k)
            out.append((canon_k, rc, custom_title or default_t))
        return out

    has_knx = bool(
        fraw.get("panels") or fraw.get("sensors") or fraw.get("curtains")
        or fraw.get("hubs", {}).get("ac_hatches") or fraw.get("aux_220v_devices")
    )
    has_power = bool(fraw.get("hubs", {}).get("ac_hatches") or fraw.get("aux_220v_devices"))
    has_spots = bool(fraw.get("spots_55") or fraw.get("spots_75") or fraw.get("grilles"))
    has_leds_ceil = bool(fraw.get("leds_ceiling") or fraw.get("chandeliers") or fraw.get("decor_lamps"))
    has_leds_wood = bool(fraw.get("leds_wood"))
    has_dims = bool(has_spots or fraw.get("chandeliers"))
    has_net = bool(ctx.net_sheet_no)
    has_sock = bool(fraw.get("sockets"))

    if not auto_skip:
        flags = {
            "knx": True, "power": True, "spots": True, "leds_ceil": True,
            "leds_wood": has_leds_wood, "dims": True, "network": has_net, "sockets": has_sock,
        }
    else:
        flags = {
            "knx": has_knx, "power": has_power, "spots": has_spots, "leds_ceil": has_leds_ceil,
            "leds_wood": has_leds_wood, "dims": has_dims, "network": has_net, "sockets": has_sock,
        }
    return [(k, rc, title) for k, rc, title in FLOOR_SHEET_ROLES if flags.get(k)]


def _normalize_floor_raw(global_raw: dict, floor_cfg: dict, idx: int, *, dr_bom=0) -> dict:
    """Build a valid single-floor spec dict from global defaults + floor overrides."""
    fid = str(floor_cfg.get("id", "")).strip()
    fname = str(floor_cfg.get("name", fid)).strip()
    if not fid:
        raise ValueError(f"[V01] floors[{idx}].id 须为非空楼层标识（如 -2F、1F、阁楼）")

    gproj = dict(global_raw.get("project", {}))
    fproj = dict(gproj)
    # Per-floor overrides for auto_fit / plan_scale / plan_cx / plan_cy / wood_loops
    for key in ("plan_scale", "plan_cx", "plan_cy", "auto_fit", "keep_orig_icons", "keep_orig_lights", "wood_loops"):
        if key in floor_cfg:
            fproj[key] = floor_cfg[key]
    if isinstance(floor_cfg.get("project"), dict):
        fproj.update(floor_cfg["project"])
    fproj["slug"] = f"{gproj.get('slug', 'villa')}_{_safe_floor_tag(fid, idx).lower()}"

    # Construct single-floor payload (no P000/P001/P002 inside each floor ctx; handled at villa level!)
    fsys = dict(floor_cfg.get("system_diagram", {}))
    if "dr_relay_count" not in fsys and "dr_relay_count" in global_raw.get("system_diagram", {}):
        fsys["dr_relay_count"] = global_raw["system_diagram"]["dr_relay_count"]
    if dr_bom:
        fsys.setdefault("dr_relay_count", dr_bom)
    out: dict = {
        "project": fproj,
        "outputs": dict(global_raw.get("outputs", {})),
        "bases": floor_cfg.get("bases", {}),
        "base_prefix": floor_cfg.get("base_prefix"),
        "hubs": floor_cfg.get("hubs", {}),
        "cabinet": {},
        "system_diagram": fsys,
        "panels": floor_cfg.get("panels", []),
        "curtains": floor_cfg.get("curtains", []),
        "sensors": floor_cfg.get("sensors", []),
        "spots_55": floor_cfg.get("spots_55", []),
        "spots_75": floor_cfg.get("spots_75", []),
        "grilles": floor_cfg.get("grilles", []),
        "chandeliers": floor_cfg.get("chandeliers", []),
        "decor_lamps": floor_cfg.get("decor_lamps", []),
        "leds_ceiling": floor_cfg.get("leds_ceiling", []),
        "leds_wood": floor_cfg.get("leds_wood", []),
        "sockets": floor_cfg.get("sockets", []),
        "aux_220v_devices": floor_cfg.get("aux_220v_devices", []),
        "room_labels": floor_cfg.get("room_labels", []),
        "network": floor_cfg.get("network", {}),
        "routes": floor_cfg.get("routes", {}),
    }
    for note_k in ("p003_note", "p004_note", "p006_note", "p007_note", "p007_led_label", "p004_feeder_cable"):
        if note_k in floor_cfg:
            out[note_k] = floor_cfg[note_k]
        elif note_k in global_raw:
            out[note_k] = global_raw[note_k]
    if "p004_feeder_cable" not in out and "p004_feeder_cable" in global_raw.get("system_diagram", {}):
        out["p004_feeder_cable"] = global_raw["system_diagram"]["p004_feeder_cable"]
    return out


class VillaProjectContext:
    """Validated multi-floor villa specification, aggregated BOM, and 2D sheet layout plan."""

    def __init__(self, spec_path: Path, keep_orig_icons: bool = False) -> None:
        self.spec_path = spec_path.resolve()
        self.spec_dir = self.spec_path.parent
        self.spec_hash = digest(self.spec_path)
        self.raw = json.loads(self.spec_path.read_text(encoding="utf-8"))
        if not isinstance(self.raw, dict) or not isinstance(self.raw.get("floors"), list) or not self.raw["floors"]:
            raise ValueError("[V01] floors 须为非空楼层列表")

        self.catalog = read_catalog(ROOT)
        self.linetypes = tuple(self.catalog["linetypes"])
        self.branch_linetype = BRANCH if BRANCH in self.linetypes else TRUNK
        self.meta = load_scx_blocks_meta(self.catalog, include_villa=True)

        from scx_validation import validate_villa_header
        validate_villa_header(self.raw, self.meta)
        proj = self.raw.get("project")
        if not isinstance(proj, dict) or not str(proj.get("name", "")).strip():
            raise ValueError("[V01] project.name 须为非空文本")
        self.project_name: str = str(proj["name"]).strip()
        self.designer: str = str(proj.get("designer", "沈晨笑"))
        self.reviewer: str = str(proj.get("reviewer", "徐月华"))
        self.draw_date: str = str(proj.get("draw_date", time.strftime("%Y-%m-%d")))
        self.cover_date: str = str(proj.get("cover_date", self.draw_date.replace("-", ".")))
        self.phone: str = str(proj.get("phone", DEFAULT_CONTACT))
        self.cover_subtitle: str = str(proj.get("cover_subtitle", "")).strip()
        self.keep_orig_icons: bool = bool(keep_orig_icons or proj.get("keep_orig_icons", False))
        self.sheet_order: str = str(proj.get("sheet_order", "by_system")).strip().lower()
        if self.sheet_order not in ("by_system", "by_floor"):
            raise ValueError(f"[V01] project.sheet_order={self.sheet_order!r} 不支持，请使用 by_system 或 by_floor")
        self.sheet_layout: str = str(proj.get("sheet_layout", "matrix")).strip().lower()
        if self.sheet_layout not in ("matrix", "row"):
            raise ValueError(f"[V01] project.sheet_layout={self.sheet_layout!r} 不支持，请使用 matrix 或 row")
        self.auto_skip_empty: bool = bool(proj.get("auto_skip_empty_sheets", True))

        # Output paths
        out_cfg = self.raw.get("outputs", {})
        safe_slug = str(proj.get("slug", "rigvon_villa_project")).strip() or "rigvon_villa_project"
        self.file_stem = runner._safe_project_file_stem(self.project_name, fallback=safe_slug)
        default_dir = ROOT / "项目输出" / self.file_stem if (ROOT / "HANDOFF_STATE.md").exists() else "./outputs"
        raw_out = Path(out_cfg.get("dir", default_dir))
        self.out_dir = runner._output_directory(raw_out, self.spec_dir)
        self.owner = hashlib.sha256(json.dumps([self.project_name, safe_slug, str(self.spec_path)]).encode()).hexdigest()
        self.out_dwg = self.out_dir / f"{self.file_stem}KNX智能施工图.dwg"
        self.out_merged_pdf = self.out_dir / f"{self.file_stem}KNX智能施工图.pdf"
        self.out_pdf_dir = self.out_dir / f"{safe_slug}_pdfs"
        self.out_qa_dir = self.out_dir / f"{safe_slug}_qa"
        for folder in (self.out_pdf_dir, self.out_qa_dir):
            if folder.is_symlink() or folder.resolve().parent != self.out_dir:
                raise ValueError("B06: output directory escaped project")

        # Resolve single or multiple cabinets & validate every cabinet layout up front!
        self.cabinets: list[dict] = []
        raw_cabs = self.raw.get("cabinets")
        if raw_cabs is not None:
            if not isinstance(raw_cabs, list) or not raw_cabs:
                raise ValueError("[V02] cabinets 须为非空机柜数组")
            self.cabinets = [dict(c) for c in raw_cabs]
        elif self.raw.get("cabinet"):
            self.cabinets = [dict(self.raw["cabinet"])]
        else:
            self.cabinets = [{}]

        self.cabinet_systems = []
        merged_cab_modules: list[dict] = []
        for ci, cab in enumerate(self.cabinets):
            rows = cabinet_rows(cab)
            for fk in ("row1", "row2", "row3", "row4", "modules"):
                for mi, item in enumerate(cab.get(fk, [])):
                    blk = item.get("block", "")
                    if blk not in self.meta:
                        raise ValueError(f"[D07] cabinet[{ci}].{fk}[{mi}].block 未找到图块 {blk!r}")
                    if not str(item.get("label", "")).strip():
                        raise ValueError(f"[D09] cabinet[{ci}].{fk}[{mi}].label 须为非空文本")
            csys = resolve_system({"cabinet": cab, "system_diagram": {}, "floors": self.raw["floors"]})
            cabinet_layout(csys.inventory, self.meta, rows=rows)
            self.cabinet_systems.append(csys)
            for m in csys.inventory:
                merged_cab_modules.append({"id": f"c{ci}_{m.ident}" if len(self.cabinets) > 1 else m.ident,
                                           "block": m.block, "label": m.label})

        # Use actual installed relays only as a fallback. Explicit floor or
        # project overrides (including zero for panel control) take precedence.
        dr_bom = sum(m.role == "dr" for cabinet in self.cabinet_systems for m in cabinet.inventory)
        # Build per-floor ScxProjectContext instances
        self.floors: list[FloorEntry] = []
        self.partial_sheets = False
        seen_fids: set[str] = set()
        prefixes = set()
        for idx, fcfg in enumerate(self.raw["floors"]):
            if not isinstance(fcfg, dict):
                raise ValueError(f"[V01] floors[{idx}] 须为对象")
            fid = str(fcfg.get("id", "")).strip()
            fname = str(fcfg.get("name", fid)).strip()
            if not fid or fid in seen_fids:
                raise ValueError(f"[V01] floors[{idx}].id 非空且不能重复: {fid!r}")
            seen_fids.add(fid)

            fnorm = _normalize_floor_raw(self.raw, fcfg, idx, dr_bom=dr_bom)
            tag = _safe_floor_tag(fid, idx)
            prefix = str(fcfg.get("base_prefix") or fid).strip().casefold()
            if not prefix or prefix in prefixes:
                raise ValueError(f"floors[{idx}].base_prefix 为空或重复")
            prefixes.add(prefix)
            active_roles = []

            def select_sheets(ctx):
                active_roles.extend(_floor_active_roles(fcfg, ctx, self.auto_skip_empty))
                if not active_roles:
                    raise ValueError("[V01] 没有可生成的图纸页，请补充设备或配置 floor_sheets")
                available = _floor_active_roles(fcfg, ctx, self.auto_skip_empty, automatic=True)
                if "floor_sheets" in fcfg and len(active_roles) < len(available):
                    self.partial_sheets = True
                codes = {"NETWORK": ctx.net_sheet_no, "SOCKETS": ctx.sock_sheet_no}
                return [(codes.get(rc, rc), title) for _, rc, title in active_roles]

            try:
                ctx = runner.ScxProjectContext(
                    self.spec_path,
                    keep_orig_icons=self.keep_orig_icons,
                    raw_override=fnorm,
                    include_villa_blocks=True,
                    floor_id=fid,
                    floor_name=fname,
                    out_dir_override=self.out_dir,
                    skip_mkdir=True, select_sheets=select_sheets,
                )
            except ValueError as exc:
                raise ValueError(f"floors[{idx}] ({fid}) {exc}") from exc
            self.floors.append(FloorEntry(idx, fid, fname, tag, ctx, active_roles))

        # Aggregated whole-villa system inventory (all cabinets + all floors' LEDs/chandeliers)
        all_leds_ceil = [s for fe in self.floors for s in fe.ctx.raw.get("leds_ceiling", [])]
        all_leds_wood = [s for fe in self.floors for s in fe.ctx.raw.get("leds_wood", [])]
        all_chandeliers = [c for fe in self.floors for c in fe.ctx.raw.get("chandeliers", [])]
        agg_cab = self.cabinets[0] if len(self.cabinets) == 1 else {"modules": merged_cab_modules}
        self.system = resolve_system({
            "cabinet": agg_cab,
            "system_diagram": self.raw.get("system_diagram", {}),
            "leds_ceiling": all_leds_ceil,
            "leds_wood": all_leds_wood,
            "chandeliers": all_chandeliers,
            "floors": self.raw["floors"],
        })
        for w in self.system.warnings:
            print(f"[VILLA SYSTEM REVIEW] {w}")

        _resolve_villa_load_groups(self)  # reject invalid bindings before any preview or CAD work
        _villa_summary(self)
        # Build sequential sheet plan & 2D coordinates
        self.sheet_plan: list[SheetSlot] = self._build_sheet_plan()
        self.fingerprint: str = ""

    def _build_sheet_plan(self) -> list[SheetSlot]:
        """Assign sequential sheet numbers (P000..P0xx) and Modelspace (ox, oy) coordinates."""
        raw_slots: list[tuple[str, str, int, int, int | None, str | None, int | None]] = []
        # Row 0: Cover + Cabinet(s) + Consolidated System Diagram
        col = 0
        raw_slots.append(("封面", "cover", 0, col, None, None, None))
        col += 1
        for ci, cab in enumerate(self.cabinets):
            ctitle = cab.get("sheet_title") or (
                f"KNX模块排布图（机柜{ci+1}）" if len(self.cabinets) > 1 else "KNX模块排布图"
            )
            raw_slots.append((ctitle, "cabinet", 0, col, None, None, ci))
            col += 1
        raw_slots.append(("KNX全宅系统图", "system", 0, col, None, None, None))

        if self.sheet_order == "by_system":
            row_idx = 1
            for role_key, role_code, _ in FLOOR_SHEET_ROLES:
                floors_with_role = [
                    (fe, base_t)
                    for fe in self.floors
                    for rk, rc, base_t in fe.active_roles
                    if rk == role_key
                ]
                if not floors_with_role:
                    continue
                for fe, base_t in floors_with_role:
                    raw_slots.append((f"[{fe.floor_id}] {base_t}", "floor", row_idx, fe.index, fe.index, role_code, None))
                row_idx += 1
        else:
            # by_floor: one row per floor
            for fe in self.floors:
                row_idx = fe.index + 1
                for c_idx, (_, role_code, base_t) in enumerate(fe.active_roles):
                    raw_slots.append((f"[{fe.floor_id}] {base_t}", "floor", row_idx, c_idx, fe.index, role_code, None))

        max_row = max(r for _, _, r, _, _, _, _ in raw_slots)
        slots: list[SheetSlot] = []
        for seq, (title, kind, r, c, fidx, rcode, cidx) in enumerate(raw_slots):
            sno = f"P{seq:03d}"
            if self.sheet_layout == "matrix":
                ox = c * SHEET_PITCH_X
                # Top-to-bottom natural reading in AutoCAD with strictly non-negative Y >= 0!
                oy = (max_row - r) * SHEET_PITCH_Y
            else:
                ox = seq * SHEET_PITCH_X
                oy = 0.0
            slots.append(SheetSlot(sno, title, kind, ox, oy, r, c, fidx, rcode, cidx))
        return slots

    def extents_bounds(self) -> tuple[float, float]:
        """Return expected (max_x, max_y) covering all sheets for Live Gate 6."""
        max_x = max(s.ox + (27131.65 if s.kind == "cover" else SHEET_W) for s in self.sheet_plan)
        max_y = max(s.oy + (19185.95 if s.kind == "cover" else SHEET_H) for s in self.sheet_plan)
        return max_x, max_y

    def aggregate_counts(self) -> dict:
        """Compute full-house totals across all floors for P002 and summary reporting."""
        panels = Counter()
        sensors = 0
        curtains_open = 0
        curtains_roller = 0
        spots_55 = 0
        spots_75 = 0
        grilles = 0
        chandeliers = 0
        decor_lamps = 0
        decor_drivers = 0
        leds_ceil = 0
        leds_rgbw = 0
        leds_wood = 0
        mag_tracks = 0
        aps = 0
        poe_cams = 0
        lan_ports = 0
        wireless_cams = 0
        hatches = 0
        for fe in self.floors:
            r = fe.ctx.raw
            for p in r.get("panels", []):
                panels[int(p.get("keys", 8))] += 1
            sensors += len(r.get("sensors", []))
            for c in r.get("curtains", []):
                if c.get("kind", "open") == "open":
                    curtains_open += 1
                else:
                    curtains_roller += 1
            spots_55 += len(r.get("spots_55", []))
            spots_75 += len(r.get("spots_75", []))
            grilles += len(r.get("grilles", []))
            chandeliers += len(r.get("chandeliers", []))
            for dl in r.get("decor_lamps", []):
                decor_drivers += 1
                decor_lamps += 1 + len(dl.get("extra_pts", []))
            for st in r.get("leds_ceiling", []):
                if st.get("category") == "magnetic_track":
                    mag_tracks += 1
                elif int(st.get("cores", 3)) >= 5:
                    leds_rgbw += 1
                else:
                    leds_ceil += 1
            leds_wood += len(r.get("leds_wood", []))
            net = r.get("network") or {}
            aps += len(net.get("aps", []))
            poe_cams += len(net.get("poe_cameras", []))
            lan_ports += len(net.get("lan_ports", []))
            wireless_cams += len(net.get("wireless_cameras", []))
            hatches += len(fe.ctx.ac_hatches)
        return {
            "panels": dict(sorted(panels.items())),
            "sensors": sensors,
            "curtains_open": curtains_open,
            "curtains_roller": curtains_roller,
            "spots_55": spots_55,
            "spots_75": spots_75,
            "grilles": grilles,
            "chandeliers": chandeliers,
            "decor_lamps": decor_lamps,
            "decor_drivers": decor_drivers,
            "leds_ceil": leds_ceil,
            "leds_rgbw": leds_rgbw,
            "leds_wood": leds_wood,
            "mag_tracks": mag_tracks,
            "aps": aps,
            "poe_cams": poe_cams,
            "lan_ports": lan_ports,
            "wireless_cams": wireless_cams,
            "hatches": hatches,
        }


def _resolve_villa_load_groups(vctx: VillaProjectContext) -> list[dict]:
    """Build multi-floor DALI & actuator load group boxes for P002 (max 6 clean boxes)."""
    cfg = vctx.raw.get("system_diagram", {})
    by_id = {fe.floor_id: fe for fe in vctx.floors}
    n_dali = len(vctx.system.all_dali_taps(range(len(vctx.system.slots)), 1))
    active = {fid for fid, fe in by_id.items() if _summarize_floors_loads([fe])}
    groups: list[dict] = []
    explicit_groups = cfg.get("floor_dali_groups", [])
    if not isinstance(explicit_groups, list):
        raise ValueError("P002: floor_dali_groups 须为数组")
    if explicit_groups:
        used = set()
        for gi, g in enumerate(explicit_groups):
            ids = g.get("floor_ids") if isinstance(g, dict) else None
            if not isinstance(ids, list) or not ids:
                raise ValueError(f"P002: floor_dali_groups[{gi}].floor_ids 缺失")
            fids = [str(fid).strip() for fid in ids]
            for fid in fids:
                if fid not in by_id or fid in used:
                    raise ValueError(f"P002: 未知或重复楼层 {fid!r}")
                used.add(fid)
            label = str(g.get("label") or f"调光控制（{'/'.join(fids)}）")
            bus_idx = g.get("dali_bus", gi + 1)
            if type(bus_idx) is not int or not 1 <= bus_idx <= n_dali:
                raise ValueError(f"P002: floor_dali_groups[{gi}].dali_bus 超出实际通道 1..{n_dali}")
            items = _summarize_floors_loads([by_id[fid] for fid in fids]) or [("调光回路", "预留", True)]
            groups.append({"kind": "dali", "label": label, "bus": bus_idx, "items": items,
                           "hatches": _floor_hatches_text([by_id[fid] for fid in fids])})
        if active - used:
            raise ValueError(f"P002: 调光分组缺楼层 {sorted(active - used)}")
    else:
        active_floors = [fe for fe in vctx.floors if fe.floor_id in active]
        if active and not n_dali:
            raise ValueError("P002: 缺少 DALI 模块")
        # If >5 lighting floors, merge underground floors (-2F/-1F) together just like Shen Chenxiao's villa sheet!
        buckets: list[tuple[str, list[FloorEntry]]] = []
        if len(active_floors) > 5:
            ug = [fe for fe in active_floors if fe.floor_id.startswith("-") or fe.floor_id.upper().startswith("B")]
            above = [fe for fe in active_floors if fe not in ug]
            if ug:
                buckets.append((f"调光控制（地下室 {'/'.join(f.floor_id for f in ug)}）", ug))
            for fe in above:
                buckets.append((f"调光控制（{fe.floor_id}）", [fe]))
        else:
            for fe in active_floors:
                buckets.append((f"调光控制（{fe.floor_id}）", [fe]))
        drawable = min(6, n_dali)
        for gi, (lbl, flist) in enumerate(buckets):
            bus_idx = 1 + gi * drawable // len(buckets)
            groups.append({"kind": "dali", "label": lbl, "bus": bus_idx,
                           "items": _summarize_floors_loads(flist),
                           "hatches": _floor_hatches_text(flist)})

    # Append switched actuator groups (e.g. Garden lighting controlled by 12-ch Actuator)
    actuators = cfg.get("actuator_groups", [])
    if not isinstance(actuators, list):
        raise ValueError("P002: actuator_groups 须为数组")
    switches = []
    local_loads = []
    for fe in vctx.floors:
        for i, ch in enumerate(fe.ctx.raw.get("chandeliers", []), 1):
            mode = chandelier_control(ch, fe.ctx.system.control)
            tag = f"{fe.floor_id}吊灯{i}"
            if mode == "执行器开闭":
                switches.append(tag)
            elif mode != "DALI":
                local_loads.append((tag, mode, False))
    if switches:
        actuators = [*actuators, {"name": "主吊灯开闭", "circuits": switches}]
    if actuators and not any(m.role == "actuator" for m in vctx.system.slots):
        raise ValueError("P002: 开闭回路缺少执行器模块")
    for ag in actuators:
        if not isinstance(ag, dict) or not isinstance(ag.get("circuits"), list) or not ag["circuits"]:
            raise ValueError("P002: actuator_groups[].circuits 须为非空数组")
        albl = str(ag.get("name", "开闭控制（花园灯光）"))
        circs = [str(c).strip() for c in ag["circuits"]]
        if any(not c for c in circs):
            raise ValueError("P002: 开闭回路名称不得为空")
        groups.append({"kind": "actuator", "label": albl, "bus": 0,
                       "items": [(c, "开闭", False) for c in circs], "hatches": ""})

    if local_loads:
        # A local switch / relay is not an output of the KNX actuator.
        groups.append({"kind": "local", "label": "主吊灯开闭（按各层控制方式）",
                       "bus": 0, "items": local_loads, "hatches": ""})

    if len(groups) > 6 or any(len(g["items"]) > 6 or g["bus"] > 6 for g in groups):
        raise ValueError("P002: 超出版面容量（6 组、每组 6 项、总线 1..6），请拆分或合并分组")
    return groups


def _summarize_floors_loads(floors: list[FloorEntry]) -> list[tuple[str, str, bool]]:
    spots = sum(len(fe.ctx.raw.get("spots_55", [])) + len(fe.ctx.raw.get("spots_75", [])) for fe in floors)
    grilles = sum(len(fe.ctx.raw.get("grilles", [])) for fe in floors)
    mag_tracks = sum(
        sum(1 for st in fe.ctx.raw.get("leds_ceiling", []) if st.get("category") == "magnetic_track")
        for fe in floors
    )
    leds = sum(
        sum(1 for st in fe.ctx.raw.get("leds_ceiling", []) if st.get("category") != "magnetic_track")
        + len(fe.ctx.raw.get("leds_wood", []))
        for fe in floors
    )
    dali_chands = sum(
        sum(1 for c in fe.ctx.raw.get("chandeliers", []) if chandelier_control(c) == "DALI")
        for fe in floors
    )
    decor_drvs = sum(len(fe.ctx.raw.get("decor_lamps", [])) for fe in floors)
    items: list[tuple[str, str, bool]] = []
    if spots:
        items.append(("射灯", f"{spots}只", True))
    if grilles:
        items.append(("磁吸灯", f"{grilles}只", True))
    if mag_tracks:
        items.append(("磁吸轨", f"{mag_tracks}段", True))
    if leds:
        items.append(("灯带/灯膜", f"{leds}路", True))
    if decor_drvs + dali_chands:
        items.append(("壁灯/吊灯", f"{decor_drvs + dali_chands}路", True))
    return items


def _floor_hatches_text(floors: list[FloorEntry]) -> str:
    tags = []
    for fe in floors:
        if fe.ctx.ac_hatches:
            tags.append(f"{fe.floor_id}:{hatch_label(fe.ctx.ac_hatches)}")
    return " ".join(tags)


def _villa_summary(vctx):
    counts = vctx.aggregate_counts()
    cfg = vctx.raw.get("system_diagram", {})
    open_sz = vctx.cabinets[0].get("opening_size") or ""
    note_lines = []
    if open_sz:
        note_lines.append(f"注：智能箱预留开孔尺寸：{open_sz}")
    custom_summary = str(cfg.get("summary_note", "")).strip()
    mag_part = f"磁吸{counts['grilles']}只 / 磁吸轨{counts['mag_tracks']}段"
    drivers = sum(len(f.ctx.raw.get("decor_lamps", [])) for f in vctx.floors)
    modes = Counter(chandelier_control(c, f.ctx.system.control)
                    for f in vctx.floors for c in f.ctx.raw.get("chandeliers", []))
    mode_note = " ".join(f"{k}×{n}" for k, n in modes.items())
    note_lines.append(
        f"全宅汇总（{len(vctx.floors)}层）：射灯{counts['spots_55']+counts['spots_75']}只 / "
        f"{mag_part} / 装饰灯{drivers}组{counts['decor_lamps']}点 / 主吊灯{counts['chandeliers']}盏{mode_note} / "
        f"灯带{counts['leds_ceil']+counts['leds_rgbw']+counts['leds_wood']}路 / "
        f"AP {counts['aps']}台 / 网口{counts['lan_ports']}口 / 监控{counts['poe_cams']+counts['wireless_cams']}台"
    )
    if custom_summary:
        note_lines.append(f"补充备注：{custom_summary}")
    # Arial Unicode MS has 716 units of cap height per 1000 em. Measure
    # advances without kerning, reserve 2% for CAD rounding and font substitution.
    from PIL import ImageFont
    try:
        font = ImageFont.truetype("Arial Unicode.ttf", 1000)
    except OSError:
        font = None
    paragraphs = [part for line in note_lines for part in re.split(r"\\P|\r\n?|\n", line)]
    advances = {c: font.getlength(c)/716 if font else (.8 if c in " 0123456789./" else 1.42)
                for c in set("".join(paragraphs))}
    for limit in (3, 4, 5):
        height = min(155, math.floor((1620 - 720) / (1 + 1.667 * (limit - 1))))
        capacity = 14200 * .98 / height
        rows = []
        for part in paragraphs:
            line, used = "", 0.
            for word in re.findall(r"[a-zA-Z0-9_./%*+-]+|.", part):
                width = sum(advances[c] for c in word)
                if line and used + width > capacity:
                    rows.append(line)
                    line, used = "", 0.
                line += word
                used += width
            rows.append(line)
        if len(rows) <= limit and all(sum(advances[c] for c in row) <= capacity for row in rows):
            return rows, height
    raise ValueError("P002: 汇总与补充备注超出版面，请精简")


def draw_p002_villa(b: ScxDrawingBuilder, ox: float, oy: float, vctx: VillaProjectContext) -> None:
    """Draw the Shen-Chenxiao Multi-Floor Consolidated KNX System Diagram (P002)."""
    layer = "SCX-图例与文字"
    system = vctx.system
    cfg = vctx.raw.get("system_diagram", {})
    counts = vctx.aggregate_counts()

    def text(x, y, value, h=155, color=7, attach=5, **kwargs):
        b.add_mtext(layer, ox + x, oy + y, value, height=h, attach=attach, color=color, **kwargs)

    def wire(color, *points, width=18, closed=False):
        b.add_lwpoly(layer, [(ox + x, oy + y) for x, y in points], color=color, const_width=width, closed=closed)

    def frame(left, bottom, right, top):
        wire(3, (left, bottom), (right, bottom), (right, top), (left, top), closed=True)

    def block(name, x, y, scale):
        b.place_block(name, ox + x, oy + y, sx=scale, layer="SCX-设备-智能点位")

    # 1. Bottom Cabinet DIN Module Bus (supports 5..12 modules cleanly across X=4500..15350)
    slots = system.slots
    n = len(slots)
    bus_left, bus_right = 4600.0, 15250.0
    bus_w = bus_right - bus_left
    xs = [round(bus_left + (i + 0.5) * bus_w / max(n, 1), 1) for i in range(n)]
    half = min(760.0, 0.43 * bus_w / max(n, 1))
    tap = min(170.0, half * 0.28)
    dali_taps = system.all_dali_taps(xs, half)
    role_x = {
        role: [x for x, m in zip(xs, slots) if m.role == role]
        for role in ("knx_psu", "gateway", "aux24", "dali", "actuator")
    }

    # 2. Left Power Distribution Spine (1*10 main feed -> Breakers -> 1*4 lighting + 1*2.5 smart cabinet)
    main_cable = str(cfg.get("main_feed_cable", "BVR 1*10"))
    cab_cable = str(cfg.get("cabinet_feed_cable", "BV 1*2.5"))
    trunk_cable = str(cfg.get("lighting_trunk_cable", "BVR 1*4"))
    branch_cable = str(cfg.get("lighting_branch_cable", "BV 1*1.5"))

    n_breakers = sum(1 for m in system.inventory if m.role == "breaker")
    has_main = any(m.role == "main" for m in system.inventory)
    block("SCX_POWER_BOX", 2450.0, 16900.0, 4.6)
    text(2450.0, 17950.0, f"强电总箱（{len(vctx.floors)}层别墅总配电）", 185, 7, 5, bold=True)
    if n_breakers:
        block("SCX_MOD_2P_VIGI", 2300.0, 12100.0, 19.0)
        b_lbl = f"照明漏保×{n_breakers}" if n_breakers > 1 else "照明单片漏保"
        text(950.0, 12100.0, b_lbl, 190, 7, 5, bold=True)
    if has_main:
        block("SCX_MOD_BREAKER_MAIN", 4600.0, 14100.0, 0.92)
        text(5120.0, 14100.0, "智能\\P照明总开", 140, 7, 4)

    # Power trunks (Blue N + Red L) — place cable labels strictly left of X=2050 so ZERO wires cross text!
    for color, lbl, sx, sy, elbow, bus_y, mx, lbl_y in (
        (5, "零", 2050.0, 9200.0, 3650.0, 15800.0, 4420.0, 14950.0),
        (1, "火", 2580.0, 9600.0, 4000.0, 15450.0, 4780.0, 14350.0),
    ):
        if n_breakers:
            wire(color, (sx, 16290.0), (sx, 12960.0), width=24)
        text(1860.0, lbl_y, f"{main_cable} {lbl}线", 150, color, 6)
        start_y = 11240.0 if n_breakers else 16290.0
        wire(color, (sx, start_y), (sx, sy), (elbow, sy), (elbow, bus_y), (mx, bus_y), width=22)
        if has_main:
            wire(color, (mx, bus_y), (mx, 14950.0), width=22)
        # Feed cabinet DIN modules along bottom power bus (Y=7200/6950)
        powered = [x for x, m in zip(xs, slots) if m.role != "other"]
        if powered:
            py = 7200.0 if color == 5 else 6950.0
            delta = -tap if color == 5 else tap
            taps = [x + delta for x in powered]
            wire(color, (mx, 13250.0 if has_main else bus_y), (mx, py), width=20)
            wire(color, (min(mx, min(taps)), py), (max(mx, max(taps)), py), width=20)
            for tx in taps:
                wire(color, (tx, py), (tx, 6250.0), width=16)
    text(4260.0, 7520.0, f"{cab_cable} 机柜供电", 145, 1, 6)

    # 3. Multi-Floor Lighting & Actuator Load Group Grid (2 cols x up to 3 rows across X=6950..22950, Y=8900..17700)
    load_groups = _resolve_villa_load_groups(vctx)
    # The header and bus labels share a clear band between power (X=4780)
    # and the first DALI riser (X=14350). Account for the vertical drops too.
    drops = {dali_taps[g["bus"]-1] for g in load_groups if g["kind"] == "dali"}
    actuator_x = role_x["actuator"][0] if any(g["kind"] == "actuator" for g in load_groups) else None
    if actuator_x is not None:
        drops.add(actuator_x)
    edges = [4890., *sorted(x for x in drops if 4890 < x < 14250), 14250.]
    left, right = max(zip(edges, edges[1:]), key=lambda gap: gap[1]-gap[0])
    if load_groups:
        # Feed lighting trunk spine along X=5850 (N) / X=6120 (L)
        wire(5, (4420.0, 15800.0), (5850.0, 15800.0), width=22)
        if any(g["kind"] == "dali" for g in load_groups):
            wire(1, (4780.0, 15450.0), (6120.0, 15450.0), width=22)
        text(5670.0, 16600.0, f"{trunk_cable} 分层干线", 145, 1, 6)

        n_grp = len(load_groups)
        n_rows = 3 if n_grp > 4 else (2 if n_grp > 2 else 1)
        row_h = 2650.0 if n_rows == 3 else 3600.0
        row_gap = 420.0 if n_rows == 3 else 550.0
        top_y = 17650.0
        # 1400mm central riser aisle (X=14250..15650) keeps DALI trunks 100% clear of load boxes!
        col_boxes = [(6950.0, 14250.0), (15650.0, 22950.0)]

        # Include feed and every actual tap, including the upper jog and bottom left.
        def neutral_y(index, top, dali):
            if index % 2:
                return top + 120.
            return top - row_h + 680. if dali else top + 240.

        feeds = {5: [15800.0], 1: [15450.0]}
        for gi, group in enumerate(load_groups):
            top = top_y - (gi // 2) * (row_h + row_gap)
            left_dali = gi % 2 == 0 and group["kind"] == "dali"
            feeds[5].append(neutral_y(gi, top, group["kind"] == "dali"))
            if group["kind"] == "dali":
                feeds[1].append(top - row_h + 460 if left_dali else top + 40)
        for color, x in ((5, 5850.), (1, 6120.)):
            if len(feeds[color]) > 1:
                wire(color, (x, max(feeds[color])), (x, min(feeds[color])), width=20)

        # Draw each group box
        dali_labeled = set()
        switch_columns = set()
        for gi, grp in enumerate(load_groups):
            r_i = gi // 2
            c_i = gi % 2
            bx1, bx2 = col_boxes[c_i]
            by2 = top_y - r_i * (row_h + row_gap)
            by1 = by2 - row_h
            frame(bx1, by1, bx2, by2)

            hdr = grp["label"] + (f" [{grp['hatches']}]" if grp.get("hatches") else "")
            text(bx1 + 180.0, by2 - 220.0, hdr, min(155.0, 6500.0 / max(1, len(hdr))), 3, 1, bold=True, width=bx2 - bx1 - 360.0)

            y_n = by1 + 680.0
            y_l = by1 + 460.0
            y_d = by1 + 240.0
            cy = by1 + row_h * 0.56
            items = grp["items"]
            cnt = len(items)
            ix_lo, ix_hi = bx1 + 1150.0, bx2 - 900.0
            centers = [ix_lo + k * (ix_hi - ix_lo) / max(1, cnt - 1) for k in range(cnt)] if cnt > 1 else [0.5 * (ix_lo + ix_hi)]
            rad = min(310.0, row_h * 0.13)

            # Hatch icon at left entrance of each DALI group
            if grp["kind"] == "dali":
                block("SCX_AC_HATCH", bx1 - 310.0, 0.5 * (y_n + y_l), 1.15)
                # Connect power spine into this box
                if c_i == 0:
                    wire(5, (5850.0, y_n), (centers[-1] - 70.0, y_n), width=16)
                    wire(1, (6120.0, y_l), (centers[-1], y_l), width=16)
                else:
                    # Feed col 1 cleanly along horizontal gap above box, dropping inside central aisle right half
                    wire(5, (5850.0, by2 + 120.0), (bx1 - 580.0, by2 + 120.0), (bx1 - 580.0, y_n), (centers[-1] - 70.0, y_n), width=14)
                    wire(1, (6120.0, by2 + 40.0), (bx1 - 480.0, by2 + 40.0), (bx1 - 480.0, y_l), (centers[-1], y_l), width=14)
                # Six channels fit below the third row and left of the right-hand N drop.
                bnum = max(1, int(grp.get("bus", 1)))
                port_x = dali_taps[bnum - 1]
                if port_x is not None:
                    shaft_x = 14350.0 + (bnum - 1) * 125.0
                    jog_y = 7720.0 + (bnum - 1) * 175.0
                    end_x = (centers[0] + 70.0) if c_i == 0 else (centers[-1] + 70.0)
                    wire(7, (port_x, 6250.0), (port_x, jog_y), (shaft_x, jog_y),
                         (shaft_x, y_d), (end_x, y_d), width=18)
                    if bnum not in dali_labeled:
                        dali_labeled.add(bnum)
                        end, h = port_x - 120., 125.
                        if end-2000 < 4890 or (actuator_x is not None and end-2000 < actuator_x < end+40):
                            end, h = right-80, min(h, (right-left-160)/16)
                        text(end, jog_y + 30., f"DALI总线{bnum} RVVP 2*0.75", h, 170, 9)
            else:
                feed_y = neutral_y(gi, by2, False)
                wire(5, (5850.0, feed_y), (bx1 - 450.0, feed_y), (bx1 - 450.0, y_n),
                     (centers[-1] - 70.0, y_n), width=14)
                if grp["kind"] == "actuator":
                    ax = actuator_x
                    # Top-to-bottom traversal. Each actuator riser already
                    # reaches all subsequent rows of its column.
                    riser = bx1 - 220.
                    lead = []
                    if not switch_columns:
                        lead = [(ax, 6250.), (ax, 8800.)]
                        text(15650., 8650., f"{branch_cable} 开关回路", 130, 1, 4)
                    elif riser not in switch_columns:
                        # Start the second column at the nearest point of the
                        # existing horizontal feed, without drawing it twice.
                        other, = switch_columns
                        lead = [(min(max(riser, min(ax, other)), max(ax, other)), 8800.)]
                    if riser not in switch_columns:
                        if lead[-1] != (riser, 8800.):
                            lead.append((riser, 8800.))
                        switch_columns.add(riser)
                    wire(1, *lead, (riser, y_l), (centers[-1], y_l), width=18)

            for cx, (lbl, amt, is_dali) in zip(centers, items):
                b.add_circle(layer, ox + cx, oy + cy, rad, color=1)
                caption = lbl if grp["kind"] == "local" else f"{lbl}\\P({amt})"
                text(cx, cy, caption, min(110.0, 720.0 / (len(amt) + 2)), 1)
                wire(5, (cx - 70.0, cy - rad), (cx - 70.0, y_n), width=14)
                if grp["kind"] == "local":
                    # Independent, labelled sources. Never tie separate switched lives together.
                    text(cx, y_l, amt, 105, 1, 8)
                    wire(1, (cx, cy - rad), (cx, y_l + 150.), width=14)
                else:
                    wire(1, (cx, cy - rad), (cx, y_l), width=14)
                if is_dali and grp["kind"] == "dali" and dali_taps:
                    wire(7, (cx + 70.0, cy - rad), (cx + 70.0, y_d), width=14)

    # 4. Cabinet DIN Module Row Box + Auxiliary 24V + EIB Bus
    if slots:
        frame(4420.0, 4650.0, 15430.0, 6700.0)
        for x, item in zip(xs, slots):
            frame(x - half, 4920.0, x + half, 6250.0)
            text(x, 5580.0, item.label, min(100.0, max(72.0, half / 4.5)), 7, 5, bold=True, width=half * 1.92)
        if edges[1] >= 9100:
            left, right = 5020., edges[1]  # keep the original X=5100 when unobstructed
        title = f"智能总机柜 DIN 模块（共{len(slots)}台，{len(vctx.cabinets)}箱）"
        text(left + 80., 7680., title, min(150., (right-left-160.)/26), 3, 1, bold=True)

    aux = role_x["aux24"]
    gateways = role_x["gateway"]
    if aux and gateways:
        feeds = [aux[0], *(x - min(180.0, half * 0.45) for x in gateways)]
        wire(2, (min(feeds), 3550.0), (max(feeds), 3550.0), width=16)
        for fx in feeds:
            wire(2, (fx, 4920.0), (fx, 3550.0), width=16)
        text(9600.0, 3300.0, "24V辅助供电", 160, 100, 2)

    # Opening size & multi-floor summary note cleanly below curtain 220V bus (Y=1850/2050)
    note_lines, height = _villa_summary(vctx)
    text(950.0, 1620.0, "\\P".join(note_lines), height, 7, 1, width=14200.0)

    # 5. Bottom-Right Whole-Villa KNX Devices Summary Box (Panels + Sensors + Curtains)
    devices: list[tuple[str, str]] = []
    for keys, cnt in counts["panels"].items():
        devices.append((panel_block_name(keys), f"{keys}键面板×{cnt}"))
    if counts["sensors"]:
        devices.append(("SCX_PRESENCE_SENSOR", f"人在传感器×{counts['sensors']}"))
    curtains: list[tuple[str, str]] = []
    if counts["curtains_open"]:
        curtains.append(("SCX_OPEN_CURTAIN_MOTOR", f"开合帘电机×{counts['curtains_open']}"))
    if counts["curtains_roller"]:
        curtains.append(("SCX_ROLLER_MOTOR", f"卷帘电机×{counts['curtains_roller']}"))

    def spread(count):
        return [19325.0] if count == 1 else [16650.0 + i * 5350.0 / (count - 1) for i in range(count)]

    dxs = spread(len(devices)) if devices else []
    cxs = spread(len(curtains)) if curtains else []
    psus = role_x["knx_psu"]
    eib = len(psus) >= 1
    if eib:
        for color, y, shift in ((1, 4150.0, -65.0), (7, 3950.0, 65.0)):
            taps = [x + shift for x in psus + role_x["dali"] + gateways + role_x["actuator"]]
            targets = [x + shift for x in dxs] + [x + (100.0 if color == 1 else -100.0) for x in cxs]
            if len(taps) + len(targets) > 1:
                wire(color, (min(taps), y), (max(taps + targets), y), width=18)
                for tx in taps:
                    wire(color, (tx, 4920.0), (tx, y), width=16)

    if devices or curtains:
        frame(15700.0, 920.0, 22950.0, 8250.0)
        text(15900.0, 7950.0, f"全宅 {len(vctx.floors)} 层 KNX 面板 / 存在传感器 / 智能窗帘汇总", 165, 3, 1, bold=True)
        for (name, label), dx in zip(devices, dxs):
            sensor = name == "SCX_PRESENCE_SENSOR"
            sc = 2.1 if sensor else (4.2 if len(devices) <= 3 else 3.5)
            block(name, dx, 6150.0, sc)
            text(dx, 7050.0, label, min(155.0, 650.0 / max(1, len(devices))), 7, 2)
            if eib:
                base_y = 6150.0 - (310.0 if sensor else 60.0 * sc)
                wire(1, (dx - 65.0, base_y), (dx - 65.0, 4150.0), width=16)
                wire(7, (dx + 65.0, base_y), (dx + 65.0, 3950.0), width=16)
        if curtains:
            text(19325.0, 1220.0, "KNX 智能窗帘电机（EIB总线直控 + 预留220V电源）", 165, 3, 5, bold=True)
            for color, sx, sy, dy, delta in ((5, 2050.0, 9200.0, 1850.0, -100.0), (1, 2580.0, 9600.0, 2050.0, 100.0)):
                wire(color, (sx, sy), (sx, dy), (cxs[-1] + delta, dy), width=18)
            for (name, label), cx in zip(curtains, cxs):
                block(name, cx, 2900.0, 2.3)
                text(cx, 1680.0, label, 155, 7, 2)
                if eib:
                    wire(7, (cx - 100.0, 3950.0), (cx - 100.0, 2957.0), width=16)
                    wire(1, (cx + 100.0, 4150.0), (cx + 100.0, 2957.0), width=16)
                wire(5, (cx - 100.0, 1850.0), (cx - 100.0, 2843.0), width=16)
                wire(1, (cx + 100.0, 2050.0), (cx + 100.0, 2843.0), width=16)


def page_roles(vctx):
    fixed = {"cover": "P000", "cabinet": "P001", "system": "P002"}
    return {slot.sno: slot.role_code or fixed[slot.kind] for slot in vctx.sheet_plan}


def _villa_fingerprint(vctx: VillaProjectContext) -> str:
    """Compute one deterministic SHA-256 fingerprint across all floors' inputs, routes, and P008 dims."""
    payload = {
        "spec": vctx.spec_hash,
        "linetypes": list(vctx.linetypes),
        "keep_orig_icons": vctx.keep_orig_icons,
        "sheets": [(s.sno, s.title, s.ox, s.oy) for s in vctx.sheet_plan],
        "floors": [],
    }
    for fe in vctx.floors:
        payload["floors"].append({
            "id": fe.floor_id,
            "fp": runner._fingerprint(fe.ctx, fe.routes or {}, fe.p008_dims or []),
        })
    return hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _render_villa_previews(vctx: VillaProjectContext) -> None:
    """Render offline PIL previews for global P001/P002 + every floor's active sheets."""
    from PIL import Image, ImageDraw
    saved = []
    # Global P001 & P002 schematic previews via lightweight virtual board
    for slot in vctx.sheet_plan:
        if slot.kind in ("cabinet", "system"):
            img = Image.new("RGB", (1600, 1130), (18, 22, 28))
            draw = ImageDraw.Draw(img)
            sx, sy = 1600.0 / SHEET_W, 1130.0 / SHEET_H
            draw.rectangle([10, 10, 1590, 1120], outline=(100, 110, 125), width=2)
            draw.text((28, 18), f"{slot.sno} {slot.title} — {vctx.project_name}", fill=(240, 240, 240))
            if slot.kind == "cabinet" and slot.cabinet_idx is not None:
                cab = vctx.cabinets[slot.cabinet_idx]
                csys = vctx.cabinet_systems[slot.cabinet_idx]
                rows = cabinet_rows(cab)
                pls = cabinet_layout(csys.inventory, vctx.meta, rows=rows)
                draw.text((28, 48), f"Cabinet rows={rows} | modules={len(pls)}", fill=(120, 220, 255))
                for m, x, y, w, _ in pls:
                    x1 = int((x - w / 2) * sx)
                    x2 = int((x + w / 2) * sx)
                    yc = int(1130 - y * sy)
                    draw.rectangle([x1, yc - 28, x2, yc + 28], outline=(0, 230, 180), width=2)
                    draw.text((x1 + 3, yc - 8), m.ident[:10], fill=(255, 220, 120))
            else:
                groups = _resolve_villa_load_groups(vctx)
                draw.text((28, 48), f"Floors={len(vctx.floors)} | DIN slots={len(vctx.system.slots)} | Load groups={len(groups)}", fill=(120, 255, 160))
                for gi, g in enumerate(groups):
                    draw.text((40, 90 + gi * 28), f"  G{gi+1} [{g['kind']}/bus={g['bus']}]: {g['label']} -> {g['items']}", fill=(210, 230, 255))
            target = vctx.out_qa_dir / f"preview_{slot.sno}.png"
            if target.is_symlink():
                raise ValueError("B06: linked global preview")
            img.save(target)
            saved.append(target.name)
    runner._preview_listing(vctx.out_qa_dir, saved, roles=page_roles(vctx), partial_sheets=vctx.partial_sheets,
                            floors=[f"floor_{fe.tag}/previews.json" for fe in vctx.floors])

    # Per-floor paths have already passed the ownership checks.
    for fe in vctx.floors:
        runner.render_previews(fe.ctx, fe.routes or {})


def run_villa(args) -> None:
    """Execute full v4.0 Multi-Floor Villa pipeline (--preview-only or live AutoCAD 2026)."""
    vctx = VillaProjectContext(args.spec, keep_orig_icons=args.keep_orig_icons)
    proof = vctx.out_qa_dir / "preview.sha256"
    if args.preview_only:
        # No credential may be invalidated until every affected directory passes.
        runner._check_preview(vctx.out_qa_dir, proof, vctx.owner)
        for fe in vctx.floors:
            folder = vctx.out_qa_dir / f"floor_{fe.tag}"
            runner._check_preview(folder, folder / "preview.sha256", vctx.owner)
            fe.ctx.out_qa_dir = folder
        active = {fe.ctx.out_qa_dir for fe in vctx.floors}
        retired = []
        for folder in vctx.out_qa_dir.glob("floor_F*"):
            marker = folder / ".scx-preview-owner"
            if (folder not in active and not folder.is_symlink() and not marker.is_symlink()
                    and marker.is_file() and marker.read_text() == vctx.owner):
                runner._check_preview(folder, folder / "preview.sha256", vctx.owner)
                retired.append(folder)
        runner._begin_preview(vctx, proof)
        for fe in vctx.floors:
            runner._begin_preview(fe.ctx, fe.ctx.out_qa_dir / "preview.sha256", vctx.owner)
        for folder in retired:
            runner._preview_listing(folder, [])
    else:
        for fe in vctx.floors:
            validate_bases(fe.ctx)
        if args.force or args.no_pdf or vctx.partial_sheets:
            runner._isolate_draft(vctx)

    print(
        f"=== Rigvon SCX v4.0 VILLA Runner: {vctx.project_name} "
        f"({len(vctx.floors)} floors, {len(vctx.sheet_plan)} sheets, "
        f"order={vctx.sheet_order}, layout={vctx.sheet_layout}) ==="
    )

    # 1. Per-floor routing, 5-Gate QA, and P008 preflight
    tot_cross = tot_ov = tot_gap = tot_miss = tot_lay = 0
    p008_errors: list[str] = []
    for fe in vctx.floors:
        t0 = time.time()
        print(f"\n--- Floor [{fe.floor_id}] {fe.floor_name} (scale={fe.ctx.plan_s}, center=({fe.ctx.plan_cx},{fe.ctx.plan_cy})) ---")
        fe.routes = runner.compute_all_routes(fe.ctx)
        print(f"   [{fe.floor_id}] Routed in {time.time() - t0:.2f}s")
        qa = runner.run_five_qa_gates(fe.ctx, fe.routes)
        fe.qa_tuple = qa
        tot_cross += qa[0]
        tot_ov += qa[1]
        tot_gap += qa[2]
        tot_miss += qa[3]
        tot_lay += qa[4]
        has_p008 = any(rc == "P008" for _, rc, _ in fe.active_roles)
        if has_p008:
            try:
                fe.p008_dims = runner.preflight_p008(fe.ctx, preview=args.preview_only)
            except ValueError as exc:
                fe.p008_dims = []
                p008_errors.append(f"[{fe.floor_id}] {exc}")
                if not args.preview_only:
                    raise
                print(f"   [{fe.floor_id}] {exc}")
        else:
            fe.p008_dims = []

    if args.preview_only:
        _render_villa_previews(vctx)

    vctx.fingerprint = _villa_fingerprint(vctx)

    print("\n=== VILLA MULTI-FLOOR QA SUMMARY ===")
    for fe in vctx.floors:
        c, o, g, m, ly = fe.qa_tuple
        print(f"  [{fe.floor_id:6s}] cross={c} overlap={o} gap={g} missing={m} layout={ly} p008_dims={len(fe.p008_dims or [])}")
    print(f"  TOTAL   : cross={tot_cross} overlap={tot_ov} gap={tot_gap} missing={tot_miss} layout={tot_lay} p008_errors={len(p008_errors)}")

    if args.preview_only:
        if tot_cross or tot_ov or tot_gap or tot_miss or tot_lay or p008_errors:
            print("WARNING: Multi-floor QA/P008 NOT clean. Fix failing floor(s) before live CAD build!")
            sys.exit(2)
        try:
            for fe in vctx.floors:
                validate_bases(fe.ctx)
                if any(rc == "P008" for _, rc, _ in fe.active_roles):
                    if runner.preflight_p008(fe.ctx, preview=False) != fe.p008_dims:
                        raise ValueError(f"[{fe.floor_id}] P008 strict replay differs")
        except (OSError, ValueError) as exc:
            print(f"[F04 DIAGNOSTIC ONLY] {exc}. No CAD preview certificate.")
        else:
            atomic_write(proof, vctx.fingerprint.encode())
            runner._preview_status(vctx, "signed")
            for fe in vctx.floors:
                runner._preview_status(fe.ctx, "signed")
        print(f"ALL {len(vctx.floors)} FLOORS PASSED 5-GATE QA ({len(vctx.sheet_plan)} total sheets planned).")
        return

    if (tot_cross or tot_ov or tot_gap or tot_miss or tot_lay) and not args.force:
        raise SystemExit(
            f"Refusing to run AutoCAD villa build while 5-Gate QA fails "
            f"(cross={tot_cross}, overlap={tot_ov}, gap={tot_gap}, missing={tot_miss}, layout={tot_lay})."
        )
    if not args.force and (proof.is_symlink() or not proof.is_file() or proof.read_text() != vctx.fingerprint):
        raise ValueError("A12: run --preview-only again, villa inputs or routes changed")

    _run_villa_live(vctx, args)


def _run_villa_live(vctx: VillaProjectContext, args) -> None:
    """Build the complete multi-floor villa DWG + bookmarked A3 PDF in AutoCAD 2026."""
    import server  # noqa: E402
    from cad_engine import RigvonCadSession, owned_copy, _lsp_str, require_page  # noqa: E402

    with server.session_lease("scx_villa_build", agent="scx_villa"), server.batch_focus():
        if server.is_doc_open(vctx.out_dwg):
            raise RuntimeError("A05: delivery drawing already open")
        if vctx.fingerprint != _villa_fingerprint(vctx):
            raise ValueError("A12: villa project changed after preflight")

        with owned_copy(server, runner.TPL_DWG, runner.STAGES, "villa_build") as (work, close):
            sess = RigvonCadSession(work_name=work.name, work_dir=work.parent)

            def finish():
                close()
                if server.missing_references() or vctx.fingerprint != _villa_fingerprint(vctx):
                    raise RuntimeError("A08/A12: unverified references or changed inputs")
                for fe in vctx.floors:
                    validate_bases(fe.ctx)

            sess.before_publish = finish
            stage_lin = work.parent / "rigvon_scx.lin"
            shutil.copy2(runner.LIN_FILE, stage_lin)

            with temporary_lisp("custom") as cblk_lsp, temporary_lisp("villa_blk") as vblk_lsp:
                cblk_lsp.write_text(
                    '(setvar "CMDECHO" 0)\n(setvar "EXPERT" 5)\n'
                    + build_all_custom_blocks_lisp(inherit_dot=BRANCH in vctx.linetypes)
                    + '\n"ok"\n',
                    encoding="utf-8",
                )
                vblk_lsp.write_text(
                    '(setvar "CMDECHO" 0)\n(setvar "EXPERT" 5)\n'
                    + build_villa_extension_blocks_lisp()
                    + '\n"ok"\n',
                    encoding="utf-8",
                )
                line_names = " ".join(f'"{name}"' for name in vctx.linetypes)
                base_block_names = " ".join(f'"{name}"' for name in ALL_49_BLOCKS)
                all_block_names = " ".join(f'"{name}"' for name in (*ALL_49_BLOCKS, *VILLA_EXTENSION_BLOCKS))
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
                (if (member nil (mapcar '(lambda (n) (tblsearch "BLOCK" n)) '({base_block_names}))) (load {_lsp_str(str(cblk_lsp))}))
                (load {_lsp_str(str(vblk_lsp))})
                (if (tblsearch "LAYER" "SCX-底图-灰阶") (command "_.-LAYER" "_LW" "0.05" "SCX-底图-灰阶" ""))
                (if (tblsearch "LAYER" "SCX-标注-灯具定位") (command "_.-LAYER" "_C" "220" "SCX-标注-灯具定位" ""))
                (setvar "LWDEFAULT" 9)
                (setvar "LTSCALE" 10.0)
                (setvar "CELTSCALE" 0.3)
                (setvar "INSUNITS" 4)
                (setvar "CLAYER" "0")
                (if (or (member nil (mapcar '(lambda (n) (tblsearch "BLOCK" n)) '({all_block_names})))
                        (member nil (mapcar '(lambda (n) (tblsearch "LTYPE" n)) '({line_names}))))
                  "MISSING_TEMPLATE_SYMBOL" (strcat "init_ok|TILEMODE=" (itoa (getvar "TILEMODE"))))
                """
                receipt = server.run_lisp(init_lisp, timeout=120, expected_path=sess.work_dwg).strip().strip('"')
            if receipt != "init_ok|TILEMODE=1":
                raise RuntimeError(f"G03: villa template initialization failed: {receipt}")
            print(f"2. Initialized villa environment ({len(ALL_49_BLOCKS) + len(VILLA_EXTENSION_BLOCKS)} blocks + {len(vctx.linetypes)} linetypes):", receipt)

            # Build per-floor greyscale base blocks once
            floor_built_bases: dict[int, dict[str, str]] = {}
            for fe in vctx.floors:
                fb: dict[str, str] = {}
                bases_cfg = fe.ctx.raw.get("bases", {})
                for bkey in required_bases(fe.ctx):
                    blk_name = f"SCX_BASE_{fe.tag}_{bkey.upper()}_GREY"
                    cfg = bases_cfg[bkey]
                    src_lsp = fe.ctx._res_path(cfg["grey_lsp"])
                    metadata = json.loads(fe.ctx._res_path(cfg["meta_json"]).read_text(encoding="utf-8"))
                    if file_hash(src_lsp) != metadata["grey_sha256"]:
                        raise RuntimeError(f"C02: [{fe.floor_id}] {bkey} base changed after preflight")
                    with temporary_lisp(f"vbase_{fe.tag}_{bkey}") as norm_lsp:
                        runner._ensure_thin_base_lsp(src_lsp, norm_lsp, col_solid=8, col_dashed=252, lw_code=5)
                        verify_base_program(norm_lsp, metadata["geometry_count"])
                        orig_c = fe.ctx.resolve_orig_center(cfg)
                        n_ent = sess.build_base_block_from_lsp(blk_name, norm_lsp, orig_c)
                    if n_ent <= 0 or n_ent != metadata["geometry_count"]:
                        raise RuntimeError(f"C02: incomplete [{fe.floor_id}] {bkey} block ({n_ent}/{metadata['geometry_count']})")
                    fb[bkey] = blk_name
                    print(f"   [{fe.floor_id}] Base {blk_name}: {n_ent} entities")
                floor_built_bases[fe.index] = fb

            b = ScxDrawingBuilder(sess)
            page_counts: dict[str, int] = {}
            total_created = 0
            # Check if different floors have different plan_s -> use floor-scoped DIMSTYLE names for P008!
            distinct_scales = {round(fe.ctx.plan_s, 6) for fe in vctx.floors}
            multi_scale = len(distinct_scales) > 1

            for slot in vctx.sheet_plan:
                start = len(sess._forms)
                base_blk = None
                n_dims = 0
                if slot.kind == "cover":
                    b.draw_cover_sheet(
                        slot.ox, slot.oy, vctx.project_name,
                        vctx.designer, vctx.reviewer, vctx.cover_date, vctx.phone,
                    )
                    if vctx.cover_subtitle:
                        b.add_mtext(
                            "SCX-图例与文字", slot.ox + 13870.0, slot.oy + 11100.0,
                            vctx.cover_subtitle, height=280.0, width=15000.0, attach=2, color=8,
                        )
                elif slot.kind == "cabinet" and slot.cabinet_idx is not None:
                    b.draw_sheet_frame(
                        slot.ox, slot.oy, vctx.project_name, slot.title, slot.sno,
                        vctx.draw_date, vctx.designer, vctx.reviewer,
                    )
                    runner.draw_p001_cabinet(
                        b, slot.ox, vctx.floors[0].ctx, oy=slot.oy,
                        cab_override=vctx.cabinets[slot.cabinet_idx],
                        inv_override=vctx.cabinet_systems[slot.cabinet_idx].inventory,
                    )
                elif slot.kind == "system":
                    b.draw_sheet_frame(
                        slot.ox, slot.oy, vctx.project_name, slot.title, slot.sno,
                        vctx.draw_date, vctx.designer, vctx.reviewer,
                    )
                    draw_p002_villa(b, slot.ox, slot.oy, vctx)
                elif slot.kind == "floor" and slot.floor_idx is not None and slot.role_code:
                    fe = vctx.floors[slot.floor_idx]
                    dstyle = f"睿光标注_{fe.tag}" if multi_scale else "睿光标注"
                    base_blk = runner.draw_plan_sheet(
                        b, slot.ox, slot.oy, slot.sno, slot.role_code, slot.title,
                        fe.ctx, fe.routes or {}, fe.p008_dims or [],
                        floor_built_bases[fe.index],
                        dim_style=dstyle, villa_blocks=True,
                    )
                    if slot.role_code == "P008":
                        n_dims = len(fe.p008_dims or [])
                page_counts[slot.sno] = require_page(
                    slot.sno, sess._forms[start:], base_blk, n_dims, kind=slot.kind,
                )

                # Chunk flush every ~1800 forms so large 35+ sheet villas flush fast & reliably
                if len(sess._forms) >= 1800:
                    total_created += sess.flush(regen=False)

            if sess._forms:
                total_created += sess.flush(regen=True)
            else:
                server.run_lisp('(command "_.REGEN") "ok"', timeout=60, expected_path=sess.work_dwg)

            n_queued = sum(page_counts.values())
            actual = server.run_lisp(
                """(setq _scx_ss (ssget "_X" '((410 . "Model")))) (if _scx_ss (sslength _scx_ss) 0)""",
                timeout=60, expected_path=sess.work_dwg,
            )
            if total_created != n_queued or actual.strip() != str(n_queued):
                raise RuntimeError(f"A09: villa model entity count mismatch: created={total_created} actual={actual.strip()} expected={n_queued}")
            print(f"3. Created {total_created}/{n_queued} native entities across {len(vctx.sheet_plan)} sheets cleanly!")

            # Live Gate 6: EXTMIN/EXTMAX across full 2D matrix
            exp_x, exp_y = vctx.extents_bounds()
            ext_ok, ext_msg, _ = sess.verify_extents(exp_x, exp_y, pad=350.0)
            print(f"[QA GATE 6 — Live Villa EXTMIN/EXTMAX] {'PASS' if ext_ok else 'FAIL'}: {ext_msg}")
            if not ext_ok and not args.force:
                raise SystemExit(f"Gate 6 FAILED (villa extents drift!): {ext_msg}")

            # Export A3 PDFs + bookmarked merged PDF + QA renders
            jobs = []
            titles = []
            net_pages = []
            if not args.no_pdf:
                for slot in vctx.sheet_plan:
                    w, h = (27131.65, 19185.95) if slot.kind == "cover" else (SHEET_W, SHEET_H)
                    jobs.append((vctx.out_pdf_dir / f"{slot.sno}.pdf", (slot.ox, slot.oy, slot.ox + w, slot.oy + h)))
                    titles.append(f"{slot.sno} {slot.title}")
                    if slot.role_code == "NETWORK":
                        net_pages.append(slot.sno)
            sess.save_and_export_batch(
                vctx.out_dwg, jobs, owner=vctx.owner, fingerprint=vctx.fingerprint,
                merged_pdf=vctx.out_merged_pdf if jobs else None, titles=titles,
                qa_dir=vctx.out_qa_dir, network_page=net_pages or None,
                roles=page_roles(vctx) if jobs else None,
            )
            print(f"Verified villa delivery: {vctx.out_dwg}, {len(jobs)} A3 PDFs -> {vctx.out_merged_pdf}")

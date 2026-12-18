"""Offline checks shared by preview and production. No filesystem or CAD calls."""
from __future__ import annotations

import math

from scx_builder import _pt_dist_to_rect, _unpack_box, simplify_ortho_polyline


PORT_TOLERANCE = 4.0
PANEL_KEYS = (1, 2, 3, 4, 6, 8)
HUB_NAMES = ("SMART_BOX", "POWER_BOX", "WEAK_BOX")


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _number(value):
    try:
        return not isinstance(value, bool) and math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _integer(value):
    if type(value) is int:
        return True
    if not isinstance(value, str) or not value.isdecimal():
        return False
    try:
        int(value)
        return True
    except ValueError:
        return False


def panel_block_name(keys: int | str) -> str:
    """Match a supported key count exactly, including legacy numeric strings."""
    if not _integer(keys) or int(keys) not in PANEL_KEYS:
        raise ValueError(f"[D07] keys={keys!r} 不支持，请确认面板键数 {PANEL_KEYS}")
    return f"SCX_KNX_PANEL_{int(keys)}"


def validated_sheets(raw: dict, defaults: list[tuple[str, str]]) -> list[tuple[str, str]]:
    """Validate against the actual page registry (P009 can have either role)."""
    if "sheets" not in raw:
        return defaults
    requested = raw["sheets"]
    if not isinstance(requested, list) or not requested:
        raise ValueError("[D08] sheets 必须是非空图页清单")
    available = dict(defaults)
    chosen = {}
    errors = []
    for i, entry in enumerate(requested):
        if not isinstance(entry, list) or len(entry) != 2 or not all(map(_text, entry)):
            errors.append(f"[D08] sheets[{i}] 需要 [图号, 非空标题]")
            continue
        code, title = entry
        if code not in available:
            errors.append(f"[D08] sheets[{i}] 未注册图号 {code}，可选 {', '.join(available)}")
        elif code in chosen:
            errors.append(f"[D08] sheets[{i}] 重复图号 {code}")
        else:
            chosen[code] = title
    if errors:
        raise ValueError("\n".join(errors))
    omitted = [code for code in available if code not in chosen]
    if omitted:
        print(f"[D08] 局部复核，未选择 {', '.join(omitted)}，不能作为整套交付")
    return list(chosen.items())


class _SpecCheck:
    """Collect path-qualified errors before any routing or output directory creation."""

    def __init__(self, raw: dict, meta: dict):
        self.raw = raw
        self.meta = meta
        self.errors = []
        self.defaults = []
        self.hubs = self.mapping(raw.get("hubs"), "hubs")
        self.hatches = self.mapping(self.hubs.setdefault("ac_hatches", {}), "hubs.ac_hatches")
        self.network = self.mapping(raw.get("network", {}), "network")
        self.routes = self.mapping(raw.get("routes", {}), "routes")
        self.knx = {"smart_box"}
        self.aux = set()
        self.wired = set()

    def error(self, path, reason, code="D09"):
        self.errors.append(f"[{code}] {path} {reason}")

    def mapping(self, value, path):
        if not isinstance(value, dict):
            self.error(path, "须为对象")
            return {}
        return value

    def array(self, value, path):
        if not isinstance(value, list):
            self.error(path, "须为数组")
            return []
        return value

    def items(self, section, key, prefix=""):
        name = prefix + key
        for i, item in enumerate(self.array(section.get(key, []), name)):
            path = f"{name}[{i}]"
            if not isinstance(item, dict):
                self.error(path, "须为对象")
                continue
            yield path, i, item

    def point(self, pt, path):
        if not isinstance(pt, list) or len(pt) != 2 or not all(map(_number, pt)):
            self.error(path, "须为两个有限坐标 [x, y]（mm）")
            return False
        # A few older specs contain numeric strings. Rendering also uses these
        # points directly, so normalize them for both preview and production.
        pt[:] = map(float, pt)
        return True

    def fields(self, item, path, *, numbers=(), flags=(), strings=()):
        for key in numbers:
            if key in item:
                if _number(item[key]):
                    item[key] = float(item[key])
                else:
                    self.error(f"{path}.{key}", "须为有限数值")
        for key in flags:
            if key in item and not isinstance(item[key], bool):
                self.error(f"{path}.{key}", "须为 true 或 false")
        for key in strings:
            if key in item and not isinstance(item[key], str):
                self.error(f"{path}.{key}", "须为文本")

    def symbol(self, item, path):
        valid_point = self.point(item.get("pt"), path + ".pt")
        self.fields(item, path, numbers=("rot",), strings=("label",))
        if "box" in item:
            box = item["box"]
            if not isinstance(box, list) or len(box) not in (2, 4) or not all(
                _number(extent) and float(extent) > 0 for extent in box
            ):
                self.error(path + ".box", "须提供 2 或 4 个正数半尺寸")
        return valid_point

    def block(self, name, path):
        if not _text(name) or name not in self.meta:
            self.error(path, f"未找到图块 {name!r}，请确认型号及母版", "D07")

    def default(self, item, path, key, value):
        if key not in item:
            self.defaults.append(f"{path}.{key}={value}")
            item[key] = value
        return item[key]

    def register(self, names, ident, path):
        if not _text(ident) or ident != ident.strip() or "->" in ident:
            self.error(path, "ID 不能为空、带首尾空格或包含 ->", "E02")
        elif ident in names:
            self.error(path, f"ID {ident} 与 {names[ident]} 冲突", "E02")
        else:
            names[ident] = path
            return True
        return False

    def hatch(self, key, path):
        if not isinstance(key, str) or key not in self.hatches:
            choices = ", ".join(self.hatches) or "无"
            self.error(path, f"未知检修口 {key!r}，可选 {choices}", "E06")

    def project(self):
        proj = self.mapping(self.raw.get("project"), "project")
        if not _text(proj.get("name")):
            self.error("project.name", "须为非空文本")
        if "slug" in proj:
            slug = proj["slug"]
            if not _text(slug) or slug in (".", "..") or any(c in slug for c in "/\\\0"):
                self.error("project.slug", "须为单个非空文件名，不能使用目录路径")
        self.fields(proj, "project", flags=("auto_fit", "keep_orig_icons", "keep_orig_lights", "wood_loops", "auto_skip_empty_sheets"),
                    strings=("draw_date", "cover_date", "designer", "reviewer", "phone"))
        for key in ("plan_scale", "plan_cx", "plan_cy"):
            v = proj.get(key)
            if v not in (None, "auto") and (not _number(v) or (key == "plan_scale" and float(v) <= 0)):
                self.error("project." + key, "须为 auto 或有限数值，比例须大于零")
        scale = proj.get("plan_scale")
        if proj.get("auto_fit") is False and _number(scale) and float(scale) > 1:
            self.error("project.plan_scale", "[F05] 手动比例不得超过 1:1，请改为 1 或启用 auto_fit")
        outputs = self.mapping(self.raw.get("outputs", {}), "outputs")
        if "dir" in outputs and not _text(outputs["dir"]):
            self.error("outputs.dir", "须为非空路径")
        bases = self.mapping(self.raw.get("bases", {}), "bases")
        for name in ("plan", "ceil", "ceil_led"):
            if name == "ceil_led" and bases.get(name) is None:
                continue
            path = "bases." + name
            base = self.mapping(bases.get(name, {}), path)
            self.fields(base, path, flags=("walls_confirmed",), strings=("meta_json", "grey_lsp", "color_lsp"))
            if "orig_center" in base:
                self.point(base["orig_center"], path + ".orig_center")
        for key in ("power_box", "smart_box", "weak_box"):
            if key == "weak_box" and self.hubs.get(key) is None:
                continue
            path = "hubs." + key
            hobj = self.mapping(self.hubs.get(key), path)
            self.symbol(hobj, path)
            self.fields(hobj, path, flags=("is_riser",), strings=("legend_label",))
            trunk = "p003_cat6" if key == "weak_box" else "p004_bvr4"
            if hobj.get("is_riser") is True and self.routes.get(trunk):
                self.error("routes." + trunk, f"与 {path}.is_riser=true 冲突", "E01")
        for key, point in self.hatches.items():
            self.point(point, f"hubs.ac_hatches.{key}")
        active = ["spots_55", "spots_75", "grilles", "chandeliers", "decor_lamps", "leds_ceiling"]
        self.wood_loops_enabled = proj.get("wood_loops", True)
        if self.wood_loops_enabled:
            active.append("leds_wood")
        elif self.routes.get("p007_loops"):
            self.error("routes.p007_loops", "与 project.wood_loops=false 冲突")
        if not self.hatches and any(self.raw.get(key) for key in active):
            self.error("hubs.ac_hatches", "缺少检修口，无法连接 " + ", ".join(k for k in active if self.raw.get(k)))

    def cabinet(self):
        cab = self.mapping(self.raw.get("cabinet", {}), "cabinet")
        self.fields(cab, "cabinet", strings=("title", "note", "opening_size"))
        if "rows" in cab and (type(cab["rows"]) is not int or cab["rows"] not in (3, 4)):
            self.error("cabinet.rows", "须为 3 或 4 排", "D02")
        if cab.get("rows") == 3 and cab.get("row4"):
            self.error("cabinet.row4", "三排机柜不能包含第四排模块", "D02")
        for key in ("row1", "row2", "row3", "row4", "modules"):
            for path, _, item in self.items(cab, key, "cabinet."):
                self.block(item.get("block"), path + ".block")
                if not _text(item.get("label")):
                    self.error(path + ".label", "须为非空文本")
        diagram = self.mapping(self.raw.get("system_diagram", {}), "system_diagram")
        self.fields(diagram, "system_diagram", flags=("dual_ch_single_dali_module", "reserve_dali", "reserve_curtain_motor"),
                    strings=("summary_note",))
        if "reserve_panel_keys" in diagram and (not _integer(diagram["reserve_panel_keys"])
                                                or int(diagram["reserve_panel_keys"]) not in PANEL_KEYS):
            self.error("system_diagram.reserve_panel_keys", "预留面板须为 1/2/3/4/6/8 键")
        for key in ("ceiling_led_drivers", "wood_led_drivers", "rgbw_led_drivers", "dr_relay_count"):
            if key in diagram and (not _integer(diagram[key]) or int(diagram[key]) < 0):
                self.error("system_diagram." + key, "须为非负整数")
        path = "system_diagram.cabinet_modules_p002"
        for i, label in enumerate(self.array(diagram.get("cabinet_modules_p002", []), path)):
            if not _text(label):
                self.error(f"{path}[{i}]", "须为非空文本")

    def devices(self):
        names = {k: "机箱保留名" for k in (*HUB_NAMES, "smart_box", "power_box", "weak_box")}
        for key in self.hatches:
            self.register(names, key, "hubs.ac_hatches." + key)
        power_names = names.copy()
        for key in ("panels", "curtains", "sensors", "grilles", "sockets", "room_labels", "aux_220v_devices"):
            for path, _, item in self.items(self.raw, key):
                self.symbol(item, path)
                ident = item.get("id")
                if key in ("panels", "curtains", "sensors") and self.register(names, ident, path + ".id"):
                    self.knx.add(ident)
                if key == "panels":
                    self.fields(item, path, numbers=("wall_x", "wall_y"), flags=("snap_to_wall", "free_standing"))
                    side = str(item.get("wall_side", "")).strip().upper()
                    if ("wall_x" in item and side not in ("W", "E") or
                            "wall_y" in item and side not in ("N", "S") or side not in ("", "W", "E", "N", "S")):
                        self.error(path + ".wall_side", "须与 wall_x 或 wall_y 对应")
                    keys = self.default(item, path, "keys", 8)
                    try:
                        self.block(panel_block_name(keys), path + ".keys")
                    except ValueError as exc:
                        self.errors.append(f"{exc} ({path}.keys)")
                elif key == "curtains":
                    kind = self.default(item, path, "kind", "open")
                    if kind not in ("open", "roller"):
                        self.error(path + ".kind", "须为 open 或 roller，请确认", "D07")
                    else:
                        self.block("SCX_OPEN_CURTAIN_MOTOR" if kind == "open" else "SCX_ROLLER_MOTOR", path)
                elif key == "aux_220v_devices":
                    self.fields(item, path, flags=("show_on_p003",))
                    if not _text(ident) or ident != ident.strip() or "->" in ident:
                        self.error(path + ".id", "须为有效辅助设备 ID", "E02")
                    elif self.register(power_names, "AUX_" + ident, path + ".id"):
                        self.aux.add(ident)
                        if item.get("show_on_p003", True):
                            self.register(names, "AUX_" + ident, path + ".id")
                    kind = str(self.default(item, path, "kind", "ipad")).strip().lower()
                    if kind not in ("ipad", "homepod", "garden_box"):
                        self.error(path + ".kind", "须为 ipad、homepod 或 garden_box，请确认", "D07")
                    elif kind == "ipad":
                        self.block("SCX_IPAD_WALL", path)
                    elif kind == "garden_box" and "SCX_GARDEN_BOX" in self.meta:
                        self.block("SCX_GARDEN_BOX", path)
                elif key == "sockets":
                    self.block(item.get("block", "SCX_SOCKET_STD"), path + ".block")
                    if "scale" in item and (not _number(item["scale"]) or float(item["scale"]) <= 0):
                        self.error(path + ".scale", "须为正数")
                elif key == "room_labels" and not _text(item.get("text")):
                    self.error(path + ".text", "须为非空文本")
        for key in ("spots_75", "spots_55"):
            for i, point in enumerate(self.array(self.raw.get(key, []), key)):
                self.point(point, f"{key}[{i}]")

    def network_nodes(self):
        names = {k: "机箱保留名" for k in ("SMART_BOX", "WEAK_BOX", "smart_box", "weak_box")}
        self.fields(self.network, "network", flags=("include_smart_box", "show_ac_hatches"))
        weak = bool(self.hubs.get("weak_box"))
        if self.network.get("include_smart_box", weak):
            self.wired.add("SMART_BOX")
        for key, prefix in (("aps", "AP"), ("poe_cameras", "POE"), ("lan_ports", "LAN"), ("wireless_cameras", "WCAM")):
            for path, i, item in self.items(self.network, key, "network."):
                self.symbol(item, path)
                ident = item.get("id", f"{prefix}{i + 1}")
                if self.register(names, ident, path + ".id") and key != "wireless_cameras":
                    self.wired.add(ident)
        if not weak and (self.wired or self.routes.get("p003_cat6") or self.routes.get("p009_cat6")):
            self.error("hubs.weak_box", "有 AP、PoE、有线网口或机箱 CAT6 接线需求，必须指定弱电箱", "E01")

    def path(self, pts, path):
        points = self.array(pts, path)
        valid = [self.point(pt, f"{path}[{i}]") for i, pt in enumerate(points)]
        if not all(valid):
            return False
        if len(simplify_ortho_polyline(points)) < 2:
            self.error(path, "路径去重后至少需要两个不同的有效点", "E03")
            return False
        return True

    def manual_routes(self):
        for key in ("p003_cat6", "p004_bvr4"):
            if key in self.routes:
                self.path(self.routes[key], "routes." + key)
        for key, targets in (("p003_dali", self.hatches), ("p004_feeders", self.hatches),
                             ("p004_aux_220v", self.aux), ("p009_cat6", self.wired)):
            name = "routes." + key
            for dest, pts in self.mapping(self.routes.get(key, {}), name).items():
                path = name + "." + dest
                if targets is self.hatches:
                    self.hatch(dest, path)
                elif dest not in targets:
                    self.error(path, "未找到目标有线设备", "E03")
                self.path(pts, path)
        for path, _, chain in self.items(self.routes, "p005_chains", "routes."):
            self.hatch(chain.get("hatch"), path + ".hatch")
            self.path(chain.get("pts"), path + ".pts")
            if not _number(chain.get("offset", 75)) or float(chain.get("offset", 75)) == 0:
                self.error(path + ".offset", "须为非零有限数值")

    def knx_edges(self):
        # Union-find over *equipment IDs*. Degree >2 at a real device is legal.
        parents = {key: key for key in self.knx}
        edges = {}

        def root(key):
            while key != parents[key]:
                parents[key] = parents[parents[key]]
                key = parents[key]
            return key

        for path, _, edge in self.items(self.routes, "p003_knx_segments", "routes."):
            self.fields(edge, path, numbers=("via_x", "via_y"), flags=("horiz_first",))
            if "pts" in edge:
                self.path(edge["pts"], path + ".pts")
            valid = True
            for key in ("from", "to"):
                if edge.get(key) == "SMART_BOX":
                    edge[key] = "smart_box"
                ident = edge.get(key)
                if not _text(ident) or ident not in self.knx:
                    self.error(path + "." + key, f"未知 KNX 设备 {ident!r}", "E03")
                    valid = False
            if not valid:
                continue
            u, v = edge["from"], edge["to"]
            pair = frozenset((u, v))
            a, b = root(u), root(v)
            if u == v:
                self.error(path, f"自环 {u}", "E15")
            elif pair in edges:
                self.error(path, f"重边 {u}—{v}，已见 {edges[pair]}", "E15")
            elif a == b:
                self.error(path, f"{u}—{v} 构成闭环", "E15")
            else:
                parents[a] = b
            edges.setdefault(pair, path)

    def lighting(self, wood=False):
        """Bind each manual loop to one real fixture. Reuse the fixture's cores."""
        sources = {}
        names = {}
        key, prefix = ("leds_wood", "WLED") if wood else ("leds_ceiling", "LED")
        for path, i, strip in self.items(self.raw, key):
            ident = strip.get("id", f"{prefix}{i}")
            valid = self.register(names, ident, path + ".id")
            for field in ("p1", "p2", "start_pt", "label_pt"):
                if field in ("p1", "p2") or field in strip:
                    valid = self.point(strip.get(field), path + "." + field) and valid
            kind = str(strip.get("kind", "LINE")).strip().upper()
            strip["kind"] = kind
            if kind not in ("LINE", "RECT") or (wood and kind == "RECT"):
                self.error(path + ".kind", "木作仅支持 LINE，吊顶支持 LINE 或 RECT", "E05")
            elif valid and kind == "RECT":
                if any(a == b for a, b in zip(strip["p1"], strip["p2"])):
                    self.error(path, "矩形灯带宽高须大于零", "E05")
                elif "start_pt" in strip and _fixture_start(strip, strip["start_pt"]) is None:
                    self.error(path + ".start_pt", "矩形起点须在边上", "E05")
            if valid and strip["p1"] == strip["p2"]:
                self.error(path, "灯带两个端点不能重合", "E04")
            if wood and not self.wood_loops_enabled:
                continue  # geometry-only legacy strips have no power or hatch dependency
            if "hatch" in strip:
                self.hatch(strip["hatch"], path + ".hatch")
            self.fields(strip, path, flags=("allow_mid_tap",), strings=("wire_label",))
            if str(strip.get("kind", "LINE")).upper() != "RECT" and strip.get("allow_mid_tap"):
                self.error(path + ".allow_mid_tap", "直线灯带只能接物理端点，禁止中接", "E04")
            cores = strip.get("cores", 3)
            supported = (2, 3) if wood else (2, 3, 5)
            if not _integer(cores) or int(cores) not in supported:
                self.error(path + ".cores", f"本页支持的芯数为 {supported}，请确认", "E04")
                valid = False
            if valid:
                sources[ident] = strip

        if not wood:
            for i, item in enumerate(self.array(self.raw.get("chandeliers", []), "chandeliers")):
                path = f"chandeliers[{i}]"
                fixture = item if isinstance(item, dict) else {"pt": item}
                ident = fixture.get("id", f"CH{i}")
                valid = self.register(names, ident, path + ".id")
                if "hatch" in fixture:
                    self.hatch(fixture["hatch"], path + ".hatch")
                if "cores" in fixture and (not _integer(fixture["cores"]) or int(fixture["cores"]) not in (2, 3)):
                    self.error(path + ".cores", "吊灯回路仅支持 2 或 3 芯，请确认", "E04")
                    valid = False
                elif "cores" in fixture:
                    fixture["cores"] = int(fixture["cores"])
                if "control" in fixture:
                    mode = str(fixture["control"]).strip().lower()
                    if mode not in ("actuator", "dali", "dr", "panel"):
                        self.error(path + ".control", "须为 actuator、DALI、DR 或 panel", "E04")
                    fixture["control"] = mode
                if self.point(fixture.get("pt"), path + ".pt") and valid:
                    sources[ident] = {"pt": fixture["pt"], "hatch": fixture.get("hatch"),
                                      "cores": int(fixture.get("cores", 3)), "control": fixture.get("control")}
            occupied = {tuple(s["pt"]): k for k, s in sources.items() if "pt" in s}
            occupied.update({tuple(p): k for k, p in self.hatches.items() if isinstance(p, list)
                             and len(p) == 2 and all(type(n) in (int, float) for n in p)})
            for path, i, lamp in self.items(self.raw, "decor_lamps"):
                ident = lamp.get("id", f"DEC{i}")
                valid = self.register(names, ident, path + ".id")
                valid = self.symbol(lamp, path) and valid
                kind = str(lamp.get("kind", "sconce")).strip().lower()
                lamp["kind"] = kind
                if kind not in ("sconce", "pendant", "linear_pendant"):
                    self.error(path + ".kind", "须为 sconce、pendant 或 linear_pendant", "D07")
                    valid = False
                if "hatch" in lamp:
                    self.hatch(lamp["hatch"], path + ".hatch")
                if str(lamp.get("control", "dali")).strip().lower() != "dali":
                    self.error(path + ".control", "装饰灯仅支持 DALI 驱动", "E04")
                cores = lamp.get("cores", 2)
                if not _integer(cores) or int(cores) not in (2, 3):
                    self.error(path + ".cores", "装饰灯回路仅支持 2 或 3 芯，请确认", "E04")
                    valid = False
                extras = self.array(lamp.get("extra_pts", []), path + ".extra_pts")
                valid = valid and isinstance(lamp.get("extra_pts", []), list)
                for ei, ept in enumerate(extras):
                    valid = self.point(ept, f"{path}.extra_pts[{ei}]") and valid
                if valid:
                    for j, pt in enumerate([lamp["pt"], *extras]):
                        where = path + (f".extra_pts[{j-1}]" if j else ".pt")
                        if tuple(pt) in occupied:
                            self.error(where, f"与 {occupied[tuple(pt)]} 中心重合", "E04")
                        occupied[tuple(pt)] = where
                    sources[ident] = {"pt": lamp["pt"], "hatch": lamp.get("hatch"), "cores": int(cores),
                                      "control": "dali"}

        used = set()
        for path, _, loop in self.items(self.routes, "p007_loops" if wood else "p006_loops", "routes."):
            self.hatch(loop.get("hatch"), path + ".hatch")
            self.fields(loop, path, strings=("wire_label",))
            if "label_pt" in loop:
                self.point(loop["label_pt"], path + ".label_pt")
            if not self.path(loop.get("pts"), path + ".pts"):
                continue
            matches = []
            for ident, source in sources.items():
                if "device_id" in loop and loop["device_id"] != ident:
                    continue
                start = _fixture_start(source, loop["pts"][0])
                if start is not None:
                    matches.append((ident, source, start))
            if len(matches) != 1:
                self.error(path, "未能唯一匹配灯带端点或吊灯，设备及 cores 待确认，请核对 device_id 与 pts[0]", "E04")
                continue
            ident, source, start = matches[0]
            if ident in used:
                self.error(path, f"设备 {ident} 重复接入", "E04")
            used.add(ident)
            expected = int(source.get("cores", 3))
            cores = loop.get("cores", expected)
            if not _integer(cores) or int(cores) != expected:
                self.error(path + ".cores", f"与设备 {ident} 的 {expected} 芯定义冲突", "E04")
            if source.get("hatch") and source["hatch"] != loop.get("hatch"):
                self.error(path + ".hatch", f"与设备 {ident} 指定的 {source['hatch']} 冲突", "E04")
            mode = source.get("control") or ("dali" if expected == 2 or "p1" in source else None)
            if "control" in loop and str(loop["control"]).strip().lower() != mode:
                self.error(path + ".control", f"与设备 {ident} 控制方式冲突，请在设备上定义", "E04")
            loop["device_id"] = ident
            loop["pts"][0] = start
            loop["cores"] = expected
            for field in ("wire_label", "label_pt"):
                if field in source:
                    loop.setdefault(field, source[field])


def _fixture_start(source, pt):
    if "p1" not in source:
        options = [source["pt"]]
    elif str(source.get("kind", "LINE")).upper() == "RECT":
        # A rectangular strip may be fed anywhere on an edge, not only at a corner.
        x, y = pt
        x1, y1 = source["p1"]
        x2, y2 = source["p2"]
        if min(x1, x2) <= x <= max(x1, x2) and y in (y1, y2):
            return pt
        if min(y1, y2) <= y <= max(y1, y2) and x in (x1, x2):
            return pt
        return None
    else:
        options = [source["p1"], source["p2"]]
    # Never accept a mid-strip point as a physical endpoint, even on short strips.
    return next((position for position in options if position == pt), None)


def validate_villa_header(raw, meta):
    """Use the same primitive and cabinet checks before normalizing floor overrides."""
    check = _SpecCheck(dict(raw, hubs={}), meta)
    project = check.mapping(raw.get("project"), "project")
    check.fields(project, "project", flags=("auto_skip_empty_sheets", "auto_fit", "wood_loops",
                                            "keep_orig_icons", "keep_orig_lights"),
                 strings=("sheet_order", "sheet_layout", "slug", "name", "draw_date", "cover_date",
                          "cover_subtitle", "designer", "reviewer", "phone"))
    slug = project.get("slug", "villa")
    if not _text(slug) or slug.strip() in (".", "..") or any(c in slug for c in "/\\\0"):
        check.error("project.slug", "须为单个文件名")
    check.fields(check.mapping(raw.get("outputs", {}), "outputs"), "outputs", strings=("dir",))
    check.cabinet()
    if "cabinets" in raw:
        if raw.get("cabinet"):
            check.error("cabinets", "与 cabinet 不能同时使用")
        for i, cab in enumerate(check.array(raw["cabinets"], "cabinets")):
            local = _SpecCheck({"hubs": {}, "cabinet": cab}, meta)
            local.cabinet()
            check.errors.extend(f"cabinets[{i}] {e}" for e in local.errors)
    for i, floor in enumerate(check.array(raw.get("floors"), "floors")):
        path = f"floors[{i}]"
        f = check.mapping(floor, path)
        if not _text(f.get("id")):
            check.error(path + ".id", "须为非空文本")
        check.fields(f, path, flags=("auto_fit", "keep_orig_icons", "keep_orig_lights", "wood_loops"),
                     strings=("base_prefix",))
        for key in ("project", "system_diagram", "hubs", "bases", "network", "routes"):
            if key in f:
                check.mapping(f[key], path + "." + key)
    if check.errors:
        raise ValueError("\n".join(check.errors))


def validate_spec(raw: dict, meta: dict) -> None:
    """Normalize supported legacy forms in memory. Never rewrite the user's JSON."""
    if not isinstance(raw, dict):
        raise ValueError("[D09] 项目配置顶层须为对象")
    check = _SpecCheck(raw, meta)
    check.project()
    check.cabinet()
    check.devices()
    check.network_nodes()
    check.manual_routes()
    check.knx_edges()
    check.lighting()
    check.lighting(wood=True)
    if check.errors:
        raise ValueError("\n".join(check.errors))
    if check.defaults:
        print("[D07] 沿用旧配置默认值 " + ", ".join(check.defaults))


def port_issues(name, points, source, target):
    """Use the same E17 checks during candidate selection and final QA."""
    issues = []
    pts = simplify_ortho_polyline(points)
    if len(pts) < 2:
        issues.append(f"{name} 裁剪去重后不足两个有效点")
        return issues
    for side, point, dev in (("start", pts[0], source), ("end", pts[-1], target)):
        if dev is None:  # P005 terminates on its fixture chain, covered by Gate 4.
            continue
        ident, (cx, cy), box = dev
        lx, by, rx, ty = _unpack_box(box)
        gap = _pt_dist_to_rect(*point, cx - lx, cy - by, cx + rx, cy + ty)
        if gap > PORT_TOLERANCE:
            issues.append(f"{name}.{side} -> {ident} 间距 {gap:.1f}mm")
        elif any((lx, by, rx, ty)):
            neighbour = pts[1] if side == "start" else pts[-2]
            x, y = point
            dx, dy = neighbour[0]-x, neighbour[1]-y
            tol = PORT_TOLERANCE
            if not ((abs(x-(cx-lx)) <= tol and dx < 0) or (abs(x-(cx+rx)) <= tol and dx > 0)
                    or (abs(y-(cy-by)) <= tol and dy < 0) or (abs(y-(cy+ty)) <= tol and dy > 0)):
                issues.append(f"E17 {name}.{side} -> {ident} reversed or tangent")
    return issues


def endpoint_issues(ctx, routes, network_devices) -> list[str]:
    """Check trimmed geometry against the named source and target, not a nearby symbol."""
    issues = []
    smart = ("SMART_BOX", ctx.smart_box, ctx.box_smart)
    power = ("POWER_BOX", ctx.power_box, ctx.box_power)
    weak = ("WEAK_BOX", ctx.weak_box, ctx.box_weak)
    hatches = {k: (k, pt, ctx.box_hatch) for k, pt in ctx.ac_hatches.items()}
    knx = {"SMART_BOX": smart, "smart_box": smart}
    for key, box in (("panels", ctx.panel_box), ("sensors", ctx.sensor_box), ("curtains", ctx.curtain_box)):
        for item in ctx.raw.get(key, []):
            knx[item["id"]] = (item["id"], item["pt"], box(item))
    aux = {a["id"]: (a["id"], a["pt"], ctx.aux_220v_box(a)) for a in ctx.raw.get("aux_220v_devices", [])}
    network = {name: (name, pt, box) for name, pt, box in network_devices}

    def check(name, points, source, target):
        issues.extend(port_issues(name, points, source, target))

    for i, pts in enumerate(routes["p3_cat6"]):
        check(f"P003 CAT6_{i}", pts, weak, smart)
    for name, pts in routes["p3_eib"]:
        u, v = name.split("->", 1)
        check(f"P003 EIB_{name}", pts, knx[u], knx[v])
    for k, pts in routes["p3_dali"]:
        check(f"P003 DALI_{k}", pts, smart, hatches[k])
    if routes.get("p4_bvr4"):
        check("P004 BVR4", routes["p4_bvr4"], power, smart)
    for k, pts in routes["p4_feeders"]:
        check(f"P004 FEEDER_{k}", pts, smart, hatches[k])
    for k, pts in routes.get("p4_aux_220v", []):
        check(f"P004 AUX220_{k}", pts, power, aux[k])
    for name, orange, blue in routes["p5_pairs"]:
        hatch = hatches[name.rsplit("_", 1)[0]]
        check(f"P005 O_{name}", orange, hatch, None)
        check(f"P005 B_{name}", blue, hatch, None)
    for tag, key in (("P006", "p6_loops"), ("P007", "p7_loops")):
        for name, start, pts in routes.get(key, []):
            hatch = hatches[name.split("_", 1)[1]]
            check(f"{tag} {name}", pts, (name, start, (0.0, 0.0)), hatch)
    for name, pts in routes.get("p6_decor_chains", []):
        edge = ctx.decor_edges().get(name)
        if edge:
            check(f"P006 {name}", pts, *edge)
        else:
            issues.append(f"P006 {name} 未知串联段")
    for name, pts in routes.get("p9_cat6", []):
        check(f"P009 {name}", pts, weak, network[name.split("_", 1)[1]])
    return issues


def wire_issues(paths, scale, widths=None):
    """Check the actual final strokes of one system. Only endpoint pairs can share a port."""
    segments, issues = [], []
    for name, points in paths:
        pts = simplify_ortho_polyline(points)
        width = (widths or {}).get(name, 20.) / scale
        for a, b in zip(pts, pts[1:]):
            if min(abs(a[0]-b[0]), abs(a[1]-b[1])) > 1.:
                issues.append(f"E10 {name} non-orthogonal")
                continue
            axis = int(abs(a[0]-b[0]) <= 1.)
            lo, hi = sorted((a[axis], b[axis]))
            level = a[1-axis]
            for other, other_axis, low, high, center, stroke in segments:
                if other == name:
                    continue
                if axis == other_axis:
                    if min(high, hi) <= max(low, lo):
                        continue
                    if abs(level-center) + 1e-6 < (width+stroke)/2:
                        issues.append(f"E10 {other} / {name} overlapping widths")
                elif (low-1. <= level <= high+1. and lo-1. <= center <= hi+1.
                      and ((low+1. < level < high-1.) != (lo+1. < center < hi-1.))):
                    issues.append(f"E10 {other} / {name} T-junction")
            segments.append((name, axis, lo, hi, level, width))
    return issues


def paired_tracks(orange, blue):
    """Compare actual offsets from the fixture end. The hatch can clip leading bends."""
    a, b = map(simplify_ortho_polyline, (orange, blue))
    n = min(len(a), len(b)) - 1
    if n < 1:
        return False
    spacing = None
    for i in range(1, n+1):
        u, v = a[-i-1], a[-i]
        p, q = b[-i-1], b[-i]
        # Compare travel direction and the signed normal separation of every
        # common leg. A remote parallel stub alone is not evidence of a pair.
        axis = int(abs(v[0]-u[0]) <= 1.)
        t = 1 - axis
        if (abs(u[t]-v[t]) > 1. or abs(p[t]-q[t]) > 1.
                or (v[axis]-u[axis]) * (q[axis]-p[axis]) <= 0):
            return False
        offset = (q[t]-v[t]) * (1 if v[axis] > u[axis] else -1) * (1 if axis == 0 else -1)
        if spacing is None:
            if abs(v[axis]-q[axis]) > 1.:
                return False
            spacing = offset
        if abs(offset-spacing) > 1.:
            return False
    # Unmatched segments are allowed only near the clipped hatch end.
    longer, shorter = (a, b) if len(a) > len(b) else (b, a)
    return all(math.dist(p, shorter[0]) <= 2*abs(spacing)+PORT_TOLERANCE
               for p in longer[:len(longer)-len(shorter)])


def coverage_issues(ctx, routes):
    from collections import Counter
    issues = []

    def compare(title, wanted, actual):
        left, right = Counter(wanted), Counter(actual)
        if left != right:
            issues.append(f"E16 {title} missing={dict(left-right)} extra={dict(right-left)}")

    expect_p3_c6 = [1] if (ctx.weak_box and not getattr(ctx, "weak_is_riser", False)) else []
    compare("P003 CAT6", expect_p3_c6, [1]*len(routes["p3_cat6"]))
    compare("P003 DALI", ctx.ac_hatches.keys(), [k for k, _ in routes["p3_dali"]])
    compare("P004 FEEDER", ctx.ac_hatches.keys(), [k for k, _ in routes["p4_feeders"]])
    compare("P004 AUX", [d["id"] for d in ctx.raw.get("aux_220v_devices", [])],
            [k for k, _ in routes.get("p4_aux_220v", [])])
    net = ctx.network_cfg
    expected = ["SMART_BOX"] if ctx.net_sheet_no and ctx.weak_box and net.get("include_smart_box", True) else []
    for field, prefix in (("aps", "AP"), ("poe_cameras", "POE"), ("lan_ports", "LAN")):
        expected.extend(d.get("id", f"{prefix}{i+1}") for i, d in enumerate(net.get(field, [])))
    compare("P009 CAT6", expected, [k.removeprefix("CAT6_") for k, _ in routes["p9_cat6"]])
    for key, name, prefix in (("leds_ceiling", "p6", "LED"), ("leds_wood", "p7", "WLED")):
        fixtures = ctx.raw.get(key, []) if name == "p6" or ctx.wood_loops_enabled else []
        expected = [d.get("id", f"{prefix}{i}") for i, d in enumerate(fixtures)]
        if name == "p6":
            expected.extend(d.get("id", f"CH{i}") if isinstance(d, dict) else f"CH{i}"
                            for i, d in enumerate(ctx.raw.get("chandeliers", [])))
            expected.extend(d.get("id", f"DEC{i}") for i, d in enumerate(ctx.raw.get("decor_lamps", [])))
        actual = []
        meta = routes.get(name + "_loop_meta", {})
        for loop, start, path in routes[name + "_loops"]:
            item = meta.get(loop, meta.get(loop.split("_", 1)[0], {}))
            actual.append(item.get("device_id", "?"))
        compare("P00" + name[-1], expected, actual)
    for name, orange, blue in routes["p5_pairs"]:
        if not paired_tracks(orange, blue):
            issues.append(f"E16 P005 {name} incomplete or reversed pair")
    return issues

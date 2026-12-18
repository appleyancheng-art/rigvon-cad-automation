"""One project inventory for P001, P002 and P006. No drawing or file I/O."""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace


def chandelier_control(item, fallback="控制待定"):
    if isinstance(item, dict):
        explicit = str(item.get("control", "")).strip().lower()
        if explicit:
            return {"actuator": "执行器开闭", "dali": "DALI", "dr": "DR开闭", "panel": "面板控"}[explicit]
        if item.get("cores") == 2:
            return "DALI"
    return fallback


ROLES = {
    "2P_VIGI": "breaker", "BREAKER_MAIN": "main",
    "KNX_PSU": "knx_psu", "HDL_KNX_PSU": "knx_psu",
    "AUX_24V": "aux24", "MEANWELL_24V": "aux24",
    "DALI_2CH": "dali", "HDL_DALI": "dali", "ABB_DALI": "dali",
    "YCZNWL_GW": "gateway", "THINKA": "gateway", "HOMEKIT": "gateway",
    "HDL_GWASC": "gateway", "HDL_485": "gateway", "RS485": "gateway",
    "HUIFENG_K19": "gateway", "ZHONGHONG_VRF": "gateway",
    "DR_RELAY": "dr", "ACTUATOR_12": "actuator", "WAREMA": "actuator",
}
INTERNAL = {"knx_psu", "aux24", "dali", "gateway", "actuator", "other"}


@dataclass(frozen=True)
class Module:
    ident: str
    block: str
    role: str
    label: str
    row: int


@dataclass(frozen=True)
class System:
    inventory: tuple[Module, ...]
    slots: tuple[Module, ...]
    dual: bool
    dr: int
    control: str
    ceiling: int
    rgbw: int
    wood: int
    rooms: tuple[str, ...]
    warnings: tuple[str, ...]

    def taps(self, xs, half_width):
        """Use separate physical channels only when backed by inventory."""
        channels = [x for x, item in zip(xs, self.slots) if item.role == "dali"]
        if len(channels) == 1 and self.dual:
            delta = min(380.0, round(half_width * .55, 1))
            return channels[0] - delta, channels[0] + delta
        return tuple((channels + [None, None])[:2])

    def all_dali_taps(self, xs, half_width):
        """Return ALL physical DALI bus X coordinates for multi-floor/villa schematics (1..8 channels)."""
        channels = [x for x, item in zip(xs, self.slots) if item.role == "dali"]
        if len(channels) == 1 and self.dual:
            delta = min(380.0, round(half_width * .55, 1))
            return [channels[0] - delta, channels[0] + delta]
        return channels


def legacy_role(label):
    value = label.upper()
    for role, terms in (
        ("dali", ("DALI",)), ("aux24", ("辅助电源", "24V", "HDR-")),
        ("gateway", ("网关", "YCZNWL", "THINKA", "HOMEKIT", "K19", "中虹", "GWASC", "485")),
        ("knx_psu", ("KNX总线电源", "KNX 总线电源", "KNX电源", "KNX 电源", "KNX PSU", "P960")),
        ("actuator", ("执行器", "WAREMA")),
    ):
        if any(term in value for term in terms):
            return role
    return "other"


def resolve_slots(modules, labels, warnings):
    """IDs are authoritative. Legacy strings may match only one remaining role."""
    available = {m.ident: m for m in modules if m.role in INTERNAL}
    if labels is None:
        return list(available.values())
    slots = []
    for i, text in enumerate(labels):
        if text in available:
            slots.append(available.pop(text))
            continue
        if any(m.ident == text for m in modules):
            raise ValueError(f"[D05] system_diagram.cabinet_modules_p002[{i}] 重复或非柜内端口")
        if not modules:
            slots.append(Module(f"legacy-{i}", "", legacy_role(text), text, 0))
            continue
        matches = [m for m in available.values() if m.label == text]
        if not matches:
            role = legacy_role(text)
            matches = [m for m in available.values() if m.role == role and role != "other"]
            if len(matches) > 1:
                # Distinguish common gateway families before considering ambiguity.
                tags = ("THINKA", "HOMEKIT", "YCZNWL", "GWASC", "K19", "ABB", "HDL", "中虹", "485")
                def matches_family(m):
                    tokens = (m.block + " " + m.label).upper()
                    return any(t in text.upper() and t in tokens for t in tags)
                matches = [m for m in matches if matches_family(m)]
        if len(matches) != 1:
            warnings.append(f"D05 cabinet_modules_p002[{i}] 无法唯一对应机柜，按 P001 实际模块显示，请改用模块 id")
            continue
        chosen = available.pop(matches[0].ident)
        slots.append(replace(chosen, label=text))
    if available:
        warnings.append("D05 P002 清单未覆盖全部柜内模块，已按 P001 补齐")
    return slots + list(available.values())


def resolve_system(raw):
    cab, cfg = raw.get("cabinet", {}), raw.get("system_diagram", {})
    warnings, inventory = [], []
    fields = ("row1", "row2", "row3", "row4")
    if any(cab.get(key) for key in fields):
        if cab.get("modules"):
            raise ValueError("[D05] cabinet.modules 与分排清单不能同时非空")
    else:
        fields = ("modules",)
    ids = set()
    for row, field in enumerate(fields):
        for i, mod in enumerate(cab.get(field, [])):
            key = mod.get("id", f"{field}[{i}]")
            if not isinstance(key, str) or not key.strip() or key in ids:
                raise ValueError(f"[D05] cabinet.{field}[{i}].id 必须非空且唯一")
            ids.add(key)
            block = mod["block"]
            role = ROLES.get(block.removeprefix("SCX_MOD_"), "other")
            inventory.append(Module(key, block, role, mod["label"], row))
    slots = resolve_slots(inventory, cfg.get("cabinet_modules_p002"), warnings)
    if any(m.role == "other" for m in slots):
        warnings.append("D05 未知模块角色，仅显示名称，未自动接线")
    dali = [m for m in slots if m.role == "dali"]
    if len(dali) > 2 and not raw.get("floors"):
        warnings.append("D05 DALI 模块多于两台，仅前两台分配总线，需核对分组")
    default_dual = len(dali) == 1 and dali[0].block in {"SCX_MOD_DALI_2CH", "SCX_MOD_ABB_DALI"}
    dual = cfg.get("dual_ch_single_dali_module", default_dual)
    if dual and len(dali) != 1:
        warnings.append("D05 双通道模式需要唯一 DALI 模块，请核对")
    if sum(m.role == "knx_psu" for m in slots) > 1 or sum(m.role == "aux24" for m in slots) > 1:
        warnings.append("D05 多个同类电源，未自动并联，需明确各模块供电关系")
    strips = raw.get("leds_ceiling", [])
    rgb = [s for s in strips if int(s.get("cores", 3)) == 5]
    rooms = tuple(dict.fromkeys(s["room"].strip() for s in rgb if isinstance(s.get("room"), str)
                                and s["room"].strip()))
    ceiling = int(cfg.get("ceiling_led_drivers", len(strips)-len(rgb)))
    rgbw = int(cfg.get("rgbw_led_drivers", len(rgb)))
    wood = int(cfg.get("wood_led_drivers", len(raw.get("leds_wood", []))))
    dr_bom = sum(m.role == "dr" for m in inventory)
    dr = int(cfg.get("dr_relay_count", dr_bom))
    if dr_bom and dr != dr_bom:
        warnings.append("D04 DR 数量和 P001 不一致，请核对")
    if rgbw and not rgb:
        warnings.append("D04 已配置 RGBW 驱动，P006 尚无五芯灯带点位，请核对")
    if rgb and not rgbw:
        raise ValueError("[D04] system_diagram.rgbw_led_drivers=0 与 P006 五芯灯带冲突")
    control = "DR开闭" if dr else ("面板控" if "dr_relay_count" in cfg else "控制待定")
    if any(chandelier_control(c, control) == "控制待定" for c in raw.get("chandeliers", [])):
        warnings.append("D03 吊灯未指定控制方式，未推定 DR 或面板")
    return System(tuple(inventory), tuple(slots), dual, dr, control, ceiling, rgbw, wood, rooms, tuple(warnings))


DIN_SCALE = 21.083916
RAIL_Y = (12328.4, 8741.4, 5154.4)
DIN_SCALE_4ROW = 17.6
RAIL_Y_4 = (14180.8, 10854.4, 7528.0, 4201.6)


def cabinet_rows(cab: dict) -> int:
    """Infer 3-row (Q-72/54) vs 4-row (Q-96) DIN cabinet from cabinet spec."""
    explicit = cab.get("rows")
    if explicit is not None:
        r = explicit
        if type(r) is not int or r not in (3, 4):
            raise ValueError(f"[D02] cabinet.rows={r} 不支持，请使用 3 或 4 排")
        if r == 3 and cab.get("row4"):
            raise ValueError("[D02] cabinet.rows=3 与非空 row4 冲突")
        return r
    if cab.get("row4"):
        return 4
    return 3


def cabinet_scale(block, meta, rows: int = 3):
    # The main switch was drawn at system-sheet scale, not at DIN millimetre scale.
    din = DIN_SCALE_4ROW if rows == 4 else DIN_SCALE
    if block == "SCX_MOD_BREAKER_MAIN":
        return float(meta[block].get("p001_sx", 1.0)) * (din / DIN_SCALE)
    if rows == 4:
        return din
    return float(meta[block].get("p001_sx", DIN_SCALE))


def cabinet_layout(inventory, meta, rows: int = 3):
    """Use the same measured widths, row gaps and label frames for preflight and P001.

    Supports both 3-row (54/72-pos, default) and 4-row (Matech Q-96 96-pos) DIN cabinets.
    """
    import math
    if rows == 4:
        rails = RAIL_Y_4
        left, right = 8380.0, 16890.0
        gap_x = 40.0
        lbl_h = 104.0
        lbl_line_h = 142.0
        lbl_drop = 155.0
    else:
        rails = RAIL_Y
        left, right = 8050., 17200.
        gap_x = 45.0
        lbl_h = 112.0
        lbl_line_h = 155.0
        lbl_drop = 180.0
    cursor = [left] * len(rails)
    placements = []
    for start in range(len(rails)):
        row = start
        for m in inventory:
            if m.row != start:
                continue
            scale = cabinet_scale(m.block, meta, rows=rows)
            width = float(meta[m.block]["width"]) * scale
            height = float(meta[m.block]["height"]) * scale
            while row < len(cursor) and cursor[row] + width > right:
                row += 1
            if row == len(cursor):
                raise ValueError(f"D02: module {m.ident} exceeds the last DIN rail")
            x, y = cursor[row] + width / 2, rails[row]
            label_y = y - height / 2 - lbl_drop
            # Estimate wrapping using full-width and narrow characters, then set MTEXT width.
            lines = sum(max(1, math.ceil(sum(.6 if c.isascii() else 1. for c in line) * lbl_h / width))
                        for line in m.label.replace("\\P", "\n").split("\n"))
            if label_y - lines * lbl_line_h < y - (rails[0] - rails[1]) + height / 2:
                raise ValueError(f"D02: label of {m.ident} exceeds the rail, shorten or split it")
            placements.append((m, x, y, width, label_y))
            cursor[row] += width + gap_x
    if Counter(p[0].ident for p in placements) != Counter(m.ident for m in inventory):
        raise ValueError("D02: P001 placed modules differ from inventory")
    return placements


def hatch_label(hatches):
    ids = list(hatches)
    if len(ids) > 1 and ids == [f"K{i+1}" for i in range(len(ids))]:
        return f"K1-K{len(ids)}"
    return "、".join(ids)

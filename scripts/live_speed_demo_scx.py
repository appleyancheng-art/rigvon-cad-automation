"""Live high-speed showcase: draw the complete 10-sheet 《锦江府KNX智能施工图》 (沈晨笑标准版 v2.0)
fresh from scratch on a 100% blank canvas directly inside AutoCAD 2026 for Mac,
live-tracking sheet-by-sheet P000 -> P009 -> full panorama, with exact wall-clock timing!
"""
from __future__ import annotations

import json
import math
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from build_jinjiangfu_scx import (  # noqa: E402
    BASE_PLACEMENTS,
    COVER_DATE,
    DATA_JSON,
    DESIGNER,
    DRAW_DATE,
    OUT_DWG as READY_LIB_DWG,
    PHONE,
    PROJECT_NAME,
    REVIEWER,
    clean_mtext_plain,
    close_if_open,
    map_wire_layer,
    near_pt,
)
from cad_engine import RigvonCadSession  # noqa: E402
from scx_builder import SHEET_H, SHEET_PITCH_X, SHEET_W, ScxDrawingBuilder  # noqa: E402
import server  # noqa: E402

DEMO_WORK_DWG = ROOT / "outputs" / "_scx_speed_demo.dwg"
DEMO_FINAL_DWG = ROOT / "outputs" / "锦江府KNX施工图_极速实景重绘版.dwg"
STAGE_LSP = Path.home() / ".acmcp" / "stages" / "scx_speed_demo_draw.lsp"


def build_sheet_forms(data: dict) -> list[tuple[str, float, list[str]]]:
    """Generate pure AutoLISP entmake forms grouped by sheet P000..P009."""
    sess = RigvonCadSession(work_name="_dummy_mem.dwg", keep_focus=True)
    b = ScxDrawingBuilder(sess)
    pages: list[tuple[str, float, list[str]]] = []

    def snap(name: str, ox: float) -> None:
        pages.append((name, ox, list(sess._forms)))
        sess._forms.clear()

    # P000 Cover
    b.draw_cover_sheet(0.0, 0.0, PROJECT_NAME, DESIGNER, REVIEWER, COVER_DATE, PHONE)
    snap("P000", 0.0)

    # P001 KNX模块排布图
    ox1 = 1 * SHEET_PITCH_X
    b.draw_sheet_frame(ox1, 0.0, PROJECT_NAME, "KNX模块排布图", "P001", DRAW_DATE, DESIGNER, REVIEWER)
    b.place_block("SCX_CABINET_3ROW", ox1 + 12632.4, 9173.0, sx=21.083916, layer="SCX-设备-智能点位")
    for ins in data["P001"]["inserts"]:
        b.place_block(ins["scx"], ox1 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位")
    p1_mod_labels = {
        "SCX_MOD_2P_VIGI": "单片漏保",
        "SCX_MOD_AUX_24V": "24V电源",
        "SCX_MOD_KNX_PSU": "KNX总线电源",
        "SCX_MOD_DALI_2CH": "两通道DALI网关",
        "SCX_MOD_HOMEKIT": "Apple HomeKit网关",
        "SCX_MOD_WAREMA": "窗帘控制盒",
        "SCX_MOD_ACTUATOR_12": "12路开闭执行器",
    }
    for ins in data["P001"]["inserts"]:
        lbl = p1_mod_labels.get(ins["scx"])
        if lbl:
            b.add_mtext("SCX-图例与文字", ox1 + ins["x"], ins["y"] - 1180.0, lbl, height=118.0, width=0.0, attach=2, color=1, font="Arial Unicode MS", bold=True)
    snap("P001", ox1)

    # P002 KNX设备系统图
    ox2 = 2 * SHEET_PITCH_X
    b.draw_sheet_frame(ox2, 0.0, PROJECT_NAME, "KNX设备系统图", "P002", DRAW_DATE, DESIGNER, REVIEWER)
    p2_ir_cx, p2_ir_cy = 22322.0, 6432.0
    for ins in data["P002"]["inserts"]:
        col_ov = ins["color"] if ins["color"] not in (256, 0) else None
        b.place_block(ins["scx"], ox2 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=col_ov)
    b.place_block("SCX_IR_EMITTER", ox2 + p2_ir_cx, p2_ir_cy, sx=1.0, layer="SCX-设备-智能点位")
    for ln in data["P002"]["lines"]:
        if near_pt(0.5 * (ln["x1"] + ln["x2"]), 0.5 * (ln["y1"] + ln["y2"]), p2_ir_cx, p2_ir_cy, 290.0):
            continue
        col = ln["color"]
        if col in (0, 256):
            col = {"YJ24地坪（地台）": 1, "电线线路": 7, "A-土建墙（含管井、立管）": 6, "20-立面内尺寸标注": 8}.get(ln["layer"], 7)
        b.add_line("SCX-图例与文字", ox2 + ln["x1"], ln["y1"], ox2 + ln["x2"], ln["y2"], color=col, ltype="Continuous")
    for pl in data["P002"]["polys"]:
        cx = sum(p[0] for p in pl["pts"]) / len(pl["pts"])
        cy = sum(p[1] for p in pl["pts"]) / len(pl["pts"])
        if near_pt(cx, cy, p2_ir_cx, p2_ir_cy, 290.0):
            continue
        b.add_lwpoly("SCX-图例与文字", [(ox2 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=7 if pl["color"] in (0, 256) else pl["color"], ltype="Continuous", const_width=pl["cw"])
    for ci in data["P002"]["circles"]:
        if near_pt(ci["x"], ci["y"], p2_ir_cx, p2_ir_cy, 290.0):
            continue
        b.add_circle("SCX-图例与文字", ox2 + ci["x"], ci["y"], ci["r"], color=7 if ci["color"] in (0, 256) else ci["color"])
    for ar in data["P002"]["arcs"]:
        if near_pt(ar["x"], ar["y"], p2_ir_cx, p2_ir_cy, 290.0):
            continue
        b.add_arc("SCX-图例与文字", ox2 + ar["x"], ar["y"], ar["r"], ar["a1"], ar["a2"], color=7 if ar["color"] in (0, 256) else ar["color"])
    for t in data["P002"]["texts"]:
        if t["x"] > 23500.0 or near_pt(t["x"], t["y"], p2_ir_cx, p2_ir_cy, 290.0):
            continue
        txt = clean_mtext_plain(t["raw"]).replace("单片漏报", "单片漏保").replace("Dail2*0.75", "Dali2*0.75")
        if not txt or txt == "GVS":
            continue
        tx, ty, tw, tatt = t["x"], t["y"], max(t["w"], 0.0), t["attach"]
        if "单片漏保" in txt:
            tx, ty, tw, tatt = 2225.0, 9962.0, 0.0, 2
            txt = "照明\\P单片漏保"
        elif "24V变压器" in txt:
            tw = 0.0
        elif "辅助电源" in txt:
            tx, tw, tatt = t["x"] + 0.5 * t["w"], 0.0, 2
        b.add_mtext("SCX-图例与文字", ox2 + tx, ty, txt, height=t["h"], width=tw, attach=tatt, color=7, rot=t["rot"])
    snap("P002", ox2)

    # P003 KNX设备布线图
    ox3 = 3 * SHEET_PITCH_X
    b.draw_sheet_frame(ox3, 0.0, PROJECT_NAME, "KNX设备布线图", "P003", DRAW_DATE, DESIGNER, REVIEWER)
    bn3, dx3, dy3 = BASE_PLACEMENTS["P003"]
    b.place_block(bn3, ox3 + dx3, dy3, sx=1.0, layer="SCX-底图-灰阶")
    b.draw_left_legend(
        ox3,
        0.0,
        [
            {"kind": "block", "block": "SCX_SMART_BOX", "scale": 1.16, "y": 14710.0, "label": "智能机箱（预留网线）"},
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.866, "y": 13160.0, "label": "空调检修口"},
            {"kind": "block", "block": "SCX_KNX_PANEL", "scale": 4.379, "y": 11590.0, "label": "KNX智能面板", "color": 1},
            {"kind": "block", "block": "SCX_CURTAIN_MOTOR", "scale": 2.439, "rot": math.pi / 2, "y": 9890.0, "label": "智能窗帘电机"},
            {"kind": "block", "block": "SCX_IR_EMITTER", "scale": 1.0, "y": 8220.0, "label": "红外发射器"},
            {"kind": "block", "block": "SCX_SMOKE_SENSOR", "scale": 4.453, "y": 6630.0, "label": "烟雾报警器"},
            {"kind": "block", "block": "SCX_PRESENCE_SENSOR", "scale": 1.526, "y": 5080.0, "label": "人在传感器", "color": 252},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.2, "width": 20.0, "y": 3750.0, "label": "Dali通讯线2*0.75带屏蔽"},
            {"kind": "wire", "layer": "SCX-布线-KNX通讯线", "color": 100, "ltype": "EIB", "ltscale": 0.2, "width": 20.0, "y": 2790.0, "label": "KNX通讯线2*2*0.8"},
            {"kind": "wire", "layer": "SCX-布线-两芯护套线", "color": 7, "ltype": "Continuous", "ltscale": 0.3, "width": 20.0, "y": 1878.0, "label": "两芯护套线2*0.75"},
        ],
        text_h=215.0,
    )
    p3_ir_cx, p3_ir_cy = 11567.0, 14067.0
    for ins in data["P003"]["inserts"]:
        if ins["x"] < 5500.0:
            continue
        col_ov = ins["color"] if ins["color"] not in (256, 0) else None
        b.place_block(ins["scx"], ox3 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=col_ov)
    b.place_block("SCX_IR_EMITTER", ox3 + p3_ir_cx, p3_ir_cy, sx=0.436, layer="SCX-设备-智能点位")
    for pl in data["P003"]["polys"]:
        cx = sum(p[0] for p in pl["pts"]) / len(pl["pts"])
        cy = sum(p[1] for p in pl["pts"]) / len(pl["pts"])
        if cx < 5500.0 or near_pt(cx, cy, p3_ir_cx, p3_ir_cy, 150.0):
            continue
        lt = pl["lt"] if pl["lt"] not in ("ByLayer", "ByBlock") else "Continuous"
        if lt == "CAT6_LINE":
            lt = "RVVSP2X1_5_LONG"
        col = 7 if pl["color"] in (0, 256) else pl["color"]
        b.add_lwpoly(map_wire_layer("P003", col, lt), [(ox3 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=col, ltype=lt, ltscale=pl["lts"], const_width=pl["cw"])
    for t in data["P003"]["texts"]:
        if t["x"] < 5500.0 or t["x"] > 23500.0:
            continue
        txt = clean_mtext_plain(t["raw"])
        if txt and txt != "GVS":
            b.add_mtext("SCX-图例与文字", ox3 + t["x"], t["y"], txt, height=t["h"], width=max(t["w"], 800.0), attach=t["attach"], color=1)
    snap("P003", ox3)

    # P004 照明电源布线图
    ox4 = 4 * SHEET_PITCH_X
    b.draw_sheet_frame(ox4, 0.0, PROJECT_NAME, "照明电源布线图", "P004", DRAW_DATE, DESIGNER, REVIEWER)
    bn4, dx4, dy4 = BASE_PLACEMENTS["P004"]
    b.place_block(bn4, ox4 + dx4, dy4, sx=1.0, layer="SCX-底图-灰阶")
    b.draw_left_legend(
        ox4,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.866, "y": 3840.0, "label": "空调检修口"},
            {"kind": "wire", "layer": "SCX-布线-照明电源2.5", "color": 30, "ltype": "Continuous", "ltscale": 0.3, "width": 20.0, "y": 2020.0, "label": "照明电源零火线2*2.5"},
        ],
        text_x=2280.0,
    )
    for ins in data["P004"]["inserts"]:
        if ins["x"] >= 5500.0:
            b.place_block(ins["scx"], ox4 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位")
    for pl in data["P004"]["polys"]:
        if max(p[0] for p in pl["pts"]) >= 5500.0:
            b.add_lwpoly("SCX-布线-照明电源2.5", [(ox4 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=30, ltype="Continuous", const_width=pl["cw"] if pl["cw"] > 0 else 20.0)
    for ln in data["P004"]["lines"]:
        if ln["x1"] >= 5500.0:
            col = 2 if ln["layer"] == "RC-LIGHT-天花灯具" else (7 if ln["color"] in (0, 256) else ln["color"])
            b.add_line("SCX-设备-智能点位", ox4 + ln["x1"], ln["y1"], ox4 + ln["x2"], ln["y2"], color=col)
    for ci in data["P004"]["circles"]:
        if ci["x"] >= 5500.0:
            col = 2 if ci["layer"] == "RC-LIGHT-天花灯具" else (7 if ci["color"] in (0, 256) else ci["color"])
            b.add_circle("SCX-设备-智能点位", ox4 + ci["x"], ci["y"], ci["r"], color=col)
    snap("P004", ox4)

    # P005 灯具布线图
    ox5 = 5 * SHEET_PITCH_X
    b.draw_sheet_frame(ox5, 0.0, PROJECT_NAME, "灯具布线图", "P005", DRAW_DATE, DESIGNER, REVIEWER)
    bn5, dx5, dy5 = BASE_PLACEMENTS["P005"]
    b.place_block(bn5, ox5 + dx5, dy5, sx=1.0, layer="SCX-底图-灰阶")
    b.draw_left_legend(
        ox5,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.866, "y": 4280.0, "label": "空调检修口"},
            {"kind": "wire", "layer": "SCX-布线-照明电源1.5", "color": 30, "ltype": "Continuous", "ltscale": 0.3, "width": 20.0, "y": 2460.0, "label": "照明电源零火线2*1.5"},
            {"kind": "wire", "layer": "SCX-布线-DALI通讯线", "color": 170, "ltype": "RVVSP2X1_5_LONG", "ltscale": 0.3, "width": 20.0, "y": 933.0, "label": "Dali通讯线2*0.75带屏蔽"},
        ],
        text_x=2280.0,
    )
    for ins in data["P005"]["inserts"]:
        if ins["x"] >= 5500.0:
            col_ov = 2 if ins["scx"] == "SCX_DOWNLIGHT_CROSS" else None
            b.place_block(ins["scx"], ox5 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=col_ov)
    for pl in data["P005"]["polys"]:
        if max(p[0] for p in pl["pts"]) >= 5500.0:
            lt = pl["lt"] if pl["lt"] not in ("ByLayer", "ByBlock") else "Continuous"
            col = 30 if pl["color"] == 30 else 170
            b.add_lwpoly(map_wire_layer("P005", col, lt), [(ox5 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=col, ltype=lt, ltscale=pl["lts"], const_width=pl["cw"] if pl["cw"] > 0 else 20.0)
    snap("P005", ox5)

    # P006 吊顶灯带布线图
    ox6 = 6 * SHEET_PITCH_X
    b.draw_sheet_frame(ox6, 0.0, PROJECT_NAME, "吊顶灯带布线图", "P006", DRAW_DATE, DESIGNER, REVIEWER)
    bn6, dx6, dy6 = BASE_PLACEMENTS["P006"]
    b.place_block(bn6, ox6 + dx6, dy6, sx=1.0, layer="SCX-底图-灰阶")
    b.draw_left_legend(
        ox6,
        0.0,
        [
            {"kind": "block", "block": "SCX_AC_HATCH", "scale": 1.866, "y": 3840.0, "label": "空调检修口"},
            {"kind": "wire", "layer": "SCX-布线-灯带回路线", "color": 130, "ltype": "Continuous", "ltscale": 0.3, "width": 20.0, "y": 2020.0, "label": "灯带回路线2*0.75"},
        ],
        text_x=2280.0,
    )
    for ins in data["P006"]["inserts"]:
        if ins["x"] >= 5500.0:
            b.place_block(ins["scx"], ox6 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位")
    for ln in data["P006"]["lines"]:
        if max(ln["x1"], ln["x2"]) < 5500.0:
            continue
        if ln["lt"] == "LED_LINE" or ln["color"] == 1:
            b.add_line("SCX-灯带-吊顶与木作", ox6 + ln["x1"], ln["y1"], ox6 + ln["x2"], ln["y2"], color=1, ltype="LED_LINE", ltscale=1.0)
        else:
            col = 30 if ln["layer"] == "RC-FIN-天花轮廓线" else (7 if ln["color"] in (0, 256) else ln["color"])
            b.add_line("SCX-设备-智能点位", ox6 + ln["x1"], ln["y1"], ox6 + ln["x2"], ln["y2"], color=col, ltype="Continuous")
    for pl in data["P006"]["polys"]:
        if max(p[0] for p in pl["pts"]) < 5500.0:
            continue
        if pl["lt"] == "LED_LINE" or pl["color"] == 1:
            b.add_lwpoly("SCX-灯带-吊顶与木作", [(ox6 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=1, ltype="LED_LINE", ltscale=1.0, const_width=0.0)
        elif pl["color"] == 130:
            b.add_lwpoly("SCX-布线-灯带回路线", [(ox6 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=130, ltype="Continuous", const_width=pl["cw"] if pl["cw"] > 0 else 20.0)
        else:
            col = 30 if pl["layer"] == "RC-FIN-天花轮廓线" else (7 if pl["color"] in (0, 256) else pl["color"])
            b.add_lwpoly("SCX-设备-智能点位", [(ox6 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=col, ltype="Continuous", const_width=pl["cw"])
    for ci in data["P006"]["circles"]:
        if ci["x"] >= 5500.0:
            b.add_circle("SCX-设备-智能点位", ox6 + ci["x"], ci["y"], ci["r"], color=3 if ci["color"] in (0, 256) else ci["color"])
    for t in data["P006"]["texts"]:
        if 5500.0 <= t["x"] <= 23500.0:
            txt = clean_mtext_plain(t["raw"])
            if txt:
                b.add_mtext("SCX-图例与文字", ox6 + t["x"], t["y"], txt, height=t["h"], width=800.0, attach=t["attach"], color=1)
    snap("P006", ox6)

    # P007 木作灯带布线图
    ox7 = 7 * SHEET_PITCH_X
    b.draw_sheet_frame(ox7, 0.0, PROJECT_NAME, "木作灯带布线图", "P007", DRAW_DATE, DESIGNER, REVIEWER)
    bn7, dx7, dy7 = BASE_PLACEMENTS["P007"]
    b.place_block(bn7, ox7 + dx7, dy7, sx=1.0, layer="SCX-底图-灰阶")
    b.add_mtext("SCX-图例与文字", ox7 + 1300.0, 1750.0, "注：木作灯带预留220V照明电源", height=255.0, width=5500.0, attach=1, color=7)
    for ln in data["P007"]["lines"]:
        b.add_line("SCX-灯带-吊顶与木作", ox7 + ln["x1"], ln["y1"], ox7 + ln["x2"], ln["y2"], color=1, ltype="LED_LINE", ltscale=1.0)
    for t in data["P007"]["texts"]:
        if 5500.0 <= t["x"] <= 23500.0:
            txt = clean_mtext_plain(t["raw"])
            if txt:
                b.add_mtext("SCX-图例与文字", ox7 + t["x"], t["y"], txt, height=t["h"], width=800.0, attach=t["attach"], color=1)
    snap("P007", ox7)

    # P008 灯具定位图
    ox8 = 8 * SHEET_PITCH_X
    b.draw_sheet_frame(ox8, 0.0, PROJECT_NAME, "灯具定位图", "P008", DRAW_DATE, DESIGNER, REVIEWER)
    bn8, dx8, dy8 = BASE_PLACEMENTS["P008"]
    b.place_block(bn8, ox8 + dx8, dy8, sx=1.0, layer="SCX-底图-灰阶")
    for ins in data["P008"]["inserts"]:
        b.place_block(ins["scx"], ox8 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=2)
    snap("P008", ox8)

    # P009 插座布置图
    ox9 = 9 * SHEET_PITCH_X
    b.draw_sheet_frame(ox9, 0.0, PROJECT_NAME, "插座布置图", "P009", DRAW_DATE, DESIGNER, REVIEWER)
    bn9, dx9, dy9 = BASE_PLACEMENTS["P009"]
    b.place_block(bn9, ox9 + dx9, dy9, sx=1.0, layer="SCX-底图-灰阶")
    for ins in data["P009"]["inserts"]:
        b.place_block(ins["scx"], ox9 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=1)
        for at in ins.get("attrs", []):
            val = (at.get("value") or "").strip()
            if val and not (at.get("flags", 0) & 1):
                b.add_text("SCX-设备-智能点位", ox9 + at["x"], at["y"], val, height=at["h"], color=1, rot=at["rot"], width_factor=0.8)
    snap("P009", ox9)

    return pages


def main() -> None:
    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    t_total0 = time.perf_counter()

    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))
    pages = build_sheet_forms(data)
    total_forms = sum(len(forms) for _, _, forms in pages)

    # Compile ALL 10 sheets into ONE native AutoLISP script with live sheet-by-sheet visual sweep!
    # Adding brief AutoCAD _.DELAY beats so the user can clearly watch every sheet materialize live!
    watch_mode = "--watch" in sys.argv
    STAGE_LSP.parent.mkdir(parents=True, exist_ok=True)
    lsp_body = [
        '(defun _scx_speed_draw (/ _cnt)',
        '  (setvar "CMDECHO" 0)',
        '  (setvar "OSMODE" 0)',
        '  (setvar "LTSCALE" 10.0)',
        '  (setvar "CELTSCALE" 0.3)',
        '  (setq _cnt 0)',
    ]
    if watch_mode:
        # Hold 1.2s on empty canvas so user clearly sees it starting from 100% blank!
        lsp_body.append('  (command "_.DELAY" 1200)')
    for name, ox, forms in pages:
        lsp_body.append(
            f'  (command "_.ZOOM" "_W" (list {ox - 1200.0:.1f} -1200.0) (list {ox + SHEET_W + 1200.0:.1f} {SHEET_H + 1200.0:.1f}))'
        )
        if watch_mode and len(forms) > 12:
            # Draw in 3 live visual waves per sheet (Frame+Base -> Devices -> Wiring/Labels) so user watches it build!
            n = len(forms)
            cut1 = min(10, max(2, n // 4))
            cut2 = max(cut1 + 1, (n * 2) // 3)
            for fm in forms[:cut1]:
                lsp_body.append(f'  (if {fm} (setq _cnt (1+ _cnt)))')
            lsp_body.append('  (command "_.REDRAW") (command "_.DELAY" 300)')
            for fm in forms[cut1:cut2]:
                lsp_body.append(f'  (if {fm} (setq _cnt (1+ _cnt)))')
            lsp_body.append('  (command "_.REDRAW") (command "_.DELAY" 300)')
            for fm in forms[cut2:]:
                lsp_body.append(f'  (if {fm} (setq _cnt (1+ _cnt)))')
            lsp_body.append('  (command "_.REDRAW") (command "_.DELAY" 550)')
        else:
            for fm in forms:
                lsp_body.append(f'  (if {fm} (setq _cnt (1+ _cnt)))')
            lsp_body.append('  (command "_.REDRAW")')
            if watch_mode:
                lsp_body.append('  (command "_.DELAY" 700)')
    # Finish with full 10-sheet panoramic zoom!
    lsp_body.append(
        f'  (command "_.ZOOM" "_W" (list -3000.0 -3000.0) (list {9 * SHEET_PITCH_X + SHEET_W + 3000.0:.1f} {SHEET_H + 3000.0:.1f}))'
    )
    lsp_body.append('  (command "_.REGEN")')
    lsp_body.append('  _cnt)')

    src = "\n".join(lsp_body) + "\n"
    try:
        STAGE_LSP.write_bytes(src.encode("gb18030"))
    except UnicodeEncodeError:
        STAGE_LSP.write_text(src, encoding="utf-8")

    # Open a fresh blank canvas right in front of the user
    close_if_open(DEMO_WORK_DWG.name)
    DEMO_WORK_DWG.unlink(missing_ok=True)
    shutil.copy2(READY_LIB_DWG, DEMO_WORK_DWG)
    os.chmod(DEMO_WORK_DWG, 0o644)

    print("1. Opening blank canvas in AutoCAD 2026:", server.autocad_target(str(DEMO_WORK_DWG)))

    # Step A: Wipe Modelspace 100% blank so user sees an empty black canvas BEFORE drawing starts!
    wiped = server.run_lisp(
        '(setvar "CMDECHO" 0) '
        '(setq _ss (ssget "X" (quote ((410 . "Model"))))) '
        '(setq _nw (if _ss (sslength _ss) 0)) '
        '(if _ss (progn (setq _i 0) (while (< _i _nw) (entdel (ssname _ss _i)) (setq _i (1+ _i))))) '
        '(command "_.ZOOM" "_W" (list -1200.0 -1200.0) (list 28400.0 20400.0)) '
        '(command "_.REGEN") '
        '_nw',
        timeout=60,
    )
    print(f"2. Blanked canvas (removed {wiped} entities). STARTING LIVE 10-SHEET SPEED DRAW NOW!")

    # Step B: Execute ONE single native AutoLISP load + _scx_speed_draw and time it to 0.01s!
    lsp_path_s = str(STAGE_LSP).replace("\\", "/")
    t_draw0 = time.perf_counter()
    res = server.run_lisp(f'(load "{lsp_path_s}") (_scx_speed_draw)', timeout=120)
    t_draw = time.perf_counter() - t_draw0

    # Step C: Save final editable DWG
    t_save0 = time.perf_counter()
    server.autocad_file("save")
    shutil.copy2(DEMO_WORK_DWG, DEMO_FINAL_DWG)
    t_save = time.perf_counter() - t_save0
    t_total = time.perf_counter() - t_total0

    print(f"3. DONE! Created {res}/{total_forms} native CAD entities across ALL 10 SHEETS (P000-P009)!")
    print(f"   PURE CAD DRAWING TIME : {t_draw:.2f} s  ({t_draw / 10.0:.2f} s / sheet!)")
    print(f"   SAVE TIME             : {t_save:.2f} s")
    print(f"   END-TO-END TOTAL TIME : {t_total:.2f} s")
    print(f"   OUTPUT DWG            : {DEMO_FINAL_DWG} ({DEMO_FINAL_DWG.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

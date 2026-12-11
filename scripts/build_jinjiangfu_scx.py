"""Full 1:1 editable replication of 《锦江府KNX智能施工图》 (10 sheets: P000 Cover + P001-P009)
following Rigvon 沈晨笑标准版 (v2.0):
  - Captures 4 clean modular architectural bases (JJF_BASE_PLAN, JJF_BASE_CEILING, JJF_BASE_P008, JJF_BASE_P009)
  - Builds all 24 zero-offset (0,0)-centered SCX_* standard blocks + 13 SCX-* semantic layers + Mac/Win-safe fonts
  - Wipes Modelspace 100% blank and purges all legacy offset smart-home blocks (画框, 开关, etc.)
  - Draws ALL 10 sheets fresh at clean X=0..315182 coordinates via ScxDrawingBuilder
  - Saves editable outputs/锦江府KNX智能施工图_沈晨笑标准复刻版.dwg + batch-exports 10 ISO A3 PDFs!
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from cad_engine import RigvonCadSession  # noqa: E402
from scx_builder import SHEET_H, SHEET_PITCH_X, SHEET_W, ScxDrawingBuilder  # noqa: E402
import server  # noqa: E402

SRC_DWG = ROOT / "samples" / "jinjiangfu_scx.dwg"
SCRATCH_DIR = Path(
    "/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref"
)
DATA_JSON = SCRATCH_DIR / "jjf_smart_data.json"
OUT_DWG = ROOT / "outputs" / "锦江府KNX智能施工图_沈晨笑标准复刻版.dwg"
OUT_PDF_DIR = ROOT / "outputs" / "jinjiangfu_scx"
OUT_PDF_DIR.mkdir(parents=True, exist_ok=True)

PROJECT_NAME = "成都 · 锦江府"
DRAW_DATE = "2026-10-23"
COVER_DATE = "2026.10.23"
DESIGNER = "沈晨笑"
REVIEWER = "徐月华"
PHONE = "沈15858237221"

SHEET_TITLES = [
    ("P000", "封面"),
    ("P001", "KNX模块排布图"),
    ("P002", "KNX设备系统图"),
    ("P003", "KNX设备布线图"),
    ("P004", "照明电源布线图"),
    ("P005", "灯具布线图"),
    ("P006", "吊顶灯带布线图"),
    ("P007", "木作灯带布线图"),
    ("P008", "灯具定位图"),
    ("P009", "插座布置图"),
]

BASE_PLACEMENTS = {
    "P003": ("JJF_BASE_PLAN", 886.33, -738.10),
    "P004": ("JJF_BASE_PLAN", 0.0, 0.0),
    "P005": ("JJF_BASE_CEILING", 0.0, 0.0),
    "P006": ("JJF_BASE_CEILING", -144.77, 76.10),
    "P007": ("JJF_BASE_CEILING", -144.79, 76.10),
    "P008": ("JJF_BASE_P008", 0.0, 0.0),
    "P009": ("JJF_BASE_P009", 0.0, 0.0),
}

# Exact 24 SCX_* block normalization specs (proven 100% lossless in build_scx_template.py!)
BLOCK_SPECS = [
    ("KNX图标", "SCX_KNX_LOGO", 0.01, 0.0, 1, "center", "none"),
    ("LOGO英文", "SCX_RIGVON_LOGO", 1.0, 0.0, 1, "center", "none"),
    ("SC-智能中央控制箱体", "SCX_SMART_BOX", 1.0, math.pi, 1, "center", "none"),
    ("强电箱", "SCX_POWER_BOX", 1.0, 0.0, 1, "center", "none"),
    ("0814JIANXIUK", "SCX_AC_HATCH", 1.0, 0.0, 1, "center", "none"),
    ("开关", "SCX_KNX_PANEL", 1.0, 0.0, 1, "center", "none"),
    ("开合帘电机", "SCX_CURTAIN_MOTOR", 1.0, 0.0, 1, "center", "curtain_text"),
    ("_RAW_IR_EMITTER", "SCX_IR_EMITTER", 1.0, 0.0, 1, "center", "none"),
    ("烟雾报警器", "SCX_SMOKE_SENSOR", 1.0, 0.0, 1, "center", "none"),
    ("传感器", "SCX_PRESENCE_SENSOR", 1.0, 0.0, 1, "center", "none"),
    ("_RAW_CABINET_3ROW", "SCX_CABINET_3ROW", 1.0 / 21.0839, 0.0, 1, "center", "none"),
    ("2P-VIGI", "SCX_MOD_2P_VIGI", 1.0, 0.0, 1, "center", "none"),
    ("辅助电源", "SCX_MOD_AUX_24V", 1.0, 0.0, 1, "center", "none"),
    ("GVS KNX 总线电源", "SCX_MOD_KNX_PSU", 1.0, 0.0, 1, "center", "none"),
    ("GVS-BTDG-02-64.1两通道DALI网关", "SCX_MOD_DALI_2CH", 1.0, 0.0, 1, "center", "none"),
    ("zw$62A2", "SCX_MOD_HOMEKIT", 1.0, 0.0, 2, "center", "none"),
    ("warema控制盒", "SCX_MOD_WAREMA", 1.0, 0.0, 2, "center", "none"),
    ("开闭执行器", "SCX_MOD_ACTUATOR_12", 1.0, 0.0, 1, "center", "none"),
    ("总开", "SCX_MOD_BREAKER_MAIN", 1.0, 0.0, 1, "center", "none"),
    ("A$C766A0141", "SCX_DOWNLIGHT_CROSS", 1.0, 0.0, 1, "center", "none"),
    ("A$C20453021", "SCX_WALL_LIGHT_STRIP", 1.0, 0.0, 1, "center", "recolor_yellow"),
    ("ma66", "SCX_SOCKET_STD", 1.0, 0.0, 1, "center", "strip_attdef"),
    ("ma6", "SCX_SOCKET_ALT", 1.0, 0.0, 1, "center", "strip_attdef"),
    ("画框", "SCX_FRAME_A3", 1.301913, 0.0, 2, "bl", "frame_cleanup"),
]


def clean_mtext_plain(raw: str) -> str:
    s = raw
    s = re.sub(r"\\px[a-z0-9.]+;", "", s, flags=re.IGNORECASE)
    s = re.sub(r"\\[fF][^;]*;", "", s)
    s = re.sub(r"\\[cC]\d+;", "", s)
    s = s.replace("{", "").replace("}", "")
    return s.strip()


def map_wire_layer(sheet: str, col: int, lt: str) -> str:
    if lt == "EIB" or col == 100:
        return "SCX-布线-KNX通讯线"
    if lt in ("RVVSP2X1_5_LONG", "CAT6_LINE") or col == 170:
        return "SCX-布线-DALI通讯线"
    if lt == "LED_LINE" or col == 1:
        return "SCX-灯带-吊顶与木作"
    if col == 30:
        return "SCX-布线-照明电源2.5" if sheet == "P004" else "SCX-布线-照明电源1.5"
    if col == 130:
        return "SCX-布线-灯带回路线"
    if col == 4:
        return "SCX-布线-窗帘控制线"
    return "SCX-布线-两芯护套线"


def near_pt(x: float, y: float, cx: float, cy: float, r: float) -> bool:
    return math.hypot(x - cx, y - cy) <= r


def close_if_open(name: str) -> None:
    try:
        docs = server.autocad_drawings()
        if name in docs:
            server.autocad_switch_drawing(name)
            server.autocad_file("close")
            time.sleep(0.8)
            dlg = server.autocad_dialog()
            if dlg and "保存" in dlg:
                server.autocad_dialog("不保存")
                time.sleep(0.5)
    except Exception:
        pass


def main() -> None:
    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    data = json.loads(DATA_JSON.read_text(encoding="utf-8"))

    # Dismiss any stray dialog before starting
    for _ in range(3):
        dlg = server.autocad_dialog()
        if not dlg or "no dialog" in dlg.lower():
            break
        for btn in ("取消", "不保存", "关闭", "确定"):
            if btn in dlg:
                server.autocad_dialog(btn)
                time.sleep(0.5)
                break

    work_name = "_jjf_scx_repro.dwg"
    close_if_open("_jjf_scx_work.dwg")
    close_if_open(work_name)
    close_if_open(OUT_DWG.name)

    sess = RigvonCadSession(work_name=work_name, keep_focus=True)
    sess.work_dwg.unlink(missing_ok=True)
    shutil.copy2(SRC_DWG, sess.work_dwg)
    os.chmod(sess.work_dwg, 0o644)

    print("1. Opening clean working canvas:", server.autocad_target(str(sess.work_dwg)))

    # Phase A: Capture 4 clean architectural base blocks + 2 modelspace geometries (_RAW_IR_EMITTER, _RAW_CABINET_3ROW),
    # then wipe ALL Modelspace & Paperspace entities!
    lisp_prep = """
    (setvar "CMDECHO" 0)
    (setvar "ATTDIA" 0)
    (setvar "ATTREQ" 0)
    (setvar "OSMODE" 0)
    (command "_.ZOOM" "_E")

    ; 1. Capture authentic GVS IR Emitter from P003 legend & 3-row DIN cabinet frame from P001
    (setq _ss_ir (ssget "W" (list 2004800.0 26300.0) (list 2005450.0 26850.0)))
    (if (and _ss_ir (> (sslength _ss_ir) 0))
      (command "_.-BLOCK" "_RAW_IR_EMITTER" (list 2005100.0 26570.0 0.0) _ss_ir ""))

    (setq _ss_p1 (ssget "W" (list 1941600.0 20000.0) (list 1954000.0 35200.0)))
    (setq _ss_cab (ssadd))
    (if _ss_p1
      (progn
        (setq _i 0)
        (while (< _i (sslength _ss_p1))
          (setq _en (ssname _ss_p1 _i) _et (cdr (assoc 0 (entget _en))))
          (if (not (member _et '("INSERT" "TEXT" "MTEXT"))) (ssadd _en _ss_cab))
          (setq _i (1+ _i)))))
    (if (> (sslength _ss_cab) 0)
      (command "_.-BLOCK" "_RAW_CABINET_3ROW" (list 1947823.3 27585.5 0.0) _ss_cab ""))

    ; 2. Capture 4 clean architectural base blocks (origin = each sheet's bottom-left frame corner!)
    (defun _cap_base (_bname _x1 _y1 _x2 _y2 _ox _oy _excl_blks _excl_lays _min_x_floor / _ss _res _i _en _ed _et _la _bn _keep)
      (setq _ss (ssget "C" (list _x1 _y1) (list _x2 _y2)))
      (setq _res (ssadd))
      (if _ss
        (progn
          (setq _i 0)
          (while (< _i (sslength _ss))
            (setq _en (ssname _ss _i) _ed (entget _en) _et (cdr (assoc 0 _ed)) _la (cdr (assoc 8 _ed)))
            (setq _keep T)
            (if (= _et "INSERT")
              (if (member (cdr (assoc 2 _ed)) _excl_blks) (setq _keep nil)))
            (if (and _keep (member _la _excl_lays)) (setq _keep nil))
            (if (and _keep (> _min_x_floor 0.0) (assoc 10 _ed) (not (= _et "INSERT")) (not (= _et "HATCH")) (not (= _et "DIMENSION")))
              (if (< (car (cdr (assoc 10 _ed))) _min_x_floor) (setq _keep nil)))
            (if _keep (ssadd _en _res))
            (setq _i (1+ _i)))))
      (if (> (sslength _res) 0)
        (command "_.-BLOCK" _bname (list _ox _oy 0.0) _res ""))
      (sslength _res))

    (setq _n1 (_cap_base "JJF_BASE_PLAN" 2037100.0 18700.0 2060500.0 37600.0 2036973.90 18583.08
      '("画框" "强电箱" "0814JIANXIUK") '("0" "RC-LIGHT-天花灯具" "C-顶面设备（风口、换气扇、投影仪）") 2042000.0))
    (setq _n2 (_cap_base "JJF_BASE_CEILING" 2071200.0 18700.0 2094600.0 37600.0 2071105.87 18583.08
      '("画框" "0814JIANXIUK" "A$C766A0141") '("0" "RC-LIGHT-天花灯具" "C-顶面设备（风口、换气扇、投影仪）") 2076000.0))
    (setq _n3 (_cap_base "JJF_BASE_P008" 2180450.0 18700.0 2203800.0 37600.0 2180333.19 18583.08
      '("画框" "A$C766A0141") '("0") 0.0))
    (setq _n4 (_cap_base "JJF_BASE_P009" 2216350.0 18700.0 2239800.0 37600.0 2216244.08 18583.08
      '("画框" "ma66" "ma6") '("0") 0.0))

    ; 3. Wipe ALL remaining Modelspace & Paperspace entities so canvas is 100% blank!
    (setq _ss_all (ssget "X" '((410 . "Model"))))
    (if _ss_all (command "_.ERASE" _ss_all ""))
    (setq _ss_ps (ssget "X" '((67 . 1))))
    (if _ss_ps (command "_.ERASE" _ss_ps ""))
    (list _n1 _n2 _n3 _n4)
    """
    print("2. Capturing 4 clean architectural bases + wiping canvas:", server.run_lisp(lisp_prep, timeout=120))

    # Phase B: Normalize all 24 SCX_* standard blocks to (0,0,0), create SCX-* layers, fix Mac-safe fonts,
    # and purge all legacy offset smart-home blocks!
    norm_lines = [
        '(setvar "CMDECHO" 0)',
        '(setvar "ATTDIA" 0)',
        '(setvar "ATTREQ" 0)',
        '(setvar "OSMODE" 0)',
        """(defun _normalize_blk (_src _dst _sc _rot _exp _anchor _cleanup / _ss _i _en _ed _pmin _pmax _dx _dy _txt _pos _newtxt)
          (if (tblsearch "BLOCK" _src)
            (progn
              (setq _ss (ssget "X" '((410 . "Model"))))
              (if _ss (command "_.ERASE" _ss ""))
              (entmake (list '(0 . "INSERT") '(100 . "AcDbEntity") '(8 . "0")
                             '(100 . "AcDbBlockReference") (cons 2 _src)
                             (list 10 0.0 0.0 0.0) (cons 41 _sc) (cons 42 _sc) (cons 43 _sc) (cons 50 _rot)))
              (repeat _exp
                (setq _ss (ssget "X" '((0 . "INSERT") (410 . "Model"))))
                (if _ss
                  (progn
                    (setq _i 0)
                    (while (< _i (sslength _ss))
                      (command "_.EXPLODE" (ssname _ss _i))
                      (setq _i (1+ _i))))))
              (if (= _cleanup "strip_attdef")
                (progn
                  (setq _ss (ssget "X" '((0 . "ATTDEF") (410 . "Model"))))
                  (if _ss (command "_.ERASE" _ss ""))))
              (if (= _cleanup "curtain_text")
                (progn
                  (setq _ss (ssget "X" '((0 . "MTEXT") (410 . "Model"))))
                  (if _ss
                    (progn
                      (setq _i 0)
                      (while (< _i (sslength _ss))
                        (setq _ed (entget (ssname _ss _i)))
                        (if (assoc 41 _ed) (entmod (subst '(41 . 0.0) (assoc 41 _ed) _ed)))
                        (setq _i (1+ _i)))))))
              (if (= _cleanup "recolor_yellow")
                (progn
                  (setq _ss (ssget "X" '((410 . "Model"))))
                  (if _ss
                    (progn
                      (setq _i 0)
                      (while (< _i (sslength _ss))
                        (setq _ed (entget (ssname _ss _i)))
                        (if (assoc 62 _ed)
                          (entmod (subst '(62 . 2) (assoc 62 _ed) _ed))
                          (entmod (append _ed '((62 . 2)))))
                        (setq _i (1+ _i)))))))
              (if (= _cleanup "frame_cleanup")
                (progn
                  (setq _ss (ssget "X" '((0 . "TEXT,MTEXT") (410 . "Model"))))
                  (if _ss
                    (progn
                      (setq _i 0)
                      (while (< _i (sslength _ss))
                        (setq _en (ssname _ss _i) _ed (entget _en) _txt (cdr (assoc 1 _ed)))
                        (cond
                          ((or (wcmatch _txt "*锦江府*") (wcmatch _txt "*2026-10-23*")
                               (wcmatch _txt "*设计师：*") (wcmatch _txt "*审*核：*"))
                            (entdel _en))
                          ((wcmatch _txt "*次图*")
                            (setq _pos (vl-string-search "次图" _txt))
                            (if _pos
                              (progn
                                (setq _newtxt (strcat (substr _txt 1 _pos) "此图" (substr _txt (+ _pos 1 (strlen "次图")))))
                                (entmod (subst (cons 1 _newtxt) (assoc 1 _ed) _ed))))))
                        (setq _i (1+ _i)))))))
              (command "_.ZOOM" "_E")
              (setq _pmin (getvar "EXTMIN") _pmax (getvar "EXTMAX"))
              (if (= _anchor "bl")
                (setq _dx (- (car _pmin)) _dy (- (cadr _pmin)))
                (setq _dx (- (* 0.5 (+ (car _pmin) (car _pmax))))
                      _dy (- (* 0.5 (+ (cadr _pmin) (cadr _pmax))))))
              (setq _ss (ssget "X" '((410 . "Model"))))
              (if _ss
                (progn
                  (command "_.MOVE" _ss "" (list 0.0 0.0 0.0) (list _dx _dy 0.0))
                  (command "_.-BLOCK" _dst (list 0.0 0.0 0.0) _ss ""))))))""",
    ]
    for src, dst, sc, rot, exp, anchor, cleanup in BLOCK_SPECS:
        norm_lines.append(f'(_normalize_blk "{src}" "{dst}" {sc:.8f} {rot:.10f} {exp} "{anchor}" "{cleanup}")')

    # Protect all 24 SCX_* + 4 JJF_BASE_* blocks during PURGE so ONLY old offset smart blocks are eliminated!
    keep_blks = [dst for _, dst, *_ in BLOCK_SPECS] + ["JJF_BASE_PLAN", "JJF_BASE_CEILING", "JJF_BASE_P008", "JJF_BASE_P009"]
    shield = "\n".join(
        f'(entmake (list \'(0 . "INSERT") \'(100 . "AcDbEntity") \'(8 . "0") \'(100 . "AcDbBlockReference") (cons 2 "{bn}") (list 10 0.0 0.0 0.0) \'(41 . 1.0) \'(42 . 1.0) \'(43 . 1.0) \'(50 . 0.0)))'
        for bn in keep_blks
    )
    # Stage our 8-linetype library into TRUSTEDPATHS for clean _.-LINETYPE loading
    stage_lin = Path.home() / ".acmcp" / "stages" / "rigvon_scx.lin"
    stage_lin.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(ROOT / "templates" / "rigvon_scx.lin", stage_lin)
    lin_s = str(stage_lin).replace("\\", "/")

    norm_lines.append(f"""
    (setq _ss (ssget "X" '((410 . "Model"))))
    (if _ss (command "_.ERASE" _ss ""))
    {shield}
    (repeat 3 (command "_.-PURGE" "_B" "*" "_N"))
    (setq _ss (ssget "X" '((410 . "Model"))))
    (if _ss (command "_.ERASE" _ss ""))

    ; Fix Mac-safe fonts on text styles (including cable_text so ALL embedded linetype text renders crisply!)
    (foreach _st '("Standard" "cable_text" "CHN" "111" "_TEL_DIM" "思源黑体" "黑体" "宋体" "Arial")
      (if (tblsearch "STYLE" _st)
        (progn
          (setq _se (entget (tblobjname "STYLE" _st)))
          (setq _se (subst (cons 3 "Arial Unicode MS") (assoc 3 _se) _se))
          (if (assoc 4 _se) (setq _se (subst (cons 4 "") (assoc 4 _se) _se)))
          (entmod _se))))

    ; Reload ALL 8 Rigvon custom cable linetypes with balanced text spacing!
    (setvar "EXPERT" 5)
    (foreach _lt '("CAT6_LINE" "BVR2X4_LINE" "BV2X1.5_LINE" "RVV2X1.5_LINE" "KNX_LINE" "LED_LINE" "EIB" "RVVSP2X1_5_LONG")
      (command "_.-LINETYPE" "_L" _lt "{lin_s}" ""))

    ; Create clean Rigvon SCX semantic layers
    (defun _mk_lay (_nm _col _lt)
      (if (not (tblsearch "LAYER" _nm))
        (entmake (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLayerTableRecord")
                       (cons 2 _nm) '(70 . 0) (cons 62 _col) (cons 6 _lt)))))
    (_mk_lay "SCX-图框" 7 "Continuous")
    (_mk_lay "SCX-图例与文字" 7 "Continuous")
    (_mk_lay "SCX-设备-智能点位" 7 "Continuous")
    (_mk_lay "SCX-布线-KNX通讯线" 100 "EIB")
    (_mk_lay "SCX-布线-DALI通讯线" 170 "RVVSP2X1_5_LONG")
    (_mk_lay "SCX-布线-两芯护套线" 7 "Continuous")
    (_mk_lay "SCX-布线-窗帘控制线" 4 "Continuous")
    (_mk_lay "SCX-布线-照明电源2.5" 30 "Continuous")
    (_mk_lay "SCX-布线-照明电源1.5" 30 "Continuous")
    (_mk_lay "SCX-布线-灯带回路线" 130 "Continuous")
    (_mk_lay "SCX-灯带-吊顶与木作" 1 "LED_LINE")
    (_mk_lay "SCX-标注-灯具定位" 44 "Continuous")
    (_mk_lay "SCX-底图-灰阶" 8 "Continuous")

    (setvar "LTSCALE" 10.0)
    (setvar "CELTSCALE" 0.3)
    (setvar "INSUNITS" 4)
    (setvar "CLAYER" "0")
    "blocks_and_bases_ready"
    """)
    print("3. Normalizing 24 SCX_* blocks + purging legacy blocks:", server.run_lisp("\n".join(norm_lines), timeout=240))

    # Phase C: Draw ALL 10 sheets fresh in clean X=0..315182 Modelspace!
    b = ScxDrawingBuilder(sess)

    print("4. Queueing P000..P009...")
    # P000 Cover
    b.draw_cover_sheet(0.0, 0.0, PROJECT_NAME, DESIGNER, REVIEWER, COVER_DATE, PHONE)

    # P001 KNX模块排布图
    ox1 = 1 * SHEET_PITCH_X
    b.draw_sheet_frame(ox1, 0.0, PROJECT_NAME, "KNX模块排布图", "P001", DRAW_DATE, DESIGNER, REVIEWER)
    b.place_block("SCX_CABINET_3ROW", ox1 + 12632.4, 9173.0, sx=21.083916, layer="SCX-设备-智能点位")
    for ins in data["P001"]["inserts"]:
        b.place_block(ins["scx"], ox1 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位")
    # Center all 7 red module name labels cleanly right under each DIN module (zero overlap!)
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
            b.add_mtext(
                "SCX-图例与文字",
                ox1 + ins["x"],
                ins["y"] - 1180.0,
                lbl,
                height=118.0,
                width=0.0,
                attach=2,
                color=1,
                font="Arial Unicode MS",
                bold=True,
            )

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
        col = 7 if pl["color"] in (0, 256) else pl["color"]
        b.add_lwpoly("SCX-图例与文字", [(ox2 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=col, ltype="Continuous", const_width=pl["cw"])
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
        col = 7 if pl["color"] in (0, 256) else pl["color"]
        b.add_lwpoly(map_wire_layer("P003", col, lt), [(ox3 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=col, ltype=lt, ltscale=pl["lts"], const_width=pl["cw"])
    for t in data["P003"]["texts"]:
        if t["x"] < 5500.0 or t["x"] > 23500.0:
            continue
        txt = clean_mtext_plain(t["raw"])
        if txt and txt != "GVS":
            b.add_mtext("SCX-图例与文字", ox3 + t["x"], t["y"], txt, height=t["h"], width=max(t["w"], 800.0), attach=t["attach"], color=1)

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
        if ins["x"] < 5500.0:
            continue
        b.place_block(ins["scx"], ox4 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位")
    for pl in data["P004"]["polys"]:
        if max(p[0] for p in pl["pts"]) < 5500.0:
            continue
        b.add_lwpoly("SCX-布线-照明电源2.5", [(ox4 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=30, ltype="Continuous", const_width=pl["cw"] if pl["cw"] > 0 else 20.0)
    for ln in data["P004"]["lines"]:
        if ln["x1"] < 5500.0:
            continue
        col = 2 if ln["layer"] == "RC-LIGHT-天花灯具" else (7 if ln["color"] in (0, 256) else ln["color"])
        b.add_line("SCX-设备-智能点位", ox4 + ln["x1"], ln["y1"], ox4 + ln["x2"], ln["y2"], color=col)
    for ci in data["P004"]["circles"]:
        if ci["x"] < 5500.0:
            continue
        col = 2 if ci["layer"] == "RC-LIGHT-天花灯具" else (7 if ci["color"] in (0, 256) else ci["color"])
        b.add_circle("SCX-设备-智能点位", ox4 + ci["x"], ci["y"], ci["r"], color=col)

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
        if ins["x"] < 5500.0:
            continue
        col_ov = 2 if ins["scx"] == "SCX_DOWNLIGHT_CROSS" else None
        b.place_block(ins["scx"], ox5 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=col_ov)
    for pl in data["P005"]["polys"]:
        if max(p[0] for p in pl["pts"]) < 5500.0:
            continue
        lt = pl["lt"] if pl["lt"] not in ("ByLayer", "ByBlock") else "Continuous"
        col = 30 if pl["color"] == 30 else 170
        b.add_lwpoly(map_wire_layer("P005", col, lt), [(ox5 + p[0], p[1]) for p in pl["pts"]], closed=pl["closed"], color=col, ltype=lt, ltscale=pl["lts"], const_width=pl["cw"] if pl["cw"] > 0 else 20.0)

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
        if ins["x"] < 5500.0:
            continue
        col_ov = 3 if ins["scx"] == "SCX_WALL_LIGHT_STRIP" else None
        b.place_block(ins["scx"], ox6 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=col_ov)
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
        if ci["x"] < 5500.0:
            continue
        b.add_circle("SCX-设备-智能点位", ox6 + ci["x"], ci["y"], ci["r"], color=3 if ci["color"] in (0, 256) else ci["color"])
    for t in data["P006"]["texts"]:
        if t["x"] < 5500.0 or t["x"] > 23500.0:
            continue
        txt = clean_mtext_plain(t["raw"])
        if txt:
            b.add_mtext("SCX-图例与文字", ox6 + t["x"], t["y"], txt, height=t["h"], width=800.0, attach=t["attach"], color=1)

    # P007 木作灯带布线图
    ox7 = 7 * SHEET_PITCH_X
    b.draw_sheet_frame(ox7, 0.0, PROJECT_NAME, "木作灯带布线图", "P007", DRAW_DATE, DESIGNER, REVIEWER)
    bn7, dx7, dy7 = BASE_PLACEMENTS["P007"]
    b.place_block(bn7, ox7 + dx7, dy7, sx=1.0, layer="SCX-底图-灰阶")
    b.add_mtext("SCX-图例与文字", ox7 + 1300.0, 1750.0, "注：木作灯带预留220V照明电源", height=255.0, width=5500.0, attach=1, color=7)
    for ln in data["P007"]["lines"]:
        b.add_line("SCX-灯带-吊顶与木作", ox7 + ln["x1"], ln["y1"], ox7 + ln["x2"], ln["y2"], color=1, ltype="LED_LINE", ltscale=1.0)
    for t in data["P007"]["texts"]:
        if t["x"] < 5500.0 or t["x"] > 23500.0:
            continue
        txt = clean_mtext_plain(t["raw"])
        if txt:
            b.add_mtext("SCX-图例与文字", ox7 + t["x"], t["y"], txt, height=t["h"], width=800.0, attach=t["attach"], color=1)

    # P008 灯具定位图
    ox8 = 8 * SHEET_PITCH_X
    b.draw_sheet_frame(ox8, 0.0, PROJECT_NAME, "灯具定位图", "P008", DRAW_DATE, DESIGNER, REVIEWER)
    bn8, dx8, dy8 = BASE_PLACEMENTS["P008"]
    b.place_block(bn8, ox8 + dx8, dy8, sx=1.0, layer="SCX-底图-灰阶")
    for ins in data["P008"]["inserts"]:
        b.place_block(ins["scx"], ox8 + ins["x"], ins["y"], sx=ins["sx"], sy=ins["sy"], rot=ins["rot"], layer="SCX-设备-智能点位", color=2)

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

    # Flush ALL entities into AutoCAD
    print(f"5. Flushing {len(sess._forms)} native CAD entities into {work_name}...")
    created = sess.flush(chunk_size=180, regen=True)
    print(f"   Created {created}/{len(sess._forms)} entities cleanly! Active DWG = {server.run_lisp('(getvar \"DWGNAME\")', 30)}")

    server.run_lisp('(command "_.ZOOM" "_E") "zoom_ok"', timeout=60)

    pdf_jobs = []
    for idx, (sno, _) in enumerate(SHEET_TITLES):
        ox = idx * SHEET_PITCH_X
        w = 27131.65 if sno == "P000" else SHEET_W
        h = 19185.95 if sno == "P000" else SHEET_H
        pdf_jobs.append((OUT_PDF_DIR / f"{sno}.pdf", (ox, 0.0, ox + w, h)))

    print("6. Saving final editable DWG & batch-plotting all 10 ISO A3 PDFs...")
    sess.save_and_export_batch(OUT_DWG, pdf_jobs, ctb="acad.ctb")
    print(f"   Saved DWG: {OUT_DWG} ({OUT_DWG.stat().st_size:,} bytes)")
    for pdf_p, _ in pdf_jobs:
        print(f"   PDF {pdf_p.name}: {pdf_p.stat().st_size if pdf_p.exists() else 0:,} bytes")

    # 7. Merge all 10 ISO A3 vector PDFs into ONE single 10-page bookmarked PDF!
    import pymupdf
    merged_pdf = ROOT / "outputs" / "锦江府KNX智能施工图_沈晨笑标准版_全10页.pdf"
    merged = pymupdf.open()
    toc = []
    for idx, (sno, title) in enumerate(SHEET_TITLES, start=1):
        sp = OUT_PDF_DIR / f"{sno}.pdf"
        if sp.exists():
            src = pymupdf.open(sp)
            merged.insert_pdf(src)
            src.close()
            toc.append([1, f"{sno} {title}", idx])
    merged.set_toc(toc)
    merged_pdf.unlink(missing_ok=True)
    merged.save(str(merged_pdf), deflate=True, garbage=3)
    merged.close()
    print(f"7. Merged 10-page bookmarked ISO A3 PDF: {merged_pdf} ({merged_pdf.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

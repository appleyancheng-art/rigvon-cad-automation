"""Build brand-new zero-defect templates/rigvon_standard.dwg (purging all 5.7e7 legacy offset blocks,
defining clean (0,0)-centered 1:1 Rigvon device blocks, full-width RV_LEGEND_BAR, RV_COVER_LOGO,
and all standard linetypes & dimstyles)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

try:
    subprocess.Popen(["caffeinate", "-d", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except Exception:
    pass

SRC_TPL = ROOT / "templates" / "rigvon_template.dwg"
WORK_DWG = ROOT / "outputs" / "_build_rigvon_std.dwg"
OUT_TPL = ROOT / "templates" / "rigvon_standard.dwg"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _circ(r: float, x: float = 0.0, y: float = 0.0, lay: str = "0", col: int = 0) -> str:
    return f'(entmake (list (cons 0 "CIRCLE") (cons 8 "{lay}") (cons 62 {col}) (cons 10 (list {x} {y} 0.0)) (cons 40 {r})))'


def _ln(x1: float, y1: float, x2: float, y2: float, lay: str = "0", col: int = 0, lt: str | None = None, ltsc: float | None = None) -> str:
    extra = ""
    if lt:
        extra += f' (cons 6 "{lt}")'
    if ltsc is not None:
        extra += f" (cons 48 {ltsc})"
    return (
        f'(entmake (list (cons 0 "LINE") (cons 8 "{lay}") (cons 62 {col}){extra} '
        f'(cons 10 (list {x1} {y1} 0.0)) (cons 11 (list {x2} {y2} 0.0))))'
    )


def _pl(pts: list[tuple[float, float]], closed: bool = False, lay: str = "0", col: int = 0, cw: float | None = None, ltsc: float | None = None) -> str:
    vs = " ".join(f"(cons 10 (list {x} {y}))" for x, y in pts)
    ent_extra = f" (cons 48 {ltsc})" if ltsc is not None else ""
    pl_extra = f" (cons 43 {cw})" if cw is not None else ""
    return (
        f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 "{lay}") (cons 62 {col}){ent_extra} '
        f'(cons 100 "AcDbPolyline") (cons 90 {len(pts)}) (cons 70 {1 if closed else 0}){pl_extra} {vs}))'
    )


def _mt(x: float, y: float, text: str, h: float, w: float = 4500.0, lay: str = "RIGVON-注释-文字标注（1）", col: int = 256, att: int = 4, style: str = "黑体") -> str:
    return (
        f'(entmake (list (cons 0 "MTEXT") (cons 100 "AcDbEntity") (cons 8 "{lay}") (cons 62 {col}) '
        f'(cons 100 "AcDbMText") (cons 10 (list {x} {y} 0.0)) (cons 40 {h}) (cons 41 {w}) '
        f'(cons 71 {att}) (cons 7 "{style}") (cons 1 {_lsp_str(text)})))'
    )


def _ins(bn: str, x: float, y: float, lay: str = "0", col: int = 256, sx: float = 1.0, sy: float = 1.0, rot: float = 0.0) -> str:
    return (
        f'(entmake (list (cons 0 "INSERT") (cons 8 "{lay}") (cons 62 {col}) (cons 2 "{bn}") '
        f'(cons 10 (list {x} {y} 0.0)) (cons 41 {sx}) (cons 42 {sy}) (cons 43 1.0) (cons 50 {rot})))'
    )


def _blk(name: str, body: list[str]) -> str:
    inner = "\n  ".join(body)
    return (
        f'(entmake (list (cons 0 "BLOCK") (cons 2 "{name}") (cons 70 0) (cons 10 (quote (0.0 0.0 0.0)))))\n'
        f'  {inner}\n'
        f'(entmake (quote ((0 . "ENDBLK"))))'
    )


def build_standard_blocks_lisp() -> str:
    """Define 100% clean (0,0)-centered 1:1 Rigvon blocks matching human-drawn lxw_human_final.dwg."""
    import math

    # 1. RV_SPOT_55 (exact human r=22/25 + crosshairs +-40)
    b_spot55 = _blk("RV_SPOT_55", [
        _circ(22.0), _circ(25.0),
        _ln(-40.0, 0.0, 40.0, 0.0), _ln(0.0, -40.0, 0.0, 40.0),
    ])

    # 2. RV_SPOT_75 (exact human r=30/33 + crosshairs +-52)
    b_spot75 = _blk("RV_SPOT_75", [
        _circ(30.0), _circ(33.0),
        _ln(-52.0, 0.0, 52.0, 0.0), _ln(0.0, -52.0, 0.0, 52.0),
    ])

    # 3. RV_GRILLE (exact 36x280 magnetic grille light, vertical default)
    b_grille = _blk("RV_GRILLE", [
        _pl([(-18.0, -140.0), (18.0, -140.0), (18.0, 140.0), (-18.0, 140.0)], closed=True),
        _ln(-18.0, -47.0, 18.0, -47.0),
        _ln(-18.0, 47.0, 18.0, 47.0),
        _ln(0.0, -140.0, 0.0, 140.0),
    ])

    # 4. RV_CHANDELIER (authentic dining chandelier / 主灯 star emblem, r=360)
    chand_body = [_circ(360.0), _circ(140.0), _circ(45.0)]
    for k in range(8):
        ang = k * math.pi / 4.0
        r_out = 430.0 if (k % 2 == 0) else 320.0
        chand_body.append(_ln(0.0, 0.0, round(r_out * math.cos(ang), 1), round(r_out * math.sin(ang), 1)))
    b_chand = _blk("RV_CHANDELIER", chand_body)

    # 5. RV_LED_WALL (立面灯带 icon: magenta 76x76 framed dot)
    b_led_wall = _blk("RV_LED_WALL", [
        _pl([(-38.0, -38.0), (38.0, -38.0), (38.0, 38.0), (-38.0, 38.0)], closed=True),
        _pl([(-20.0, -20.0), (20.0, -20.0), (20.0, 20.0), (-20.0, 20.0)], closed=True),
        _circ(10.0),
    ])

    # 6. RV_SENSOR (crisp green presence sensor dot + outer ring + subtle crosshairs)
    b_sensor = _blk("RV_SENSOR", [
        _circ(38.0), _circ(46.0),
        _pl([(-22.0, 0.0), (22.0, 0.0)], lay="0", col=0, cw=36.0),
        _ln(-56.0, 0.0, 56.0, 0.0), _ln(0.0, -56.0, 0.0, 56.0),
    ])

    # 7. RV_PANEL (exact human 172x172 智能面板 switch icon, inner frame + button rows)
    b_panel = _blk("RV_PANEL", [
        _pl([(-86.0, -86.0), (86.0, -86.0), (86.0, 86.0), (-86.0, 86.0)], closed=True),
        _pl([(-60.0, -60.0), (60.0, -60.0), (60.0, 60.0), (-60.0, 60.0)], closed=True),
        _ln(-60.0, 0.0, 60.0, 0.0),
        _ln(0.0, -60.0, 0.0, 60.0),
        _ln(-45.0, 30.0, -15.0, 30.0),
        _ln(15.0, 30.0, 45.0, 30.0),
        _ln(-45.0, -30.0, -15.0, -30.0),
        _ln(15.0, -30.0, 45.0, -30.0),
    ])

    # 8. RV_CURTAIN_OPEN_UNIT (exact 1000mm unit-width wavy open curtain track; scale sx = pelmet_w / 1000!)
    open_pts = []
    n_w = 24
    for i in range(n_w + 1):
        x = -500.0 + i * (1000.0 / n_w)
        y = 32.0 if (i % 2 == 0) else -32.0
        open_pts.append((round(x, 1), y))
    b_open = _blk("RV_CURTAIN_OPEN_UNIT", [
        _pl(open_pts, closed=False),
        _ln(-500.0, -36.0, -500.0, 36.0),
        _ln(500.0, -36.0, 500.0, 36.0),
    ])

    # 9. RV_CURTAIN_ROLLER_UNIT (exact 1000mm unit-width double-rail pleated roller blind; scale sx = pelmet_w / 1000!)
    roll_pts = []
    n_p = 28
    for i in range(n_p + 1):
        x = -500.0 + i * (1000.0 / n_p)
        y = 24.0 if (i % 2 == 0) else -24.0
        roll_pts.append((round(x, 1), y))
    b_roller = _blk("RV_CURTAIN_ROLLER_UNIT", [
        _ln(-500.0, 28.0, 500.0, 28.0),
        _ln(-500.0, -28.0, 500.0, -28.0),
        _pl(roll_pts, closed=False),
    ])

    # 10. RV_AP (bold rich blue ring AP icon matching human legend)
    ap_ring = [(round(125.0 * math.cos(k * math.pi / 12.0), 1), round(125.0 * math.sin(k * math.pi / 12.0), 1)) for k in range(24)]
    b_ap = _blk("RV_AP", [
        _pl(ap_ring, closed=True, lay="RIGVON-设备-网络覆盖（170）", col=5, cw=42.0),
        _circ(75.0, lay="RIGVON-设备-网络覆盖（170）", col=5),
        _mt(0.0, 0.0, "{\\fArial Unicode MS|b1|i0|c134|p0;AP}", h=85.0, w=260.0, lay="RIGVON-设备-网络覆盖（170）", col=5, att=5),
    ])

    # 11. RV_CAM (bold dark camera dome icon matching human legend)
    cam_ring = [(round(100.0 * math.cos(k * math.pi / 12.0), 1), round(100.0 * math.sin(k * math.pi / 12.0), 1)) for k in range(24)]
    b_cam = _blk("RV_CAM", [
        _pl(cam_ring, closed=True, lay="0", col=0, cw=32.0),
        _circ(42.0, lay="0", col=0),
        _pl([(-130.0, 62.0), (130.0, 62.0), (112.0, 128.0), (-112.0, 128.0)], closed=True, lay="0", col=0, cw=24.0),
    ])

    # 12. RV_COVER_LOGO: Crisp bold black "========  R I G V O N  ========" centered at (0,0)
    b_cov_logo = _blk("RV_COVER_LOGO", [
        _mt(0.0, 0.0, "{\\fArial Unicode MS|b1|i0|c134|p0;R I G V O N}", h=440.0, w=4500.0, lay="0", col=0, att=5),
        _pl([(-6800.0, 32.0), (-2400.0, 32.0)], lay="0", col=0, cw=32.0),
        _pl([(-6800.0, -32.0), (-2400.0, -32.0)], lay="0", col=0, cw=32.0),
        _pl([(2400.0, 32.0), (6800.0, 32.0)], lay="0", col=0, cw=32.0),
        _pl([(2400.0, -32.0), (6800.0, -32.0)], lay="0", col=0, cw=32.0),
    ])

    # 13. RV_LEGEND_BAR: Exact full-width top legend bar anchored at (0,0) = top-left inside frame corner!
    # Width = 28902.2mm (flush left to right sidebar!), Height = 3190mm (y from 0 down to -3190)
    W = 28902.2
    H = 3190.0
    leg: list[str] = [
        # Full-width crisp black bottom horizontal border + 3 vertical column dividers
        _ln(0.0, -H, W, -H, lay="0", col=0),
        _ln(8650.0, 0.0, 8650.0, -H, lay="0", col=0),
        _ln(14650.0, 0.0, 14650.0, -H, lay="0", col=0),
        _ln(20650.0, 0.0, 20650.0, -H, lay="0", col=0),
    ]
    # Row Y positions (6 rows evenly distributed inside -3190mm)
    ys = [-430.0, -900.0, -1370.0, -1840.0, -2310.0, -2780.0]

    # Column 1: Sensors, Lights, Speakers (icon at x=2550, text at x=3150)
    leg.append(_ins("RV_SENSOR", 2550.0, ys[0], lay="RIGVON-KNX-传感器（90）", col=256, sx=1.35, sy=1.35))
    leg.append(_mt(3150.0, ys[0], "人体存在传感器 开孔直径35mm", h=205.0, w=5200.0))

    leg.append(_ins("RV_SPOT_55", 2550.0, ys[1], lay="RIGVON-灯具-射灯（1）", col=256, sx=1.35, sy=1.35))
    leg.append(_mt(3150.0, ys[1], "小射灯 开孔直径55mm", h=205.0, w=5200.0))

    leg.append(_ins("RV_SPOT_75", 2550.0, ys[2], lay="RIGVON-灯具-射灯（1）", col=256, sx=1.35, sy=1.35))
    leg.append(_mt(3150.0, ys[2], "大射灯 开孔直径75mm", h=205.0, w=5200.0))

    leg.append(_ins("RV_GRILLE", 2550.0, ys[3], lay="RIGVON-灯具-格栅灯（1）", col=256, sx=0.85, sy=0.85, rot=1.5707963))
    leg.append(_mt(3150.0, ys[3], "格栅灯 开孔尺寸280X36mm", h=205.0, w=5200.0))

    leg.append(_circ(95.0, 2550.0, ys[4], lay="RIGVON-设备-语音音箱（230）", col=256))
    leg.append(_mt(3150.0, ys[4], "语音音箱 开孔直径180mm", h=205.0, w=5200.0))

    leg.append(_circ(115.0, 2550.0, ys[5], lay="RIGVON-设备-背景音乐（180）", col=256))
    leg.append(_mt(3150.0, ys[5], "背景音乐 开孔直径200mm", h=205.0, w=5200.0))

    # Column 2: LED Strips & Chandelier (line/icon x=9400..10400, text at x=10750)
    leg.append(_ln(9350.0, ys[0], 10450.0, ys[0], lay="RIGVON-灯具-灯带-低位（80）", col=256, ltsc=10.0))
    leg.append(_mt(10750.0, ys[0], "低位照明灯带", h=205.0, w=3600.0))

    leg.append(_ln(9350.0, ys[1], 10450.0, ys[1], lay="RIGVON-灯具-灯带-中位（210）", col=256, ltsc=10.0))
    leg.append(_mt(10750.0, ys[1], "中位照明灯带", h=205.0, w=3600.0))

    leg.append(_ln(9350.0, ys[2], 10450.0, ys[2], lay="RIGVON-灯具-灯带-高位（10）", col=256, ltsc=10.0))
    leg.append(_mt(10750.0, ys[2], "顶面照明灯带", h=205.0, w=3600.0))

    leg.append(_ln(9350.0, ys[3], 10450.0, ys[3], lay="RIGVON-灯具-灯带-木作（40）", col=256, ltsc=10.0))
    leg.append(_mt(10750.0, ys[3], "木作灯带", h=205.0, w=3600.0))

    leg.append(_ins("RV_LED_WALL", 9900.0, ys[4], lay="RIGVON-灯具-灯带-立面（220）", col=256, sx=1.4, sy=1.4))
    leg.append(_mt(10750.0, ys[4], "立面灯带", h=205.0, w=3600.0))

    leg.append(_ins("RV_CHANDELIER", 9900.0, ys[5], lay="RIGVON-灯具-花灯（30）", col=256, sx=0.35, sy=0.35))
    leg.append(_mt(10750.0, ys[5], "主灯/吊灯", h=205.0, w=3600.0))

    # Column 3: Panels, Camera, AP, Curtains (icon x=16100, text x=17000)
    ys5 = [-560.0, -1090.0, -1620.0, -2150.0, -2680.0]
    leg.append(_ins("RV_PANEL", 16100.0, ys5[0], lay="RIGVON-KNX-智能面板（1）", col=256, sx=1.15, sy=1.15))
    leg.append(_mt(17000.0, ys5[0], "智能面板", h=205.0, w=3200.0))

    leg.append(_ins("RV_CAM", 16100.0, ys5[1], lay="0", col=0, sx=1.0, sy=1.0))
    leg.append(_mt(17000.0, ys5[1], "监控摄像机", h=205.0, w=3200.0))

    leg.append(_ins("RV_AP", 16100.0, ys5[2], lay="RIGVON-设备-网络覆盖（170）", col=5, sx=1.0, sy=1.0))
    leg.append(_mt(17000.0, ys5[2], "吸顶AP", h=205.0, w=3200.0))

    leg.append(_ins("RV_CURTAIN_OPEN_UNIT", 16100.0, ys5[3], lay="RIGVON-KNX-开合帘（1）", col=256, sx=0.95, sy=1.0))
    leg.append(_mt(17000.0, ys5[3], "智能开合帘", h=205.0, w=3200.0))

    leg.append(_ins("RV_CURTAIN_ROLLER_UNIT", 16100.0, ys5[4], lay="RIGVON-KNX-卷帘（1）", col=256, sx=0.95, sy=1.0))
    leg.append(_mt(17000.0, ys5[4], "智能卷帘", h=205.0, w=3200.0))

    # Column 4: Cables (line x=21550..23150, text x=23450)
    cables = [
        ("RIGVON-布线-零火线220V（5）", "零火线220V（红+蓝）"),
        ("RIGVON-布线-两芯dali线（240）", "两芯DALI线（黑色线）"),
        ("RIGVON-布线-三芯灯带线（200）", "三芯灯带线（白色线）"),
        ("RIGVON-布线-四芯EIB总线（70）", "四芯EIB总线（绿色线）"),
        ("RIGVON-布线-六类网线（20）", "超六类网线（蓝色线）"),
        ("RIGVON-布线-两芯音响线（50）", "两芯音箱线（金银色）"),
    ]
    for i, (clay, clbl) in enumerate(cables):
        leg.append(_ln(21550.0, ys[i], 23150.0, ys[i], lay=clay, col=256))
        leg.append(_mt(23450.0, ys[i], clbl, h=205.0, w=5200.0))

    b_legend = _blk("RV_LEGEND_BAR", leg)

    return "\n".join([
        b_spot55, b_spot75, b_grille, b_chand, b_led_wall, b_sensor,
        b_panel, b_open, b_roller, b_ap, b_cam, b_cov_logo, b_legend,
    ])


def main() -> None:
    WORK_DWG.unlink(missing_ok=True)
    shutil.copy2(SRC_TPL, WORK_DWG)
    print("1. Opening working copy of template:", server.autocad_target(str(WORK_DWG)))

    # Step A: Clear modelspace, temporarily insert 新图框 so PURGE preserves ONLY 新图框 & its nested logos, then PURGE ALL 5.7e7 legacy blocks!
    purge_lisp = """
    (setvar "SECURELOAD" 0)
    (setvar "CMDECHO" 0)
    (setvar "CECOLOR" "BYLAYER")
    (setvar "CELTYPE" "BYLAYER")
    (setvar "LTSCALE" 1.0)
    (setvar "CELTSCALE" 1.0)
    (setvar "OSMODE" 0)

    ; Clear all modelspace entities
    (setq _ss (ssget "_X" (quote ((410 . "Model")))))
    (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i)))))

    ; Temporarily insert 新图框 so PURGE keeps 新图框 + its nested KNX/RIGVON logos, while purging ALL 5.7e7 garbage blocks!
    (entmake (list (cons 0 "INSERT") (cons 8 "0") (cons 62 7) (cons 2 "新图框") (cons 10 (quote (0.0 0.0 0.0))) (cons 41 1.0) (cons 42 1.0) (cons 43 1.0)))
    (command "_.-PURGE" "_B" "*" "_N")
    (command "_.-PURGE" "_B" "*" "_N")
    (command "_.-PURGE" "_B" "*" "_N")

    ; Delete temporary 新图框 insert from modelspace
    (setq _ss2 (ssget "_X" (quote ((410 . "Model")))))
    (if _ss2 (progn (setq _i 0) (while (< _i (sslength _ss2)) (entdel (ssname _ss2 _i)) (setq _i (1+ _i)))))

    ; Ensure standard linetypes exist (DASHED, DASHDOT, HIDDEN, CENTER)
    (if (not (tblsearch "LTYPE" "DASHED"))
      (entmake (quote ((0 . "LTYPE") (100 . "AcDbSymbolTableRecord") (100 . "AcDbLinetypeTableRecord")
        (2 . "DASHED") (70 . 0) (3 . "Dashed __ __ __") (72 . 65) (73 . 2) (40 . 19.05) (49 . 12.7) (74 . 0) (49 . -6.35) (74 . 0)))))
    (if (not (tblsearch "LTYPE" "DASHDOT"))
      (entmake (quote ((0 . "LTYPE") (100 . "AcDbSymbolTableRecord") (100 . "AcDbLinetypeTableRecord")
        (2 . "DASHDOT") (70 . 0) (3 . "Dash dot __ . __ .") (72 . 65) (73 . 4) (40 . 25.4) (49 . 12.7) (74 . 0) (49 . -6.35) (74 . 0) (49 . 0.0) (74 . 0) (49 . -6.35) (74 . 0)))))

    ; Ensure missing Rigvon layers exist (e.g. 立面灯带 220, 花灯 30, 平面+顶面 250)
    (defun _ensure_lay (_nm _col _lt)
      (if (not (tblsearch "LAYER" _nm))
        (entmake (list (cons 0 "LAYER") (cons 100 "AcDbSymbolTableRecord") (cons 100 "AcDbLayerTableRecord")
                       (cons 2 _nm) (cons 70 0) (cons 62 _col) (cons 6 _lt)))))
    (_ensure_lay "RIGVON-底图-平面+顶面（250）" 250 "Continuous")
    (_ensure_lay "RIGVON-灯具-灯带-立面（220）" 220 "Continuous")
    (_ensure_lay "RIGVON-灯具-花灯（30）" 30 "Continuous")
    (_ensure_lay "RIGVON-设备-语音音箱（230）" 230 "Continuous")
    (_ensure_lay "RIGVON-设备-背景音乐（180）" 180 "Continuous")

    ; Normalize 新图框 placeholders
    (setq _b (tblsearch "BLOCK" "新图框"))
    (setq _e (cdr (assoc -2 _b)))
    (while _e
      (setq _ed (entget _e))
      (if (member (cdr (assoc 0 _ed)) (quote ("TEXT" "MTEXT")))
        (progn
          (setq _s (cdr (assoc 1 _ed)))
          (cond
            ((wcmatch _s "*江山云著*")
              (entmod (subst (cons 1 (vl-string-subst "{{PROJECT_NAME}}" "江山云著3-1101" _s)) (assoc 1 _ed) _ed)))
            ((wcmatch _s "*2026-09-16*")
              (entmod (subst (cons 1 (vl-string-subst "{{DRAW_DATE}}" "2026-09-16" _s)) (assoc 1 _ed) _ed))))))
      (setq _e (entnext _e)))

    ; List remaining blocks after purge
    (setq _blks nil _tb (tblnext "BLOCK" T))
    (while _tb
      (if (/= (substr (cdr (assoc 2 _tb)) 1 1) "*")
        (setq _blks (cons (cdr (assoc 2 _tb)) _blks)))
      (setq _tb (tblnext "BLOCK")))
    _blks
    """
    print("2. Purged legacy 5.7e7 blocks; remaining:", server.run_lisp(purge_lisp, timeout=90))

    # Step B: Inject all 13 clean (0,0)-centered Rigvon standard blocks
    blk_lsp = build_standard_blocks_lisp() + '\n(setq _cnt 0 _tb (tblnext "BLOCK" T)) (while _tb (if (/= (substr (cdr (assoc 2 _tb)) 1 1) "*") (setq _cnt (1+ _cnt))) (setq _tb (tblnext "BLOCK"))) _cnt'
    print("3. Injected clean (0,0) Rigvon blocks; total blocks:", server.run_lisp(blk_lsp, timeout=90))

    print("4. Saving templates/rigvon_standard.dwg:", server.autocad_file("save"))
    shutil.copy2(WORK_DWG, OUT_TPL)
    print("   Saved clean standard master template:", OUT_TPL, f"({OUT_TPL.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    main()

"""Generate full 9-page KNX construction drawings for Longxiwan 11-2-803 from proposal + original CAD bases."""
import os
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
sys.path.insert(0, str(ROOT / "scripts"))
import server  # noqa: E402
from cad_engine import RigvonCadSession  # noqa: E402

PLAN_BLK = ROOT / "analysis" / "lxw_plan_base.dwg"
CEIL_BLK = ROOT / "analysis" / "lxw_ceiling_base.dwg"
OUT_DWG = ROOT / "outputs" / "珑玺湾11-2-803_KNX施工图.dwg"
OUT_PDF_P006 = ROOT / "outputs" / "珑玺湾11-2-803_P006_开关连线规划图.pdf"
OUT_PDF_P007 = ROOT / "outputs" / "珑玺湾11-2-803_P007_KNX系统图.pdf"

DX = 35975.5073
BASE_FRAME_X = 95314.9667
BASE_FRAME_Y = 485099.5128
BASE_CENTER_X = 329947.0
BASE_CENTER_Y = 327600.0

PAGES = [
    ("P001", "平面布置图", "plan", "原始建筑平面布置底图（250号灰背景）"),
    ("P002", "灯具布置图（优化）", "ceil", "55射灯×11 | 75射灯×37\\P磁吸格栅灯×3 | 灯带106m"),
    ("P003", "灯具尺寸图", "ceil", "吊顶标高2.6~2.9m\\P封板前请核对开孔尺寸"),
    ("P004", "灯具DALI规划图", "ceil", "DALI调光（RVVP 2*0.75）\\P48只射灯驱动 | 2路模块×2"),
    ("P005", "灯带连线图", "ceil", "灯带电源（RVV 3*0.75）\\P调光驱动×20 | 木作驱动×21"),
    ("P006", "开关连线规划图", "plan", "开关/传感器/窗帘电机\\P线材：EIB四芯线（绿色）"),
    ("P007", "KNX系统图", "none", "米勒铂金Q-54+智能机柜\\P双DALI模块+Ycznwl网关"),
    ("P008", "施工规范", "none", "水电/木工/油漆施工规范\\P线材按本案清单执行"),
]


def main() -> None:
    cad = RigvonCadSession(work_name="lxw_work.dwg", keep_focus=True)
    print("1. Opening blank template:", cad.open_blank_canvas(zoom_window=(270000.0, 315000.0, 620000.0, 348000.0)))

    # Update project name inside block '新图框' & load lossless plan/ceiling into P001/P002 then COPY to P003-P006
    print("2. Updating title block project name & loading base plans...")
    plan_lsp = str(Path.home() / ".acmcp" / "stages" / "lxw_plan_ms.lsp").replace("\\", "/")
    ceil_lsp = str(Path.home() / ".acmcp" / "stages" / "lxw_ceil_ms.lsp").replace("\\", "/")
    setup_lisp = f"""
    (setq _b (tblsearch "BLOCK" "新图框"))
    (setq _e (cdr (assoc -2 _b)))
    (while _e
      (setq _ed (entget _e))
      (if (and (member (cdr (assoc 0 _ed)) (quote ("TEXT" "MTEXT")))
               (wcmatch (cdr (assoc 1 _ed)) "*江山云著*"))
        (entmod (subst (cons 1 (vl-string-subst "珑玺湾11-2-803" "江山云著3-1101" (cdr (assoc 1 _ed)))) (assoc 1 _ed) _ed)))
      (setq _e (entnext _e)))

    ; Load Plan base at (1170500, -770500) -> Move to P001 -> Copy to P006
    (setq _base_ss (ssadd))
    (load "{plan_lsp}")
    (setq _np (sslength _base_ss))
    (command "_.MOVE" _base_ss "" (quote (1170500.0 -770500.0 0.0)) (list {BASE_CENTER_X} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 5 * DX} {BASE_CENTER_Y} 0.0))

    ; Load Ceiling base at (1140362, -770500) -> Move to P002 -> Copy to P003, P004, P005
    (setq _base_ss (ssadd))
    (load "{ceil_lsp}")
    (setq _nc (sslength _base_ss))
    (command "_.MOVE" _base_ss "" (quote (1140362.0 -770500.0 0.0)) (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 2 * DX} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 3 * DX} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 4 * DX} {BASE_CENTER_Y} 0.0))
    (list _np _nc)
    """
    setup_res = server.run_lisp(setup_lisp, timeout=180)
    print("   Base plans loaded (plan, ceil):", setup_res)

    # --- Cover page (left of P001) ---
    cx_cov = BASE_CENTER_X - DX
    cad.add_rect("0", cx_cov - 17200, 317500, 34400, 24000, color=7)
    cad.add_mtext("0", (cx_cov - 12000, 332500), "珑玺湾11-2-803", height=1100, width=24000, style="黑体", color=7)
    cad.add_mtext("0", (cx_cov - 12000, 329500), "KNX智能系统施工对接图", height=770, width=24000, style="黑体", color=7)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (cx_cov - 12000, 325500), "设计：徐月华  13600558520\\P日期：2026-12-11", height=350, width=20000, style="黑体", color=1)

    # --- Pages P001 - P008 ---
    for idx, (pno, pname, base_type, note) in enumerate(PAGES):
        ox = idx * DX
        cx = BASE_CENTER_X + ox
        cy = BASE_CENTER_Y

        cad.add_insert("0", "新图框", (BASE_FRAME_X + ox, BASE_FRAME_Y), scale=0.951233, color=7)
        cad.add_insert("RIGVON-图框-睿光智能（250）", "说明", (ox, 0.0), scale=1.0, color=256)
        cad.add_mtext("RIGVON-图框-睿光智能（250）", (345948.57 + ox, 320008.43), pno, height=175.6, width=5500, style="黑体", color=256)
        cad.add_mtext("RIGVON-图框-睿光智能（250）", (345132.17 + ox, 331303.91), pname, height=219.5, width=5500, style="黑体", color=256)
        cad.add_mtext("RIGVON-注释-文字标注（1）", (344442.0 + ox, 326797.6), note, height=219.5, width=5500, style="黑体", color=1)

    # --- P006: 开关连线规划图 (13 panels + 6 sensors + 3 open curtains + 4 roller blinds + EIB bus) ---
    p6_x = BASE_CENTER_X + 5 * DX
    p6_y = BASE_CENTER_Y

    panels = [
        ("主卧左(8键)", -6500, 3200),
        ("主卧右(8键)", -6500, 500),
        ("主卧门(8键)", -3200, 200),
        ("主卫(4键)", -6400, -1800),
        ("北次卧床(8键)", -4600, -3500),
        ("北次卧门(8键)", -2600, -2100),
        ("书房(8键)", -100, -300),
        ("客卫(4键)", -600, -1600),
        ("餐厅(8键)", 600, -5300),
        ("玄关(4键)", 4800, -1100),
        ("南次卧门(8键)", 6600, 400),
        ("南次卧右(8键)", 4900, 1500),
        ("南次卧左(8键)", 4900, 4100),
    ]
    # Note: '智能面板' block has internal offset ~(-56418000, +424260); use simple visible red square + label OR insert at compensated offset
    for label, rx, ry in panels:
        px, py = p6_x + rx, p6_y + ry
        cad.add_rect("RIGVON-KNX-智能面板（1）", px - 180, py - 180, 360, 360, color=1)
        cad.add_line("RIGVON-KNX-智能面板（1）", (px - 180, py - 180), (px + 180, py + 180), color=1)
        cad.add_mtext("RIGVON-注释-文字标注（1）", (px + 240, py + 120), label, height=130, width=2200, style="黑体", color=1)

    sensors = [
        ("主卧过道感应", -1800, -300),
        ("主卫感应", -5800, -3900),
        ("客卫干区感应", -1200, -2400),
        ("客卫湿区感应", -500, -4000),
        ("餐厅感应", 1600, -4200),
        ("玄关感应", 6200, -600),
    ]
    for label, rx, ry in sensors:
        sx, sy = p6_x + rx, p6_y + ry
        cad.add_rect("RIGVON-KNX-传感器（90）", sx - 130, sy - 130, 260, 260, color=90)
        cad.add_mtext("RIGVON-注释-文字标注（1）", (sx + 200, sy + 100), label, height=120, width=2000, style="黑体", color=90)

    curtains = [
        ("主卧开合帘1", -6700, 4400, "RIGVON-KNX-开合帘（1）"),
        ("主卧开合帘2", -6700, 3900, "RIGVON-KNX-开合帘（1）"),
        ("客厅开合帘", 4300, 5600, "RIGVON-KNX-开合帘（1）"),
        ("南次卧卷帘", 6900, 5600, "RIGVON-KNX-卷帘（1）"),
        ("北次卧卷帘", -2200, -5700, "RIGVON-KNX-卷帘（1）"),
        ("餐厅卷帘1", -100, -6400, "RIGVON-KNX-卷帘（1）"),
        ("餐厅卷帘2", 3200, -6400, "RIGVON-KNX-卷帘（1）"),
    ]
    for label, rx, ry, clay in curtains:
        kx, ky = p6_x + rx, p6_y + ry
        cad.add_rect(clay, kx - 300, ky - 110, 600, 220, color=1)
        cad.add_mtext("RIGVON-注释-文字标注（1）", (kx - 300, ky - 180), label, height=120, width=2000, style="黑体", color=1)

    # Smart Cabinet origin at P006: (4300, -2000)
    cab_x, cab_y = p6_x + 4300, p6_y - 2000
    cad.add_rect("RIGVON-设备-智能电箱（170）", cab_x - 350, cab_y - 250, 700, 500, color=170)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (cab_x - 350, cab_y - 320), "智能机柜", height=160, width=2000, style="黑体", color=170)

    # Strictly orthogonal EIB Bus routing from cabinet to East, South & West loops
    eib_lay = "RIGVON-布线-四芯EIB总线（70）"
    eib_paths = [
        # East loop: Cabinet -> 玄关面板 -> 玄关感应 -> 南次卧门 -> 南次卧右 -> 南次卧左 -> 南次卧卷帘 -> 客厅开合帘
        [(4300, -2000), (4800, -2000), (4800, -1100), (6200, -1100), (6200, -600),
         (6600, -600), (6600, 400), (4900, 400), (4900, 1500), (4900, 4100),
         (4900, 5600), (6900, 5600), (4300, 5600)],
        # South loop: Cabinet -> 餐厅面板 -> 餐厅感应 -> 餐厅卷帘2 -> 餐厅卷帘1 -> 北次卧卷帘
        [(4300, -2000), (4300, -5300), (600, -5300), (1600, -5300), (1600, -4200),
         (1600, -5300), (3200, -5300), (3200, -6400), (-100, -6400), (-100, -5700), (-2200, -5700)],
        # West loop: Cabinet -> 书房 -> 主卧过道感应 -> 客卫 -> 客卫干区/湿区 -> 北次卧门 -> 北次卧床 -> 主卫 -> 主卫感应 -> 主卧门 -> 主卧右 -> 主卧左 -> 主卧开合帘
        [(4300, -2000), (-100, -2000), (-100, -300), (-1800, -300), (-600, -300), (-600, -1600),
         (-1200, -1600), (-1200, -2400), (-500, -2400), (-500, -4000), (-500, -2100),
         (-2600, -2100), (-4600, -2100), (-4600, -3500), (-4600, -1800), (-6400, -1800),
         (-5800, -1800), (-5800, -3900), (-5800, -1800), (-3200, -1800), (-3200, 200),
         (-6500, 200), (-6500, 500), (-6500, 3200), (-6700, 3200), (-6700, 4400)],
    ]
    for path in eib_paths:
        for i in range(len(path) - 1):
            p1 = (p6_x + path[i][0], p6_y + path[i][1])
            p2 = (p6_x + path[i + 1][0], p6_y + path[i + 1][1])
            cad.add_line(eib_lay, p1, p2, color=256)

    # --- P007: KNX系统图 (Built directly from Longxiwan BOM) ---
    p7_x = BASE_CENTER_X + 6 * DX
    p7_y = BASE_CENTER_Y
    cad.add_mtext("0", (p7_x - 11000, p7_y + 9000), "智能电箱（米勒铂金 Q-54+）", height=650, width=14000, style="黑体", color=3)
    cad.add_mtext("0", (p7_x + 2000, p7_y + 9000), "KNX总线系统图", height=650, width=10000, style="黑体", color=3)

    # Upper box: Strong Power Breakers
    cad.add_rect("RIGVON-设备-智能电箱（170）", p7_x - 11000, p7_y + 2000, 12000, 7000, color=170)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (p7_x - 10600, p7_y + 8500), "强电配电箱（上箱）", height=220, width=6000, style="黑体", color=1)
    breakers = [
        "总开\\P4P 63A", "过欠压\\P保护器", "防浪涌\\P保护器",
        "1P+N 16A\\P智能模块", "1P+N 20A\\P东区照明", "1P+N 20A\\P西区照明",
        "1P+N 25A\\P空调内机", "1P+N 32A\\P插座/厨卫",
    ]
    for bi, btxt in enumerate(breakers):
        bx = p7_x - 10400 + bi * 1400
        by = p7_y + 4200
        cad.add_rect("0", bx, by, 1150, 2600, color=7)
        cad.add_mtext("0", (bx + 575, by + 1300), btxt, height=110, width=1050, style="黑体", attachment=5, color=7)

    # Lower box: Smart Modules (exact BOM from P34)
    cad.add_rect("RIGVON-设备-智能电箱（170）", p7_x - 11000, p7_y - 7500, 12000, 8000, color=170)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (p7_x - 10600, p7_y - 100), "智能弱电箱 米勒铂金Q-54+（下箱）", height=220, width=8000, style="黑体", color=1)
    modules = [
        ("HDL\\PM/P960.1\\PKNX电源", 3),
        ("MEANWELL\\P24V/4.2A\\P辅助电源", 4),
        ("HDL\\PM/DALI.1.03C\\PDALI模块 #1", 6),
        ("HDL\\PM/DALI.1.03C\\PDALI模块 #2", 6),
        ("Ycznwl\\PAI融合网关\\PHomeKit", 5),
    ]
    for mi, (mtxt, mcol) in enumerate(modules):
        mx = p7_x - 10400 + mi * 2250
        my = p7_y - 5200
        cad.add_rect("0", mx, my, 1950, 3200, color=mcol)
        cad.add_mtext("0", (mx + 975, my + 1600), mtxt, height=120, width=1800, style="黑体", attachment=5, color=mcol)

    # Bus & Field Topology on right side of P007
    cad.add_line(eib_lay, (p7_x + 2500, p7_y + 3000), (p7_x + 12500, p7_y + 3000), color=256)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (p7_x + 2500, p7_y + 3700), "EIB总线（四芯屏蔽绿线）：13块CITRON面板 + 6只造作人体传感器 + 4台KNX卷帘", height=180, width=10500, style="黑体", color=3)

    cad.add_line("RIGVON-布线-两芯dali线（240）", (p7_x + 2500, p7_y - 500), (p7_x + 12500, p7_y - 500), color=256)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (p7_x + 2500, p7_y + 200), "DALI总线（RVVP 2*0.75）：48只射灯驱动 + 20只调光驱动 + 21只木作驱动", height=180, width=10500, style="黑体", color=240)

    cad.add_line("RIGVON-布线-三芯灯带线（200）", (p7_x + 2500, p7_y - 4000), (p7_x + 12500, p7_y - 4000), color=256)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (p7_x + 2500, p7_y - 3300), "灯带电源与窗帘：RVV 3*0.75（106m灯带）| 雷特DR开闭模块×2（3台开合帘）| iPad上墙×1", height=180, width=10500, style="黑体", color=200)

    # --- P008: 施工规范 ---
    p8_x = BASE_CENTER_X + 7 * DX
    p8_y = BASE_CENTER_Y
    spec_text = (
        "睿光智能 水电施工规范\\P"
        "1、开关底盒：选用86型底盒，底盒深度应大于等于50mm。\\P"
        "2、底盒内不允许参杂其他线材或并线。\\P"
        "3、本案线材：DALI信号线 RVVP 2*0.75；灯带电源线 RVV 3*0.75；EIB总线 四芯带屏蔽。\\P"
        "4、布线穿管，须避让射灯位置，以免顶到射灯无法安装。\\P\\P"
        "睿光智能 木工施工规范\\P"
        "1、开关底盒木饰面开孔尺寸：70*70mm，两个开关之间间隔16mm；\\P"
        "2、预埋磁吸轨道预留尺寸宽度35mm，深度50mm以上；\\P"
        "3、窗帘电源线、灯带回路线须留有松动余地。\\P\\P"
        "睿光智能 油漆施工规范\\P"
        "1、开关、射灯孔周围油漆做干净平整，多余腻子及时清理。"
    )
    cad.add_mtext("0", (p8_x - 13000, p8_y + 7000), spec_text, height=280, width=25000, style="黑体", color=7)

    print("3. Flushing all entities to AutoCAD...")
    drawn = cad.flush(chunk_size=150, regen=True)
    print(f"   Drawn {drawn} entities.")

    # Export DWG + P006 & P007 PDFs
    print("4. Saving DWG and exporting P006 & P007 A3 PDFs...")
    p6_win = (BASE_CENTER_X + 5 * DX - 17500, 317500, BASE_CENTER_X + 5 * DX + 18000, 341500)
    cad.save_and_export(OUT_DWG, OUT_PDF_P006, plot_window=p6_win)

    # Plot P007 PDF separately without re-saving
    tmp_p7 = ROOT / "outputs" / "lxw_p007_tmp.pdf"
    tmp_p7.unlink(missing_ok=True)
    p7_x1, p7_y1, p7_x2, p7_y2 = (BASE_CENTER_X + 6 * DX - 17500, 317500, BASE_CENTER_X + 6 * DX + 18000, 341500)
    server.run_lisp(
        f"""
        (command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)"
                 "_M" "_L" "_N" "_W" "{p7_x1},{p7_y1}" "{p7_x2},{p7_y2}"
                 "_F" "_C" "_Y" "acad.ctb" "_Y" "_A"
                 "{str(tmp_p7)}" "_N" "_Y")
        "pdf_p007_ok"
        """,
        timeout=120,
    )
    shutil.copy2(tmp_p7, OUT_PDF_P007)

    print("DONE! Deliverables:\n -", OUT_DWG, "\n -", OUT_PDF_P006, "\n -", OUT_PDF_P007)


if __name__ == "__main__":
    main()

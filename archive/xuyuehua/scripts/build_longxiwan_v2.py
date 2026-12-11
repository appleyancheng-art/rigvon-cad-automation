"""Generate high-quality Longxiwan 11-2-803 KNX drawings using PDF vector affine mapping + clean greyscale bases + standard system template."""
import os
import shutil
import sys
from pathlib import Path
import fitz

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
sys.path.insert(0, str(ROOT / "scripts"))
import server  # noqa: E402
from cad_engine import RigvonCadSession  # noqa: E402

PROPOSAL_PDF = Path("/Users/yaoyancheng/Desktop/珑玺湾11-2-803（KNX方案）.pdf")
OUT_DWG = ROOT / "outputs" / "珑玺湾11-2-803_KNX施工图_v2.dwg"
OUT_PDF_P006 = ROOT / "outputs" / "珑玺湾11-2-803_P006_开关连线规划图_v2.pdf"
OUT_PDF_P007 = ROOT / "outputs" / "珑玺湾11-2-803_P007_KNX系统图_v2.pdf"

# Human-verified 0.865 frame grid parameters
DX = 32705.0
FRAME_SCALE = 0.865
BASE_FRAME_X = 116803.3
BASE_FRAME_Y = 470809.9
BASE_CENTER_X = 329000.0
BASE_CENTER_Y = 327200.0

PAGES = [
    ("P001", "平面布置图", "plan", ""),
    ("P002", "灯具布置图（优化）", "ceil", "55射灯×11 | 75射灯×37\\P磁吸格栅灯×3 | 灯带106m"),
    ("P003", "灯具尺寸图", "ceil", "吊顶标高2.6~2.9m"),
    ("P004", "灯具DALI规划图", "ceil", "Dali：二芯屏蔽线（黑色）"),
    ("P005", "灯带连线图", "ceil", "灯带\\P线材：三芯线（白色）"),
    ("P006", "开关连线规划图", "plan", "开关/传感器/窗帘电机\\P线材：EIB四芯线（绿色）"),
    ("P007", "KNX系统图", "sys", "米勒铂金Q-54+智能机柜"),
    ("P008", "施工规范", "spec", ""),
]


def extract_pdf_points() -> dict[str, list[tuple[float, float]]]:
    """Extract exact vector device coordinates from Proposal P25 and affine-map to CAD LXW_PLAN relative mm."""
    doc = fitz.open(str(PROPOSAL_PDF))
    page = doc[24]  # P25: 全屋智能点位布置图

    # Plan PDF bbox: x=[603.8, 1723.9], y=[88.2, 1022.8]
    # CAD LXW_PLAN rel bbox: x=[-8900.0, 7000.0], y=[-6427.0, 7052.0]
    px0, px1 = 603.8, 1723.9
    py0, py1 = 88.2, 1022.8
    cx0, cx1 = -8900.0, 7000.0
    cy0, cy1 = -6427.0, 7052.0

    def map_pt(px: float, py: float) -> tuple[float, float]:
        cad_x = cx0 + (px - px0) / (px1 - px0) * (cx1 - cx0)
        cad_y = cy1 - (py - py0) / (py1 - py0) * (cy1 - cy0)
        return round(cad_x, 1), round(cad_y, 1)

    panels, sensors, curtains = [], [], []
    for d in page.get_drawings():
        f = d.get("fill")
        r = d["rect"]
        if not f or not (10 < r.width < 80 and 10 < r.height < 80):
            continue
        rgb = tuple(round(c, 2) for c in f)
        mx, my = (r.x0 + r.x1) / 2.0, (r.y0 + r.y1) / 2.0
        pt = map_pt(mx, my)
        if rgb == (0.09, 0.9, 0.81):  # Cyan switches (13)
            panels.append(pt)
        elif rgb == (0.93, 0.13, 0.05):  # Red sensors (6)
            sensors.append(pt)
        elif rgb == (0.95, 0.45, 0.0):  # Orange curtains (7)
            curtains.append(pt)

    print(f"PDF vector extraction -> panels={len(panels)}, sensors={len(sensors)}, curtains={len(curtains)}")
    assert len(panels) == 13 and len(sensors) == 6 and len(curtains) == 7
    return {"panels": panels, "sensors": sensors, "curtains": curtains}


def main() -> None:
    pts = extract_pdf_points()

    cad = RigvonCadSession(work_name="lxw_v2_work.dwg", keep_focus=True)
    print("1. Opening blank template:", cad.open_blank_canvas(zoom_window=(270000.0, 315000.0, 620000.0, 345000.0)))

    plan_lsp = str(Path.home() / ".acmcp" / "stages" / "lxw_clean_plan.lsp").replace("\\", "/")
    ceil_lsp = str(Path.home() / ".acmcp" / "stages" / "lxw_clean_ceil.lsp").replace("\\", "/")
    sys_lsp = str(Path.home() / ".acmcp" / "stages" / "p011_system_tpl.lsp").replace("\\", "/")

    p7_x = BASE_CENTER_X + 6 * DX
    setup_lisp = f"""
    (setq _b (tblsearch "BLOCK" "新图框"))
    (setq _e (cdr (assoc -2 _b)))
    (while _e
      (setq _ed (entget _e))
      (if (and (member (cdr (assoc 0 _ed)) (quote ("TEXT" "MTEXT")))
               (wcmatch (cdr (assoc 1 _ed)) "*江山云著*"))
        (entmod (subst (cons 1 (vl-string-subst "珑玺湾11-2-803" "江山云著3-1101" (cdr (assoc 1 _ed)))) (assoc 1 _ed) _ed)))
      (setq _e (entnext _e)))

    ; Load furniture-free greyscale Plan -> P001 & Copy to P006
    (setq _base_ss (ssadd))
    (load "{plan_lsp}")
    (setq _np (sslength _base_ss))
    (command "_.MOVE" _base_ss "" (quote (1170500.0 -770500.0 0.0)) (list {BASE_CENTER_X} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 5 * DX} {BASE_CENTER_Y} 0.0))

    ; Load furniture-free greyscale Ceiling -> P002 & Copy to P003-P005
    (setq _base_ss (ssadd))
    (load "{ceil_lsp}")
    (setq _nc (sslength _base_ss))
    (command "_.MOVE" _base_ss "" (quote (1140362.0 -770500.0 0.0)) (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 2 * DX} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 3 * DX} {BASE_CENTER_Y} 0.0))
    (command "_.COPY" _base_ss "" (list {BASE_CENTER_X + DX} {BASE_CENTER_Y} 0.0) (list {BASE_CENTER_X + 4 * DX} {BASE_CENTER_Y} 0.0))

    ; Load standard P011 KNX System diagram template & move to P007 frame
    (setq _sys_ss (ssadd))
    (load "{sys_lsp}")
    (setq _ns (sslength _sys_ss))
    (command "_.MOVE" _sys_ss "" (quote (688000.0 328000.0 0.0)) (list {p7_x} {BASE_CENTER_Y - 1200.0} 0.0))
    (list _np _nc _ns)
    """
    print("2. Loaded clean bases & system template:", server.run_lisp(setup_lisp, timeout=180))

    # --- Cover ---
    cx_cov = BASE_CENTER_X - DX
    cad.add_rect("0", cx_cov - 15500, 318000, 31000, 22000, color=7)
    cad.add_mtext("0", (cx_cov - 10000, 333000), "珑玺湾11-2-803", height=974, width=20000, style="黑体", color=7)
    cad.add_mtext("0", (cx_cov - 10000, 330000), "智能系统施工图", height=700, width=20000, style="黑体", color=7)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (cx_cov - 10000, 323800), "制图：吴嘉茵\\P审核：徐月华\\P日期：2026.12.11", height=305, width=15000, style="黑体", color=1)

    # --- Frames & Titles (0.865 scale) ---
    for idx, (pno, pname, _bt, note) in enumerate(PAGES):
        ox = idx * DX
        cad.add_insert("0", "新图框", (BASE_FRAME_X + ox, BASE_FRAME_Y), scale=FRAME_SCALE, color=7)
        cad.add_insert("RIGVON-图框-睿光智能（250）", "说明", (ox, 0.0), scale=1.0, color=256)
        cad.add_mtext("RIGVON-图框-睿光智能（250）", (344652.0 + ox, 320727.1), pno, height=159.7, width=5000, style="黑体", color=256)
        cad.add_mtext("RIGVON-图框-睿光智能（250）", (343909.8 + ox, 330995.7), pname, height=199.6, width=5000, style="黑体", color=256)
        if note:
            cad.add_mtext("RIGVON-注释-文字标注（1）", (343250.0 + ox, 326899.1), note, height=199.6, width=5000, style="黑体", color=1)

    # --- P006: Clean Minimal Icons + Orthogonal EIB Bus (using exact PDF-mapped coordinates!) ---
    p6_x = BASE_CENTER_X + 5 * DX
    p6_y = BASE_CENTER_Y

    # 13 Panels (red clean square + inner dot, NO cluttered text!)
    for rx, ry in pts["panels"]:
        px, py = p6_x + rx, p6_y + ry
        cad.add_rect("RIGVON-KNX-智能面板（1）", px - 140, py - 140, 280, 280, color=1)
        cad.add_rect("RIGVON-KNX-智能面板（1）", px - 60, py - 60, 120, 120, color=1)

    # 6 Sensors (green clean double-circle / square symbol, NO cluttered text!)
    for rx, ry in pts["sensors"]:
        sx, sy = p6_x + rx, p6_y + ry
        cad._forms.append(f'(entmake (list (cons 0 "CIRCLE") (cons 8 "RIGVON-KNX-传感器（90）") (cons 62 90) (cons 10 (list {sx} {sy} 0.0)) (cons 40 120.0)))')
        cad._forms.append(f'(entmake (list (cons 0 "CIRCLE") (cons 8 "RIGVON-KNX-传感器（90）") (cons 62 90) (cons 10 (list {sx} {sy} 0.0)) (cons 40 50.0)))')

    # 7 Curtains (red clean curtain bar symbol)
    for rx, ry in pts["curtains"]:
        kx, ky = p6_x + rx, p6_y + ry
        cad.add_rect("RIGVON-KNX-开合帘（1）", kx - 350, ky - 80, 700, 160, color=1)
        cad.add_line("RIGVON-KNX-开合帘（1）", (kx - 350, ky), (kx + 350, ky), color=1)

    # Smart Cabinet at bottom-right entrance room (matching human_P007)
    cab_rx, cab_ry = 4800.0, -3900.0
    cab_x, cab_y = p6_x + cab_rx, p6_y + cab_ry
    cad.add_rect("RIGVON-设备-智能电箱（170）", cab_x - 750, cab_y - 1100, 1500, 2200, color=5)
    cad.add_rect("RIGVON-设备-智能电箱（170）", cab_x - 630, cab_y - 980, 1260, 1960, color=5)
    cad.add_mtext("RIGVON-注释-文字标注（1）", (cab_x, cab_y), "智能\\P电箱", height=200, width=1000, style="黑体", attachment=5, color=1)

    # Orthogonal trunk-and-branch EIB Bus connecting every mapped device cleanly to Cabinet
    eib_lay = "RIGVON-布线-四芯EIB总线（70）"
    # Horizontal corridor spine at y_rel = -900 (running from West -6800 to East +6500) -> drop down to Cabinet at x=4800
    spine_y = p6_y - 900.0
    cad.add_line(eib_lay, (p6_x - 6800, spine_y), (p6_x + 6500, spine_y), color=256)
    cad.add_line(eib_lay, (cab_x, spine_y), (cab_x, cab_y + 1100), color=256)

    # Connect every mapped panel, sensor, and curtain orthogonally (L-shape) to the corridor spine
    all_pts = pts["panels"] + pts["sensors"] + pts["curtains"]
    for rx, ry in all_pts:
        dx_pt, dy_pt = p6_x + rx, p6_y + ry
        # Tap vertically to spine_y (if inside x-range of spine)
        tap_x = max(p6_x - 6800, min(p6_x + 6500, dx_pt))
        if abs(dx_pt - tap_x) > 1.0:
            cad.add_line(eib_lay, (dx_pt, dy_pt), (tap_x, dy_pt), color=256)
        cad.add_line(eib_lay, (tap_x, dy_pt), (tap_x, spine_y), color=256)

    # --- P008: 施工规范 ---
    p8_x = BASE_CENTER_X + 7 * DX
    p8_y = BASE_CENTER_Y
    spec_text = (
        "睿光智能 水电施工规范\\P"
        "1、开关底盒：选用86型底盒，底盒深度应大于等于50mm。\\P"
        "2、底盒颜色区分：开关底盒（红色）、网线底盒（蓝色）。\\P"
        "3、本案线材：DALI信号线 RVVP 2*0.75；灯带电源线 RVV 3*0.75；EIB总线 四芯带屏蔽。\\P"
        "4、布线穿管，须避让射灯位置，以免顶到射灯无法安装。\\P\\P"
        "睿光智能 木工施工规范\\P"
        "1、开关底盒木饰面开孔尺寸：70*70mm，两个开关之间间隔16mm；\\P"
        "2、预埋磁吸轨道预留尺寸宽度35mm，深度50mm以上；\\P"
        "3、窗帘电源线、灯带回路线须留有松动余地。\\P\\P"
        "睿光智能 油漆施工规范\\P"
        "1、开关、射灯孔周围油漆做干净平整，多余腻子及时清理。"
    )
    cad.add_mtext("0", (p8_x - 13000, p8_y + 7000), spec_text, height=280, width=24000, style="黑体", color=7)

    print("3. Flushing entities...")
    drawn = cad.flush(chunk_size=150, regen=True)
    print(f"   Drawn {drawn} entities.")

    # Save DWG and export P006 & P007 PDFs
    print("4. Saving DWG & exporting P006/P007 PDFs...")
    p6_win = (BASE_CENTER_X + 5 * DX - 16500, 318000, BASE_CENTER_X + 5 * DX + 16500, 340500)
    cad.save_and_export(OUT_DWG, OUT_PDF_P006, plot_window=p6_win)

    tmp_p7 = ROOT / "outputs" / "lxw_p007_v2_tmp.pdf"
    tmp_p7.unlink(missing_ok=True)
    p7_x1, p7_y1, p7_x2, p7_y2 = (BASE_CENTER_X + 6 * DX - 16500, 318000, BASE_CENTER_X + 6 * DX + 16500, 340500)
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
    print("ALL DONE:\n -", OUT_DWG, "\n -", OUT_PDF_P006, "\n -", OUT_PDF_P007)


if __name__ == "__main__":
    main()

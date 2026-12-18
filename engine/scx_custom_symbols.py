"""Custom Shen-Chenxiao-Style (沈晨笑标准版 v2.0) 1:1 Centered Vector CAD Blocks.

Creates native AutoCAD BLOCK definitions centered at (0, 0, 0) for smart-home
modules & devices not present in the original reference 24-block catalog,
strictly matching Shen Chenxiao's crisp technical vector styling, colors, and
real-world millimeter DIN-rail / architectural proportions:

  DIN-Rail & Relay Modules (1:1 mm, H=90mm DIN standard):
    - SCX_MOD_HDL_KNX_PSU   (72 x 90 mm) : HDL M/P960.1 KNX Power Supply (960mA)
    - SCX_MOD_MEANWELL_24V  (70 x 90 mm) : MEANWELL HDR-100-24N 24V/4.2A Aux Power
    - SCX_MOD_HDL_DALI      (72 x 90 mm) : HDL M/DALI.1.03C DALI Dimming Gateway
    - SCX_MOD_ABB_DALI      (72 x 90 mm) : ABB DG/S 2.64.1.1 Dual-Ch DALI-2 Gateway (4P)
    - SCX_MOD_HDL_GWASC     (36 x 90 mm) : HDL M/GWASC.1 KNX/LAN/Dual-RS485 Gateway (2P)
    - SCX_MOD_ZHONGHONG_VRF (106 x 90 mm): Zhonghong KNX VRF Central AC Controller (6P)
    - SCX_MOD_HUIFENG_K19   (72 x 90 mm) : Huifeng (惠风) K19 KNX Central AC Controller (4P)
    - SCX_MOD_THINKA        (72 x 90 mm) : Thinka KNX-HKV1.2 HomeKit Gateway (4P)
    - SCX_MOD_YCZNWL_GW     (70 x 90 mm) : Ycznwl AI Converged KNX Gateway
    - SCX_MOD_DR_RELAY      (45 x 55 mm) : LTECH (雷特) DR Switching Relay Module

  Floorplan & Legend Device Symbols (1:1 mm):
    - SCX_KNX_PANEL_1/2/3/4/6/8 (120 x 120 mm): Full 1/2/3/4/6/8-Key Square 86-Type KNX Panels (CITRON SC-ST2 metal bezel + cyan side light-bar product style; SCX_KNX_PANEL aliases 4-Key)
    - SCX_ROLLER_MOTOR      (494 x 82 mm) : KNX Tubular Roller Blind Motor (HDL 35-KNX)
    - SCX_IPAD_WALL         (320 x 230 mm): iPad Wall-Mount Kit (定制款 Air)
    - SCX_WEAK_BOX          (600 x 263 mm): Weak-Current Box R (matching SCX_POWER_BOX style in deep blue)

  Luminaire Symbols (1:1 mm):
    - SCX_SPOT_75           (142 x 142 mm): 75mm Recessed Downlight/Spotlight
    - SCX_SPOT_55           (108 x 108 mm): 55mm Recessed Downlight/Spotlight
    - SCX_MAG_GRILLE        (90 x 360 mm) : Magnetic Track Linear Grille Light
    - SCX_CHANDELIER        (420 x 420 mm): Dining Room Chandelier
"""
from __future__ import annotations

import math


def _lsp_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _rect(x1: float, y1: float, x2: float, y2: float, color: int = 7, cw: float = 0.0) -> str:
    cw_part = f" (cons 43 {cw:.3f})" if cw > 0 else ""
    return (
        f'(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "0") '
        f'(cons 62 {color}) \'(100 . "AcDbPolyline") \'(90 . 4) \'(70 . 1){cw_part} '
        f'(list 10 {x1:.3f} {y1:.3f}) (list 10 {x2:.3f} {y1:.3f}) '
        f'(list 10 {x2:.3f} {y2:.3f}) (list 10 {x1:.3f} {y2:.3f})))'
    )


def _poly(pts: list[tuple[float, float]], color: int = 7, closed: bool = False, cw: float = 0.0) -> str:
    cw_part = f" (cons 43 {cw:.3f})" if cw > 0 else ""
    v_str = " ".join(f"(list 10 {x:.3f} {y:.3f})" for x, y in pts)
    return (
        f'(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "0") '
        f'(cons 62 {color}) \'(100 . "AcDbPolyline") (cons 90 {len(pts)}) '
        f'(cons 70 {1 if closed else 0}){cw_part} {v_str}))'
    )


def _line(x1: float, y1: float, x2: float, y2: float, color: int = 7) -> str:
    return (
        f'(entmake (list \'(0 . "LINE") \'(100 . "AcDbEntity") \'(8 . "0") '
        f'(cons 62 {color}) \'(100 . "AcDbLine") '
        f'(list 10 {x1:.3f} {y1:.3f} 0.0) (list 11 {x2:.3f} {y2:.3f} 0.0)))'
    )


def _circle(cx: float, cy: float, r: float, color: int = 7) -> str:
    return (
        f'(entmake (list \'(0 . "CIRCLE") \'(100 . "AcDbEntity") \'(8 . "0") '
        f'(cons 62 {color}) \'(100 . "AcDbCircle") '
        f'(list 10 {cx:.3f} {cy:.3f} 0.0) (cons 40 {r:.3f})))'
    )


def _solid(x1: float, y1: float, x2: float, y2: float, x3: float, y3: float, x4: float, y4: float, color: int = 7) -> str:
    return (
        f'(entmake (list \'(0 . "SOLID") \'(100 . "AcDbEntity") \'(8 . "0") '
        f'(cons 62 {color}) \'(100 . "AcDbTrace") '
        f'(list 10 {x1:.3f} {y1:.3f} 0.0) (list 11 {x2:.3f} {y2:.3f} 0.0) '
        f'(list 12 {x3:.3f} {y3:.3f} 0.0) (list 13 {x4:.3f} {y4:.3f} 0.0)))'
    )


def _mtext(x: float, y: float, text: str, h: float, color: int = 7, bold: bool = False, attach: int = 5) -> str:
    b = 1 if bold else 0
    body = f"{{\\fArial Unicode MS|b{b}|i0|c134|p0;{text}}}"
    return (
        f'(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "0") '
        f'(cons 62 {color}) \'(100 . "AcDbMText") '
        f'(list 10 {x:.3f} {y:.3f} 0.0) (cons 40 {h:.3f}) \'(41 . 0.0) '
        f'(cons 71 {attach}) \'(72 . 5) \'(7 . "Standard") (cons 1 {_lsp_str(body)}) \'(50 . 0.0)))'
    )


def _wrap_block(name: str, forms: list[str]) -> str:
    body = "\n".join(forms)
    return (
        f'(entmake (list \'(0 . "BLOCK") (cons 2 {_lsp_str(name)}) \'(70 . 0) \'(10 0.0 0.0 0.0)))\n'
        f'{body}\n'
        f'(entmake \'((0 . "ENDBLK")))'
    )


def _din_shell(w: float, h: float = 90.0, accent: int = 7) -> list[str]:
    """Standard 1:1 mm DIN-rail enclosure base matching Shen Chenxiao P001 modules."""
    hw, hh = w / 2.0, h / 2.0
    f: list[str] = []
    # Outer enclosure + stepped DIN front shoulder lines (y = +-24.5mm, +-36mm)
    f.append(_rect(-hw, -hh, hw, hh, color=7, cw=0.35))
    f.append(_line(-hw, 35.5, hw, 35.5, color=8))
    f.append(_line(-hw, -35.5, hw, -35.5, color=8))
    f.append(_line(-hw, 24.0, hw, 24.0, color=7))
    f.append(_line(-hw, -24.0, hw, -24.0, color=7))
    # Subtle DIN latch notches at top/bottom center
    f.append(_rect(-4.5, hh - 2.2, 4.5, hh, color=8))
    f.append(_rect(-4.5, -hh, 4.5, -hh + 2.2, color=8))
    # Top accent bar if colored
    if accent != 7:
        f.append(_line(-hw + 1.5, 22.8, hw - 1.5, 22.8, color=accent))
    return f


def build_all_custom_blocks_lisp(*, inherit_dot=False) -> str:
    """Return AutoLISP code defining all 12 custom Shen-Chenxiao-style blocks."""
    blocks: list[str] = []

    # 1. SCX_MOD_HDL_KNX_PSU (72 x 90 mm — HDL M/P960.1 KNX Power Supply)
    f = _din_shell(72.0, 90.0, accent=100)
    # Top AC screw terminals (L, N, PE on left)
    for tx, lbl in [(-27.0, "L"), (-18.0, "N"), (-9.0, "PE")]:
        f.append(_rect(tx - 3.6, 36.2, tx + 3.6, 43.2, color=8))
        f.append(_circle(tx, 39.7, 2.1, color=7))
        f.append(_line(tx - 1.4, 38.3, tx + 1.4, 41.1, color=7))
        f.append(_mtext(tx, 30.0, lbl, 2.6, color=7))
    # Top-right KNX bus + AUX 30V pluggable terminals (red/black & yellow/white)
    f.append(_rect(4.0, 36.2, 18.0, 43.2, color=100))
    f.append(_circle(7.8, 39.7, 1.8, color=1))
    f.append(_circle(14.2, 39.7, 1.8, color=7))
    f.append(_mtext(11.0, 30.0, "KNX", 2.6, color=100, bold=True))
    f.append(_rect(20.0, 36.2, 33.0, 43.2, color=2))
    f.append(_circle(23.5, 39.7, 1.8, color=2))
    f.append(_circle(29.5, 39.7, 1.8, color=8))
    f.append(_mtext(26.5, 30.0, "AUX", 2.6, color=7))
    # Front industrial faceplate
    f.append(_rect(-32.5, -18.5, 32.5, 20.5, color=8))
    f.append(_mtext(-15.0, 12.5, "HDL", 5.8, color=7, bold=True))
    f.append(_mtext(-8.0, 4.0, "M/P960.1", 4.0, color=7, bold=True))
    f.append(_mtext(-6.0, -3.0, "KNX BUS 960mA", 2.8, color=8))
    f.append(_mtext(-6.0, -7.8, "AC 100-240V / DC 30V", 2.2, color=8))
    # Status LEDs & Reset button on right of faceplate
    for ly, col, tag in [(13.0, 3, "RUN"), (6.0, 1, "OVL"), (-1.0, 30, "RST")]:
        f.append(_circle(24.0, ly, 1.8, color=col))
        f.append(_mtext(15.5, ly, tag, 2.2, color=7))
    f.append(_rect(19.5, -14.5, 28.5, -8.0, color=1))
    f.append(_mtext(24.0, -11.2, "RESET", 1.9, color=1))
    # Bottom vent slots
    for bx in range(-28, 30, 6):
        f.append(_rect(bx - 1.2, -33.0, bx + 1.2, -26.5, color=8))
    blocks.append(_wrap_block("SCX_MOD_HDL_KNX_PSU", f))

    # 1B. SCX_MOD_MEANWELL_24V (70 x 90 mm — MEANWELL HDR-100-24N 24V/4.2A Aux Power Supply)
    f = _din_shell(70.0, 90.0, accent=30)
    # Top DC 24V output terminals (+V, +V, -V, -V) + V-ADJ potentiometer
    for tx, lbl, col in [(-24.0, "+V", 1), (-14.0, "+V", 1), (-4.0, "-V", 5), (6.0, "-V", 5)]:
        f.append(_rect(tx - 3.6, 36.2, tx + 3.6, 43.2, color=8))
        f.append(_circle(tx, 39.7, 2.0, color=col))
        f.append(_mtext(tx, 30.0, lbl, 2.4, color=col))
    f.append(_circle(20.0, 39.7, 2.8, color=3))
    f.append(_mtext(20.0, 30.0, "DC OK", 2.1, color=3))
    # Bottom AC input terminals (L, N)
    for tx, lbl, col in [(-20.0, "L", 1), (-8.0, "N", 5)]:
        f.append(_rect(tx - 4.0, -43.2, tx + 4.0, -36.2, color=8))
        f.append(_circle(tx, -39.7, 2.1, color=col))
        f.append(_mtext(tx, -30.0, lbl, 2.6, color=col))
    for bx in range(6, 28, 5):
        f.append(_rect(bx - 1.0, -33.0, bx + 1.0, -26.5, color=8))
    # Front faceplate
    f.append(_rect(-31.5, -18.5, 31.5, 20.5, color=8))
    f.append(_mtext(0.0, 12.0, "MEAN WELL", 4.6, color=7, bold=True))
    f.append(_mtext(0.0, 3.5, "HDR-100-24N", 3.9, color=7, bold=True))
    f.append(_mtext(0.0, -3.5, "DC 24V / 4.2A  100W", 2.6, color=30))
    f.append(_mtext(0.0, -8.2, "INPUT: 100-240VAC", 2.2, color=8))
    blocks.append(_wrap_block("SCX_MOD_MEANWELL_24V", f))

    # 2. SCX_MOD_HDL_DALI (72 x 90 mm — HDL M/DALI.1.03C DALI Dimming Module)
    f = _din_shell(72.0, 90.0, accent=170)
    # Top terminals: L, N + DALI BUS 1 (DA1+, DA1-) + DALI BUS 2 (DA2+, DA2-)
    for idx, (tx, lbl, col) in enumerate([
        (-28.0, "L", 1), (-20.0, "N", 5),
        (-6.0, "D1+", 170), (2.0, "D1-", 170),
        (16.0, "D2+", 170), (24.0, "D2-", 170),
    ]):
        f.append(_rect(tx - 3.3, 36.2, tx + 3.3, 43.2, color=8))
        f.append(_circle(tx, 39.7, 1.9, color=col))
        f.append(_mtext(tx, 30.0, lbl, 2.3, color=col))
    # Bottom KNX terminal + diagnostic buttons
    f.append(_rect(-30.0, -43.2, -14.0, -36.2, color=100))
    f.append(_circle(-25.5, -39.7, 1.8, color=1))
    f.append(_circle(-18.5, -39.7, 1.8, color=7))
    f.append(_mtext(-22.0, -30.0, "KNX", 2.5, color=100, bold=True))
    for bx, lbl in [(4.0, "CH1"), (18.0, "CH2")]:
        f.append(_rect(bx - 5.0, -33.0, bx + 5.0, -26.5, color=8))
        f.append(_mtext(bx, -29.8, lbl, 2.4, color=7))
    # Front faceplate
    f.append(_rect(-32.5, -18.5, 32.5, 20.5, color=8))
    f.append(_mtext(-15.0, 12.5, "HDL", 5.8, color=7, bold=True))
    f.append(_mtext(-4.0, 4.0, "M/DALI.1.03C", 3.8, color=7, bold=True))
    f.append(_mtext(-4.0, -3.0, "DALI-2 / DT8 GATEWAY", 2.5, color=170))
    f.append(_mtext(-4.0, -7.8, "MAX 64 ECG / CH", 2.2, color=8))
    # LEDs + Prog button
    for ly, col, tag in [(13.0, 3, "RUN"), (6.5, 170, "DALI"), (0.0, 1, "PROG")]:
        f.append(_circle(25.5, ly, 1.7, color=col))
        f.append(_mtext(18.0, ly, tag, 2.0, color=7))
    f.append(_circle(25.5, -10.5, 2.8, color=1))
    blocks.append(_wrap_block("SCX_MOD_HDL_DALI", f))

    # 2B. SCX_MOD_ABB_DALI (72 x 90 mm — ABB DG/S 2.64.1.1 Dual-Channel DALI-2 Gateway, 4P DIN!)
    # Matches ABB i-bus KNX physical design: bold ABB red upper stripe, top 4 DALI terminals (A/B),
    # KNX/DALI 2x64 icon box, A/ON/B LEDs & override buttons, bottom L/N + KNX pluggable terminal.
    f = _din_shell(72.0, 90.0, accent=1)
    # Top 4 screw terminals for Channel A (DA+, DA-) & Channel B (DA+, DA-) + DALI oval logo
    for tx, lbl in [(-27.0, "DA+"), (-19.0, "DA-"), (-11.0, "DA+"), (-3.0, "DA-")]:
        f.append(_rect(tx - 3.4, 36.2, tx + 3.4, 43.2, color=8))
        f.append(_circle(tx, 39.7, 1.9, color=170))
        f.append(_line(tx - 1.3, 38.4, tx + 1.3, 41.0, color=7))
        f.append(_mtext(tx, 29.8, lbl, 2.0, color=170))
    f.append(_mtext(-23.0, 33.4, "A", 2.2, color=7, bold=True))
    f.append(_mtext(-7.0, 33.4, "B", 2.2, color=7, bold=True))
    f.append(_rect(8.5, 36.8, 31.5, 42.6, color=7))
    f.append(_mtext(20.0, 39.7, "DALI-2", 2.6, color=170, bold=True))
    # Signature ABB solid red top stripe across faceplate!
    f.append(_solid(-34.0, 18.2, 34.0, 18.2, -34.0, 22.4, 34.0, 22.4, color=1))
    f.append(_mtext(-24.5, 20.3, "ABB", 3.2, color=7, bold=True))
    # Faceplate frame + model + KNX/DALI split schematic icon
    f.append(_rect(-32.5, -19.5, 32.5, 17.5, color=8))
    f.append(_mtext(-12.5, 13.5, "DG/S 2.64.1.1", 3.5, color=7, bold=True))
    f.append(_rect(-28.0, -3.5, -4.0, 9.0, color=7))
    f.append(_line(-28.0, -3.5, -4.0, 9.0, color=7))
    f.append(_mtext(-21.5, 5.2, "KNX", 2.3, color=100, bold=True))
    f.append(_mtext(-10.5, 0.2, "DALI", 2.3, color=170, bold=True))
    f.append(_mtext(-16.0, -8.0, "2 x 64 ECG", 2.4, color=8))
    f.append(_mtext(-16.0, -13.5, "ABB i-bus KNX", 2.4, color=7, bold=True))
    # Right side: Ch A / ON / Ch B status LEDs + manual override buttons + white label recess
    f.append(_mtext(6.0, 11.0, "A", 2.8, color=7, bold=True))
    f.append(_circle(14.5, 11.0, 2.2, color=7))
    f.append(_circle(23.5, 11.0, 1.5, color=2))
    f.append(_circle(14.5, 4.0, 1.6, color=3))
    f.append(_mtext(22.5, 4.0, "ON", 2.2, color=3, bold=True))
    f.append(_mtext(6.0, -3.0, "B", 2.8, color=7, bold=True))
    f.append(_circle(14.5, -3.0, 2.2, color=7))
    f.append(_circle(23.5, -3.0, 1.5, color=2))
    f.append(_rect(4.0, -17.5, 30.0, -9.0, color=7))
    # Bottom AC input terminals (L, N) + bottom-right KNX bus pluggable connector
    for tx, lbl, col in [(-24.0, "L", 1), (-14.0, "N", 5)]:
        f.append(_rect(tx - 3.8, -43.2, tx + 3.8, -36.2, color=8))
        f.append(_circle(tx, -39.7, 2.0, color=col))
        f.append(_mtext(tx, -30.0, lbl, 2.4, color=col))
    f.append(_mtext(-19.0, -26.0, "100-240VAC", 1.8, color=8))
    f.append(_rect(10.0, -43.2, 28.0, -36.2, color=100))
    f.append(_circle(14.8, -39.7, 1.8, color=1))
    f.append(_circle(23.2, -39.7, 1.8, color=7))
    f.append(_mtext(19.0, -30.0, "KNX", 2.4, color=100, bold=True))
    blocks.append(_wrap_block("SCX_MOD_ABB_DALI", f))

    # 2C. SCX_MOD_HDL_GWASC (36 x 90 mm — HDL M/GWASC.1 Slim 2P KNX/LAN/Dual-RS485 Gateway)
    # Matches HDL product photo: 5 top RS485 screw terminals (B2/A2/COM/B1/A1), purple HDL header,
    # 4 right status LEDs (KNX/LAN/485-1/485-2), micro-SD slot, bottom DC24V (Y/W) + KNX (R/B) plugs.
    f = _din_shell(36.0, 90.0, accent=200)
    # Top 5 RS485 terminals
    for tx, lbl in [(-12.8, "B2"), (-6.4, "A2"), (0.0, "C"), (6.4, "B1"), (12.8, "A1")]:
        f.append(_rect(tx - 2.6, 36.5, tx + 2.6, 42.8, color=8))
        f.append(_circle(tx, 39.7, 1.5, color=7))
        f.append(_mtext(tx, 30.2, lbl, 1.9, color=7))
    # Front faceplate (narrow 2P)
    f.append(_rect(-15.5, -19.5, 15.5, 20.5, color=8))
    f.append(_mtext(-5.5, 13.5, "HDL", 4.2, color=200, bold=True))
    f.append(_mtext(-2.0, 6.8, "M/GWASC.1", 2.4, color=7, bold=True))
    # 4 vertical status LEDs on right edge
    for ly, col, tag in [(13.5, 100, "KNX"), (8.5, 170, "LAN"), (3.5, 3, "485-1"), (-1.5, 3, "485-2")]:
        f.append(_circle(12.0, ly, 1.2, color=col))
        f.append(_mtext(6.0, ly, tag, 1.5, color=8))
    # Micro-SD slot icon on lower-left + KNX badge on lower-right
    f.append(_rect(-12.5, -14.5, -9.0, -3.5, color=7))
    f.append(_rect(-6.5, -13.0, 0.5, -5.5, color=8))
    f.append(_mtext(8.0, -14.0, "KNX", 2.4, color=100, bold=True))
    # Bottom Prog button + DC24V (yellow/white) + KNX (red/black) pluggable connectors
    f.append(_circle(0.0, -27.5, 1.6, color=1))
    f.append(_mtext(-8.5, -31.8, "DC24V", 1.8, color=2))
    f.append(_mtext(8.5, -31.8, "KNX", 1.8, color=100, bold=True))
    f.append(_rect(-14.5, -43.2, -2.5, -36.0, color=2))
    f.append(_circle(-11.5, -39.6, 1.5, color=7))
    f.append(_circle(-5.5, -39.6, 1.5, color=2))
    f.append(_rect(2.5, -43.2, 14.5, -36.0, color=100))
    f.append(_circle(5.5, -39.6, 1.5, color=7))
    f.append(_circle(11.5, -39.6, 1.5, color=1))
    blocks.append(_wrap_block("SCX_MOD_HDL_GWASC", f))

    # 2D. SCX_MOD_ZHONGHONG_VRF (106 x 90 mm — Zhonghong KNX VRF Central AC Controller, 6P DIN!)
    # Matches Zhonghong DIN VRF gateway: top VRF/RS485 multi-pin terminal strip, left OLED display
    # window, right 5 LEDs + 3 commissioning push buttons, bottom AC/DC power + KNX + VRF terminals.
    f = _din_shell(106.0, 90.0, accent=140)
    # Top multi-pin green communication terminals (X/Y VRF bus + RS485 + ETH)
    for tx in range(-44, 46, 8):
        f.append(_rect(tx - 3.2, 36.2, tx + 3.2, 43.2, color=100))
        f.append(_circle(tx, 39.7, 1.6, color=7))
    f.append(_mtext(-24.0, 30.0, "VRF BUS (X1/Y1  X2/Y2)", 2.3, color=100))
    f.append(_mtext(26.0, 30.0, "RS485 / NET", 2.3, color=170))
    # Front faceplate
    f.append(_rect(-49.5, -19.5, 49.5, 20.5, color=8))
    # Left OLED status display panel
    f.append(_rect(-44.0, -7.5, -10.0, 14.5, color=140, cw=0.5))
    f.append(_mtext(-27.0, 6.5, "VRF -> KNX", 3.2, color=140, bold=True))
    f.append(_mtext(-27.0, -1.5, "ADDR: 01-64", 2.3, color=7))
    f.append(_mtext(-27.0, -13.5, "ZHONGHONG 中虹", 3.0, color=7, bold=True))
    # Right side: brand/model header, 5 LED indicators, 3 circular commissioning buttons
    f.append(_mtext(20.0, 14.0, "KNX VRF 空调网关", 3.6, color=7, bold=True))
    for lx, col, tag in [(0.0, 3, "PWR"), (10.0, 100, "KNX"), (20.0, 140, "VRF"), (30.0, 170, "TX"), (40.0, 1, "ERR")]:
        f.append(_circle(lx, 5.5, 1.7, color=col))
        f.append(_mtext(lx, 1.2, tag, 1.7, color=8))
    for bx, tag in [(6.0, "SET"), (20.0, "UP"), (34.0, "DN")]:
        f.append(_circle(bx, -8.5, 3.4, color=7))
        f.append(_mtext(bx, -15.2, tag, 1.9, color=8))
    # Bottom KNX terminal + DC24V/AC power + extended terminals
    f.append(_rect(-45.0, -43.2, -27.0, -36.2, color=100))
    f.append(_circle(-40.5, -39.7, 1.8, color=1))
    f.append(_circle(-31.5, -39.7, 1.8, color=7))
    f.append(_mtext(-36.0, -30.0, "KNX BUS", 2.3, color=100, bold=True))
    for tx in range(-14, 46, 8):
        f.append(_rect(tx - 3.2, -43.2, tx + 3.2, -36.2, color=8))
        f.append(_circle(tx, -39.7, 1.6, color=7))
    f.append(_mtext(16.0, -30.0, "DC 24V / AC 220V / DI-DO", 2.3, color=7))
    blocks.append(_wrap_block("SCX_MOD_ZHONGHONG_VRF", f))

    # 2E. SCX_MOD_HUIFENG_K19 (72 x 90 mm — Huifeng 惠风 K19 KNX Central AC Controller, 4P DIN!)
    # Matches product photo: top POWER (+/- DC30V) terminals, left square OLED screen,
    # right SYS/DEV/NET branched indicator tree + 3 SET/UP/DN buttons, bottom 8 screw terminals (G1..Y | A B).
    f = _din_shell(72.0, 90.0, accent=140)
    # Top brand tag + POWER (+/- DC30V) terminals
    f.append(_mtext(-18.0, 39.2, "惠风 K19", 3.4, color=7, bold=True))
    f.append(_mtext(-18.0, 30.2, "KNX VRF / AC", 2.1, color=140))
    for tx, lbl, col in [(2.0, "+", 1), (10.0, "-", 7)]:
        f.append(_rect(tx - 3.4, 36.2, tx + 3.4, 43.2, color=8))
        f.append(_circle(tx, 39.7, 1.9, color=col))
        f.append(_line(tx - 1.3, 38.4, tx + 1.3, 41.0, color=7))
        f.append(_mtext(tx, 30.2, lbl, 2.5, color=col, bold=True))
    f.append(_mtext(23.5, 40.8, "POWER", 2.2, color=7, bold=True))
    f.append(_mtext(23.5, 36.8, "DC30V", 2.0, color=8))
    # Front faceplate recess
    f.append(_rect(-32.8, -20.2, 32.8, 20.5, color=8))
    # Left square OLED display window (signature Huifeng K19 left dark square screen)
    f.append(_rect(-30.5, -13.5, -6.5, 14.5, color=140, cw=0.8))
    f.append(_rect(-28.6, -11.6, -8.4, 12.6, color=7, cw=0.35))
    f.append(_mtext(-18.5, 6.4, "K19", 4.4, color=140, bold=True))
    f.append(_mtext(-18.5, -0.8, "KNX AC", 2.7, color=7))
    f.append(_mtext(-18.5, -7.2, "24.0℃", 2.5, color=3))
    # Right-top branched LED indicator tree (SYS / DEV / NET)
    f.append(_line(0.5, 18.2, 26.5, 18.2, color=8))
    f.append(_line(13.5, 18.2, 13.5, 14.8, color=8))
    f.append(_line(0.5, 18.2, 0.5, 14.8, color=8))
    f.append(_line(26.5, 18.2, 26.5, 14.8, color=8))
    for lx, col, tag in [(0.5, 3, "SYS"), (13.5, 140, "DEV"), (26.5, 170, "NET")]:
        f.append(_mtext(lx, 12.3, tag, 2.0, color=7))
        f.append(_circle(lx, 8.2, 1.4, color=col))
    # Right-mid 3 rectangular push buttons (SET / UP / DN)
    for bx, tag in [(0.5, "SET"), (13.5, "▲"), (26.5, "▼")]:
        f.append(_mtext(bx, 3.0, tag, 2.0, color=7))
        f.append(_rect(bx - 3.6, -10.5, bx + 3.6, 0.2, color=7, cw=0.4))
        f.append(_rect(bx - 2.5, -9.4, bx + 2.5, -0.9, color=8))
    f.append(_mtext(13.5, -15.8, "KNX 空调控制器", 2.3, color=8))
    # Bottom 8 screw terminals: 空调 (G1 G2 F1 F2 X Y) | 通讯 (A B)
    f.append(_mtext(-8.0, -26.8, "空调", 2.3, color=7, bold=True))
    f.append(_mtext(24.0, -26.8, "通讯", 2.3, color=170, bold=True))
    f.append(_line(16.0, -25.0, 16.0, -35.2, color=8))
    for i_pin, lbl in enumerate(("G1", "G2", "F1", "F2", "X", "Y", "A", "B")):
        tx = -28.0 + i_pin * 8.0
        pcol = 100 if i_pin < 6 else 170
        f.append(_rect(tx - 3.4, -43.2, tx + 3.4, -36.2, color=8))
        f.append(_circle(tx, -39.7, 1.9, color=pcol))
        f.append(_line(tx - 1.3, -41.0, tx + 1.3, -38.4, color=7))
        f.append(_mtext(tx, -32.2, lbl, 2.0, color=pcol))
    blocks.append(_wrap_block("SCX_MOD_HUIFENG_K19", f))

    # 2F. SCX_MOD_THINKA (72 x 90 mm — Thinka KNX-HKV1.2 Apple HomeKit Gateway, 4P DIN!)
    # Matches product photo: signature 3-dot THINKa wordmark, top-left green LED, HomeKit QR pairing badge,
    # bottom-left red/black KNX pluggable bus + prog button, bottom-right DC power terminal.
    f = _din_shell(72.0, 90.0, accent=30)
    # Top RJ45 Ethernet port recess
    f.append(_rect(-11.0, 36.2, 11.0, 43.2, color=170, cw=0.35))
    f.append(_rect(-8.2, 37.8, 8.2, 41.8, color=8))
    f.append(_mtext(0.0, 30.0, "LAN / IP", 2.3, color=170))
    # Front faceplate
    f.append(_rect(-32.5, -20.0, 32.5, 20.5, color=7, cw=0.5))
    f.append(_rect(-30.5, -18.2, 30.5, 18.7, color=8))
    # Left-top recessed button + green status LED
    f.append(_circle(-24.2, 13.0, 2.2, color=8))
    f.append(_circle(-24.2, 6.2, 2.1, color=3))
    f.append(_circle(-24.2, 6.2, 0.9, color=3))
    # Signature 3-dot colored Thinka badge + THINKa bold logo
    for dx_dot, dcol in [(9.5, 1), (14.8, 30), (20.1, 170)]:
        f.append(_circle(dx_dot, 15.2, 1.5, color=dcol))
    f.append(_mtext(4.5, 9.2, "THINKa", 5.2, color=7, bold=True))
    # Lower-left Apple HomeKit QR pairing code badge
    f.append(_rect(-27.2, -15.8, -6.2, 1.8, color=7, cw=0.4))
    f.append(_mtext(-16.7, -0.6, "6449-1203", 1.7, color=7))
    # Three crisp QR corner finder squares + center pattern dots
    for qx, qy in [(-25.2, -13.8), (-25.2, -7.8), (-13.2, -7.8)]:
        f.append(_rect(qx, qy, qx + 4.4, qy + 4.4, color=7, cw=0.3))
        f.append(_rect(qx + 1.4, qy + 1.4, qx + 3.0, qy + 3.0, color=7, cw=0.25))
    for qx, qy in [(-18.5, -10.8), (-15.5, -10.8), (-18.5, -13.2), (-12.8, -13.2), (-10.0, -11.0)]:
        f.append(_rect(qx, qy, qx + 1.6, qy + 1.6, color=8))
    # Lower-right model info
    f.append(_mtext(12.2, -0.8, "setup.thinka.eu", 2.2, color=140))
    f.append(_mtext(12.2, -6.6, "KNX HKV1.2", 2.8, color=7, bold=True))
    f.append(_mtext(12.2, -12.6, "Apple HomeKit", 2.2, color=30))
    # Bottom-left KNX red/black pluggable terminal + prog. LED/button
    f.append(_rect(-30.0, -43.2, -12.0, -36.0, color=100))
    f.append(_circle(-25.5, -39.6, 1.8, color=1))
    f.append(_circle(-16.5, -39.6, 1.8, color=7))
    f.append(_mtext(-21.0, -30.0, "KNX BUS", 2.2, color=100, bold=True))
    f.append(_circle(-3.0, -31.0, 1.7, color=1))
    f.append(_mtext(-3.0, -26.8, "prog.", 1.7, color=8))
    # Bottom-right DC power barrel jack (- C +)
    f.append(_rect(12.0, -43.2, 30.0, -36.0, color=8))
    f.append(_circle(21.0, -39.6, 2.4, color=1))
    f.append(_circle(21.0, -39.6, 0.8, color=7))
    f.append(_mtext(21.0, -30.0, "DC 12-24V", 2.1, color=7))
    blocks.append(_wrap_block("SCX_MOD_THINKA", f))

    # 3. SCX_MOD_YCZNWL_GW (70 x 90 mm — Ycznwl AI Converged Gateway)
    f = _din_shell(70.0, 90.0, accent=140)
    # Top status LEDs (signature 3-dot cyan/green/blue LED bar matching PDF P34 product photo!)
    for tx, col in [(-18.0, 3), (-11.0, 140), (-4.0, 170)]:
        f.append(_circle(tx, 39.5, 2.0, color=col))
    # Top-right power + KNX terminal
    f.append(_rect(8.0, 36.2, 30.0, 43.2, color=8))
    f.append(_circle(13.5, 39.7, 1.8, color=1))
    f.append(_circle(20.0, 39.7, 1.8, color=7))
    f.append(_circle(26.5, 39.7, 1.8, color=100))
    f.append(_mtext(19.0, 30.0, "DC24V / KNX", 2.3, color=7))
    # Front minimalist faceplate
    f.append(_rect(-31.5, -18.5, 31.5, 20.5, color=8))
    f.append(_mtext(0.0, 11.5, "Ycznwl AI", 5.2, color=170, bold=True))
    f.append(_mtext(0.0, 2.8, "Converged Gateway", 3.1, color=7))
    f.append(_mtext(0.0, -5.0, "KNX / Apple Home / AI", 2.4, color=8))
    # Bottom RJ45 Ethernet port + USB-C port
    f.append(_rect(-24.0, -42.8, -6.0, -28.0, color=170, cw=0.3))
    f.append(_rect(-21.0, -40.5, -9.0, -31.0, color=8))
    f.append(_mtext(-15.0, -25.8, "LAN (CAT6)", 2.2, color=170))
    f.append(_rect(8.0, -40.0, 22.0, -32.0, color=8))
    f.append(_mtext(15.0, -25.8, "KNX BUS", 2.2, color=100))
    blocks.append(_wrap_block("SCX_MOD_YCZNWL_GW", f))

    # 4. SCX_MOD_DR_RELAY (45 x 55 mm — LTECH 雷特 DR Switching Module)
    f = []
    f.append(_rect(-22.5, -27.5, 22.5, 27.5, color=7, cw=0.35))
    f.append(_rect(-19.5, -18.0, 19.5, 18.0, color=8))
    for tx, lbl in [(-14.0, "L"), (-4.5, "N"), (5.0, "L'"), (14.5, "DA")]:
        f.append(_circle(tx, 22.5, 1.9, color=7))
        f.append(_mtext(tx, 14.5, lbl, 2.2, color=7))
    f.append(_mtext(0.0, 3.5, "LTECH", 4.2, color=7, bold=True))
    f.append(_mtext(0.0, -4.5, "DR 开闭模块", 3.0, color=1, bold=True))
    f.append(_mtext(0.0, -12.5, "DALI RELAY", 2.3, color=8))
    blocks.append(_wrap_block("SCX_MOD_DR_RELAY", f))

    # 5. Full 1 / 2 / 3 / 4 / 6 / 8-Key SQUARE 86-Type KNX Panels (all exact 120 x 120 mm squares!)
    # Styled directly after CITRON SC-ST2 brushed-metal square panels: crisp square outer bezel (ACI 4),
    # signature left/right cyan side light-bars (x = +-56), recessed inner keyplate ([-51..+51]),
    # sharp geometric key partitions, and subtle centered horizontal indicator pills per key.
    def _make_square_panel_forms(keys: int) -> list[str]:
        pf: list[str] = []
        # Outer 120x120 perfect square bezel (ACI 4 cyan)
        pf.append(_rect(-60.0, -60.0, 60.0, 60.0, color=4, cw=3.4))
        # Signature left & right subtle vertical light-bar edge accents (CITRON product DNA)
        pf.append(_poly([(-55.8, -51.0), (-55.8, 51.0)], color=140, closed=False, cw=1.8))
        pf.append(_poly([(55.8, -51.0), (55.8, 51.0)], color=140, closed=False, cw=1.8))
        # Recessed inner 102x102 square keyplate frame
        in_h = 51.0
        pf.append(_rect(-in_h, -in_h, in_h, in_h, color=4, cw=1.4))

        # Key grid layout (cols, rows) inside [-51..+51] x [-51..+51]
        grid_map = {1: (1, 1), 2: (2, 1), 3: (3, 1), 4: (2, 2), 6: (2, 3), 8: (2, 4)}
        cols, rows = grid_map[keys]
        cw_cell = (2.0 * in_h) / cols
        ch_cell = (2.0 * in_h) / rows

        # Vertical key dividers
        for ci in range(1, cols):
            vx = -in_h + ci * cw_cell
            pf.append(_poly([(vx, -in_h), (vx, in_h)], color=4, closed=False, cw=2.2))

        # Horizontal key dividers (for 8-key: bold center y=0 main quadrant seam + fine +-25.5 sub-key seams!)
        for ri in range(1, rows):
            hy = -in_h + ri * ch_cell
            is_mid = abs(hy) < 1.0
            pf.append(
                _poly(
                    [(-in_h, hy), (in_h, hy)],
                    color=4 if (keys != 8 or is_mid) else 140,
                    closed=False,
                    cw=2.2 if (keys != 8 or is_mid) else 1.2,
                )
            )

        # Tactile horizontal indicator bar inside every key cell
        bar_hw = min(13.0, cw_cell * 0.24)
        bar_cw = 2.0 if rows <= 2 else 1.5
        for ci in range(cols):
            kx = -in_h + (ci + 0.5) * cw_cell
            for ri in range(rows):
                ky = -in_h + (ri + 0.5) * ch_cell
                pf.append(_poly([(kx - bar_hw, ky), (kx + bar_hw, ky)], color=140, closed=False, cw=bar_cw))
                # Micro status LED dot on 1/2/3/4-key panels (too dense on 6/8-key)
                if keys <= 4:
                    pf.append(_circle(kx, ky + min(11.0, ch_cell * 0.16), 2.1, color=4))
        return pf

    for k_cnt in (1, 2, 3, 4, 6, 8):
        blocks.append(_wrap_block(f"SCX_KNX_PANEL_{k_cnt}", _make_square_panel_forms(k_cnt)))
    # Legacy alias SCX_KNX_PANEL -> exact square 4-key v3.3 block!
    blocks.append(_wrap_block("SCX_KNX_PANEL", _make_square_panel_forms(4)))

    # 6. SCX_OPEN_CURTAIN_MOTOR (494 x 82 mm — Clean HDL MWC1-KT.10 Open Curtain Motor, zero stray glyphs!)
    f = []
    # Main lilac/violet motor body (filled solid matching Shen Chenxiao SCX_CURTAIN_MOTOR color=211)
    f.append(_solid(-240.0, -24.0, 115.0, -24.0, -240.0, 24.0, 115.0, 24.0, color=211))
    f.append(_rect(-240.0, -24.0, 115.0, 24.0, color=7, cw=2.5))
    # Drive collar + gearbox head on right
    f.append(_rect(115.0, -38.0, 152.0, 38.0, color=211, cw=3.0))
    f.append(_rect(152.0, -24.0, 238.0, 24.0, color=7, cw=3.0))
    f.append(_circle(196.0, 0.0, 12.0, color=7))
    blocks.append(_wrap_block("SCX_OPEN_CURTAIN_MOTOR", f))

    # 6B. SCX_ROLLER_MOTOR (494 x 82 mm — HDL 35-KNX Tubular Roller Blind Motor, matching SCX_CURTAIN_MOTOR pink-magenta style!)
    f = []
    # Main tubular motor shaft (magenta/violet ACI 210 matching SCX_CURTAIN_MOTOR aesthetic)
    f.append(_rect(-225.0, -24.0, 175.0, 24.0, color=210, cw=3.0))
    # Ribbed gear / crown rings along tube
    for rx in (-195.0, -165.0, 130.0, 155.0):
        f.append(_line(rx, -24.0, rx, 24.0, color=210))
    # Drive head & KNX power/bus tail cap on right end
    f.append(_rect(175.0, -34.0, 232.0, 34.0, color=6, cw=3.0))
    f.append(_circle(204.0, 0.0, 13.0, color=6))
    # Mounting pin on left end
    f.append(_rect(-245.0, -14.0, -225.0, 14.0, color=6, cw=2.5))
    # Inner horizontal roller fabric axis line
    f.append(_line(-160.0, 0.0, 125.0, 0.0, color=210))
    blocks.append(_wrap_block("SCX_ROLLER_MOTOR", f))

    # 7. SCX_IPAD_WALL (320 x 230 mm — iPad Wall-Mount Kit, sleek green/cyan architectural tablet symbol)
    f = []
    f.append(_rect(-160.0, -115.0, 160.0, 115.0, color=100, cw=8.0))
    f.append(_rect(-132.0, -90.0, 132.0, 90.0, color=140, cw=3.5))
    f.append(_circle(146.0, 0.0, 7.5, color=100))
    f.append(_mtext(0.0, 0.0, "iPad", 62.0, color=100, bold=True))
    blocks.append(_wrap_block("SCX_IPAD_WALL", f))

    # 8. SCX_WEAK_BOX (600 x 263 mm — Weak-Current Box R, exact twin of SCX_POWER_BOX in deep blue ACI 170!)
    f = []
    # Box frame (y in [-131.4, +131.4], x in [-300, +300]) with diagonal half-solid fill matching SCX_POWER_BOX!
    f.append(_rect(-300.0, -131.4, 300.0, 131.4, color=170, cw=6.0))
    f.append(_solid(-300.0, -131.4, 300.0, -131.4, -300.0, 131.4, -300.0, 131.4, color=170))
    f.append(_mtext(110.0, 55.0, "弱电箱", 78.0, color=170, bold=True))
    blocks.append(_wrap_block("SCX_WEAK_BOX", f))

    # 9. SCX_SPOT_75 (142 x 142 mm — 75mm Recessed Spotlight, crisp orange-gold ring + cross)
    f = []
    f.append(_circle(0.0, 0.0, 52.0, color=30))
    f.append(_line(-71.0, 0.0, 71.0, 0.0, color=30))
    f.append(_line(0.0, -71.0, 0.0, 71.0, color=30))
    blocks.append(_wrap_block("SCX_SPOT_75", f))

    # 10. SCX_SPOT_55 (108 x 108 mm — 55mm Recessed Spotlight, distinct cyan-blue double ring + cross)
    f = []
    f.append(_circle(0.0, 0.0, 38.0, color=140))
    f.append(_circle(0.0, 0.0, 22.0, color=140))
    f.append(_line(-54.0, 0.0, 54.0, 0.0, color=140))
    f.append(_line(0.0, -54.0, 0.0, 54.0, color=140))
    blocks.append(_wrap_block("SCX_SPOT_55", f))

    # 11. SCX_MAG_GRILLE (90 x 360 mm — Magnetic Track Linear Grille Light, 6 lens cells in crisp green/gold)
    f = []
    f.append(_rect(-45.0, -180.0, 45.0, 180.0, color=30, cw=5.0))
    for gy in (-150.0, -90.0, -30.0, 30.0, 90.0, 150.0):
        f.append(_circle(0.0, gy, 18.0, color=30))
    blocks.append(_wrap_block("SCX_MAG_GRILLE", f))

    # 12. SCX_CHANDELIER (420 x 420 mm — Dining Room Chandelier, concentric ring + 8 radial arms)
    f = []
    f.append(_circle(0.0, 0.0, 200.0, color=30))
    f.append(_circle(0.0, 0.0, 95.0, color=30))
    f.append(_circle(0.0, 0.0, 22.0, color=1))
    for k in range(8):
        ang = k * math.pi / 4.0
        f.append(_line(22.0 * math.cos(ang), 22.0 * math.sin(ang), 205.0 * math.cos(ang), 205.0 * math.sin(ang), color=30))
    blocks.append(_wrap_block("SCX_CHANDELIER", f))

    # 13. SCX_LED_START_DOT (80 x 80 mm — Solid sky-blue ACI 140 dot marking P006 LED/chandelier stub start point)
    # Drawn as a crisp AutoCAD DONUT (closed 2-vertex LWPOLYLINE with bulge=1.0, R=20, const_width=40 -> solid R=40mm)
    f = [
        '(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "0") '
        '(cons 62 140) \'(100 . "AcDbPolyline") \'(90 . 2) \'(70 . 1) (cons 43 40.0) '
        '(list 10 -20.0 0.0) (cons 42 1.0) (list 10 20.0 0.0) (cons 42 1.0)))',
        _circle(0.0, 0.0, 40.0, color=140),
    ]
    # D10: only the isolated candidate uses BYBLOCK. Leave the 8-line production fallback intact.
    if inherit_dot:
        f = [entity.replace("(cons 62 140)", "(cons 62 0)") for entity in f]
    blocks.append(_wrap_block("SCX_LED_START_DOT", f))

    return "\n".join(blocks)


# ---------------------------------------------------------------------------
# v4.0 Multi-Floor Villa Extension Blocks (non-breaking add-on to 49-block master)
# ---------------------------------------------------------------------------
VILLA_EXTENSION_BLOCKS_META: dict[str, dict] = {
    "SCX_CABINET_4ROW": {
        "p001_sx": 17.6,
        "anchor": "center",
        "local_bbox": [-282.7, -420.0, 282.7, 420.0],
        "width": 565.4,
        "height": 840.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-282.7, -420.0, 282.7, 420.0],
    },
    "SCX_MOD_HDL_485": {
        "p001_sx": 21.083916,
        "anchor": "center",
        "local_bbox": [-18.0, -45.0, 18.0, 45.0],
        "width": 36.0,
        "height": 90.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-18.0, -45.0, 18.0, 45.0],
    },
    "SCX_CEILING_AP": {
        "plan_sx": 1.0,
        "legend_sx": 1.75,
        "anchor": "center",
        "local_bbox": [-120.0, -120.0, 120.0, 120.0],
        "width": 240.0,
        "height": 240.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-120.0, -120.0, 120.0, 120.0],
    },
    "SCX_POE_CAMERA": {
        "plan_sx": 1.0,
        "legend_sx": 1.75,
        "anchor": "center",
        "local_bbox": [-120.0, -120.0, 120.0, 120.0],
        "width": 240.0,
        "height": 240.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-120.0, -120.0, 120.0, 120.0],
    },
    "SCX_GARDEN_BOX": {
        "plan_sx": 1.0,
        "legend_sx": 1.0,
        "anchor": "center",
        "local_bbox": [-240.0, -240.0, 240.0, 240.0],
        "width": 480.0,
        "height": 480.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-240.0, -240.0, 240.0, 240.0],
    },
    "SCX_WALL_SCONCE": {
        "plan_sx": 1.0,
        "legend_sx": 1.85,
        "anchor": "center",
        "local_bbox": [-90.0, -90.0, 90.0, 90.0],
        "width": 180.0,
        "height": 180.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-90.0, -90.0, 90.0, 90.0],
    },
    "SCX_PENDANT_LAMP": {
        "plan_sx": 1.0,
        "legend_sx": 1.65,
        "anchor": "center",
        "local_bbox": [-115.0, -115.0, 115.0, 115.0],
        "width": 230.0,
        "height": 230.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-115.0, -115.0, 115.0, 115.0],
    },
    "SCX_LAN_PORT": {
        "plan_sx": 1.0,
        "legend_sx": 1.75,
        "anchor": "center",
        "local_bbox": [-120.0, -120.0, 120.0, 120.0],
        "width": 240.0,
        "height": 240.0,
        "source_block": "custom_villa_v4",
        "trim_body": [-120.0, -120.0, 120.0, 120.0],
    },
}

VILLA_EXTENSION_BLOCKS = tuple(VILLA_EXTENSION_BLOCKS_META.keys())


def required_extensions(raw):
    """Select runtime definitions without changing the production template."""
    if not isinstance(raw, dict):
        return ()
    cab = raw.get("cabinet") or {}
    net = raw.get("network") or {}
    if not isinstance(cab, dict) or not isinstance(net, dict):
        return ()  # schema validator reports the offending path
    names = set()
    if cab.get("rows") == 4 or cab.get("row4"):
        names.add("SCX_CABINET_4ROW")
    for field in ("modules", "row1", "row2", "row3", "row4"):
        if isinstance(cab.get(field), list):
            names.update(str(m.get("block")) for m in cab[field] if isinstance(m, dict))
    for key, block in (("aps", "SCX_CEILING_AP"), ("poe_cameras", "SCX_POE_CAMERA"),
                       ("lan_ports", "SCX_LAN_PORT")):
        if net.get(key):
            names.add(block)
    for key in ("decor_lamps", "aux_220v_devices"):
        for item in raw.get(key, []) if isinstance(raw.get(key), list) else ():
            if not isinstance(item, dict):
                continue
            kind = str(item.get("kind", "sconce")).strip().lower()
            if key == "decor_lamps":
                names.add("SCX_WALL_SCONCE" if kind == "sconce" else "SCX_PENDANT_LAMP")
            elif kind == "garden_box":
                names.add("SCX_GARDEN_BOX")
    return tuple(name for name in VILLA_EXTENSION_BLOCKS if name in names)


def build_villa_extension_blocks_lisp(names=VILLA_EXTENSION_BLOCKS) -> str:
    """Build a deterministic subset of the eight v4.0 runtime blocks."""
    blocks: dict[str, str] = {}

    # 1. SCX_CABINET_4ROW (565.4 x 840.0 DIN mm — 4-Row 96-Position Matech Q-96 Smart Cabinet)
    # 4 DIN rails centered at local y = +283, +94, -95, -284 mm (189mm row pitch)
    f: list[str] = []
    f.append(_rect(-282.7, -420.0, 282.7, 420.0, color=7, cw=2.2))
    f.append(_rect(-271.0, -408.0, 271.0, 408.0, color=8, cw=0.8))
    # Inner panel opening + top/bottom PE/N busbars
    f.append(_rect(-246.0, -372.0, 246.0, 372.0, color=8, cw=0.6))
    f.append(_rect(-180.0, 382.0, 180.0, 398.0, color=5, cw=0.6))
    f.append(_rect(-180.0, -398.0, 180.0, -382.0, color=3, cw=0.6))
    # 4 corner mounting bosses
    for mx in (-260.0, 260.0):
        for my in (-395.0, 395.0):
            f.append(_circle(mx, my, 4.5, color=8))
    # 4 x 35mm DIN mounting rails (spanning x=-242..+242 -> 484mm usable width)
    for ry in (283.0, 94.0, -95.0, -284.0):
        f.append(_rect(-242.0, ry - 17.5, 242.0, ry + 17.5, color=9, cw=0.6))
        f.append(_line(-242.0, ry - 11.5, 242.0, ry - 11.5, color=8))
        f.append(_line(-242.0, ry + 11.5, 242.0, ry + 11.5, color=8))
        # Rail end screws
        f.append(_circle(-234.0, ry, 3.2, color=8))
        f.append(_circle(234.0, ry, 3.2, color=8))
    blocks["SCX_CABINET_4ROW"] = _wrap_block("SCX_CABINET_4ROW", f)

    # 2. SCX_MOD_HDL_485 (36 x 90 mm — 2P HDL KNX/RS232/RS485 Converter)
    f = _din_shell(36.0, 90.0, accent=140)
    for tx in (-10.0, 0.0, 10.0):
        f.append(_rect(tx - 3.2, 36.2, tx + 3.2, 43.0, color=8))
        f.append(_circle(tx, 39.6, 1.8, color=7))
        f.append(_rect(tx - 3.2, -43.0, tx + 3.2, -36.2, color=8))
        f.append(_circle(tx, -39.6, 1.8, color=7))
    f.append(_rect(-13.0, -18.0, 13.0, 18.0, color=140, cw=0.35))
    f.append(_mtext(0.0, 8.5, "HDL", 5.8, color=140, bold=True))
    f.append(_mtext(0.0, -1.5, "KNX", 4.6, color=7, bold=True))
    f.append(_mtext(0.0, -10.0, "485", 5.2, color=3, bold=True))
    f.append(_circle(-7.0, 29.0, 1.5, color=3))
    f.append(_circle(0.0, 29.0, 1.5, color=140))
    f.append(_circle(7.0, 29.0, 1.5, color=1))
    blocks["SCX_MOD_HDL_485"] = _wrap_block("SCX_MOD_HDL_485", f)

    # 3. SCX_CEILING_AP (240 x 240 mm — Octagonal Ceiling Wi-Fi AP matching Shen Chenxiao style)
    f = []
    chamfer = 70.0
    oct_pts = [
        (-chamfer, -120.0), (chamfer, -120.0), (120.0, -chamfer), (120.0, chamfer),
        (chamfer, 120.0), (-chamfer, 120.0), (-120.0, chamfer), (-120.0, -chamfer),
    ]
    f.append(_poly(oct_pts, color=150, closed=True, cw=5.0))
    f.append(_circle(0.0, 0.0, 62.0, color=150))
    f.append(_circle(0.0, 0.0, 22.0, color=4))
    f.append(_circle(0.0, -90.0, 10.0, color=4))
    blocks["SCX_CEILING_AP"] = _wrap_block("SCX_CEILING_AP", f)

    # 4. SCX_POE_CAMERA (240 x 240 mm — PoE Dome/Security Camera matching SC-半球摄像机)
    f = []
    f.append(_circle(0.0, 0.0, 118.0, color=170))
    f.append(_circle(0.0, 0.0, 74.0, color=170))
    f.append(_circle(0.0, 0.0, 28.0, color=1))
    f.append(_line(-118.0, 0.0, -74.0, 0.0, color=170))
    f.append(_line(74.0, 0.0, 118.0, 0.0, color=170))
    f.append(_line(0.0, -118.0, 0.0, -74.0, color=170))
    f.append(_line(0.0, 74.0, 0.0, 118.0, color=170))
    blocks["SCX_POE_CAMERA"] = _wrap_block("SCX_POE_CAMERA", f)

    # 5. SCX_GARDEN_BOX (480 x 480 mm — Outdoor / Garden / Auxiliary Control Box)
    f = []
    f.append(_rect(-240.0, -240.0, 240.0, 240.0, color=1, cw=12.0))
    f.append(_rect(-200.0, -200.0, 200.0, 200.0, color=1, cw=4.0))
    f.append(_line(-200.0, -200.0, 200.0, 200.0, color=1))
    f.append(_mtext(0.0, 0.0, "控制箱", 82.0, color=1, bold=True))
    blocks["SCX_GARDEN_BOX"] = _wrap_block("SCX_GARDEN_BOX", f)

    # 6. SCX_WALL_SCONCE (180 x 180 mm — 24V Decorative Wall Sconce, crisp warm-red double arc + base bar)
    f = []
    f.append(_circle(0.0, 0.0, 72.0, color=1))
    f.append(_circle(0.0, 0.0, 34.0, color=30))
    f.append(_line(-90.0, -78.0, 90.0, -78.0, color=1))
    f.append(_line(-56.0, 0.0, 56.0, 0.0, color=30))
    f.append(_line(0.0, -56.0, 0.0, 56.0, color=30))
    blocks["SCX_WALL_SCONCE"] = _wrap_block("SCX_WALL_SCONCE", f)

    # 7. SCX_PENDANT_LAMP (230 x 230 mm — 24V Bedside / Bar / Island Decorative Pendant)
    f = []
    f.append(_circle(0.0, 0.0, 108.0, color=1))
    f.append(_circle(0.0, 0.0, 56.0, color=30))
    f.append(_circle(0.0, 0.0, 18.0, color=1))
    for k in range(4):
        ang = k * math.pi / 2.0 + math.pi / 4.0
        f.append(_line(56.0 * math.cos(ang), 56.0 * math.sin(ang), 108.0 * math.cos(ang), 108.0 * math.sin(ang), color=1))
    blocks["SCX_PENDANT_LAMP"] = _wrap_block("SCX_PENDANT_LAMP", f)

    # 8. SCX_LAN_PORT (240 x 240 mm — Wired CAT6 RJ45 Wall / TV Console Ethernet Outlet)
    f = []
    f.append(_rect(-115.0, -115.0, 115.0, 115.0, color=150, cw=8.0))
    f.append(_rect(-85.0, -85.0, 85.0, 85.0, color=4, cw=3.0))
    f.append(_mtext(0.0, 0.0, "LAN", 64.0, color=150, bold=True))
    blocks["SCX_LAN_PORT"] = _wrap_block("SCX_LAN_PORT", f)

    return "\n".join(blocks[name] for name in names)

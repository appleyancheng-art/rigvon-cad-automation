"""Custom Shen-Chenxiao-Style (沈晨笑标准版 v2.0) 1:1 Centered Vector CAD Blocks.

Creates native AutoCAD BLOCK definitions centered at (0, 0, 0) for smart-home
modules & devices not present in the original Jinjiangfu 24-block catalog,
strictly matching Shen Chenxiao's crisp technical vector styling, colors, and
real-world millimeter DIN-rail / architectural proportions:

  DIN-Rail & Relay Modules (1:1 mm, H=90mm DIN standard):
    - SCX_MOD_HDL_KNX_PSU   (72 x 90 mm) : HDL M/P960.1 KNX Power Supply (960mA)
    - SCX_MOD_HDL_DALI      (72 x 90 mm) : HDL M/DALI.1.03C DALI Dimming Gateway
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


def build_all_custom_blocks_lisp() -> str:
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
    blocks.append(_wrap_block("SCX_LED_START_DOT", f))

    return "\n".join(blocks)

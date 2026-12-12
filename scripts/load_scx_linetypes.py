"""Load/reload ALL 8 Rigvon 沈晨笑标准版 custom cable linetypes from templates/rigvon_scx.lin
into templates/rigvon_scx_standard.dwg, fix cable_text font, verify visual rendering at 240 DPI,
and also append the custom linetypes cleanly to the user's AutoCAD 2026 acadiso.lin (with backup).
"""
from __future__ import annotations

import os
import shutil
import sys
import time
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

LIN_FILE = ROOT / "templates" / "rigvon_scx.lin"
TPL_DWG = ROOT / "templates" / "rigvon_scx_standard.dwg"
WORK_DWG = ROOT / "outputs" / "_load_scx_ltypes.dwg"
def _find_acad_user_lin() -> Path | None:
    """Auto-discover local AutoCAD for Mac acadiso.lin across versions & locales (2024/2025/2026, zh_CN/en)."""
    base = Path.home() / "Library" / "Application Support" / "Autodesk"
    if not base.exists():
        return None
    hits = sorted(base.glob("AutoCAD */R*/roaming/*/Support/acadiso.lin"), reverse=True)
    return hits[0] if hits else None


ACAD_USER_LIN = _find_acad_user_lin()
SCRATCH_DIR = ROOT / "workspace_data" / "scx_ref"
SCRATCH_DIR.mkdir(parents=True, exist_ok=True)


def dismiss_save_dialog() -> None:
    for _ in range(6):
        try:
            dlg = server.autocad_dialog()
            if dlg and dlg != "no dialog":
                print("   Found dialog:", dlg)
                if "不保存" in dlg:
                    print("   Dismissing:", server.autocad_dialog("不保存"))
                    time.sleep(0.8)
                    continue
                if "取消" in dlg:
                    print("   Dismissing:", server.autocad_dialog("取消"))
                    time.sleep(0.8)
                    continue
            break
        except Exception as e:
            print("   dismiss_save_dialog err:", e)
            break


def close_if_open(name: str) -> None:
    dismiss_save_dialog()
    try:
        docs = server.autocad_drawings()
        if name in docs:
            server.autocad_switch_drawing(name)
            server.autocad_file("close")
            for _ in range(6):
                time.sleep(0.6)
                dlg = server.autocad_dialog()
                if dlg and ("不保存" in dlg or "保存" in dlg):
                    server.autocad_dialog("不保存")
                    time.sleep(0.6)
                    break
    except Exception:
        pass


def sync_user_acadiso_lin() -> None:
    """Safely append Rigvon custom linetypes to AutoCAD user acadiso.lin (idempotent, keeps backup)."""
    if ACAD_USER_LIN is None or not ACAD_USER_LIN.exists():
        print("   acadiso.lin not found, skipping user support sync.")
        return
    bak = ACAD_USER_LIN.with_suffix(".lin.rigvon_bak")
    if not bak.exists():
        shutil.copy2(ACAD_USER_LIN, bak)
    raw = ACAD_USER_LIN.read_bytes()
    txt = raw.decode("gb18030", errors="replace")
    marker_start = ";; === RIGVON SCX CUSTOM LINETYPES START ==="
    marker_end = ";; === RIGVON SCX CUSTOM LINETYPES END ==="
    if marker_start in txt and marker_end in txt:
        before = txt.split(marker_start)[0].rstrip()
        after = txt.split(marker_end)[1]
        txt = before + "\n" + after
    block = (
        "\n" + marker_start + "\n"
        + LIN_FILE.read_text(encoding="utf-8").strip() + "\n"
        + marker_end + "\n"
    )
    # Keep pure ASCII lines safe in both UTF-8 and GB18030
    new_txt = txt.rstrip() + "\n" + block
    # Replace any non-ASCII in comment headers with pure ASCII for maximum AutoCAD compatibility
    safe_lines = []
    for ln in new_txt.splitlines():
        if ln.startswith(";;") and "Rigvon" in ln:
            safe_lines.append(";; Rigvon IntelliCasa (SCX Standard v2.0) Custom Cable Linetypes")
        else:
            safe_lines.append(ln)
    ACAD_USER_LIN.write_bytes(("\r\n".join(safe_lines) + "\r\n").encode("gb18030", errors="replace"))
    print(f"   Synced all 8 Rigvon custom linetypes into {ACAD_USER_LIN} (backup at {bak.name})")


def main() -> None:
    sync_user_acadiso_lin()

    close_if_open(WORK_DWG.name)
    WORK_DWG.unlink(missing_ok=True)
    shutil.copy2(TPL_DWG, WORK_DWG)
    os.chmod(WORK_DWG, 0o644)

    print("1. Opening copy of rigvon_scx_standard.dwg:", server.autocad_target(str(WORK_DWG)))

    stage_lin = Path.home() / ".acmcp" / "stages" / "rigvon_scx.lin"
    shutil.copy2(LIN_FILE, stage_lin)
    lin_s = str(stage_lin).replace("\\", "/")

    # Reload ALL 8 linetypes from rigvon_scx.lin (with EXPERT=5 so existing ones silently reload cleanly!)
    # Also fix cable_text style font -> Arial Unicode MS so any legacy EIB/LED entity renders cleanly!
    all_lts = [
        ("CAT6_LINE", 170, 4.0),
        ("BVR2X4_LINE", 1, 4.0),
        ("BV2X1.5_LINE", 30, 4.0),
        ("RVV2X1.5_LINE", 130, 4.0),
        ("KNX_LINE", 100, 4.0),
        ("LED_LINE", 1, 4.0),
        ("EIB", 100, 0.35),
        ("RVVSP2X1_5_LONG", 170, 0.35),
    ]

    load_cmds = [
        '(setvar "CMDECHO" 0)',
        '(setvar "EXPERT" 5)',
        # Guarantee Modelspace of master template is 100% blank before saving!
        '(setq _ss_w (ssget "X" \'((410 . "Model")))) (if _ss_w (command "_.ERASE" _ss_w ""))',
        # Fix cable_text & Standard text styles so embedded linetype text ALWAYS displays on Mac & Windows
        '(foreach _st \'("Standard" "cable_text") '
        '  (if (tblsearch "STYLE" _st) '
        '    (progn (setq _se (entget (tblobjname "STYLE" _st))) '
        '      (setq _se (subst (cons 3 "Arial Unicode MS") (assoc 3 _se) _se)) '
        '      (if (assoc 4 _se) (setq _se (subst (cons 4 "") (assoc 4 _se) _se))) '
        '      (entmod _se))))',
    ]
    for lt, _, _ in all_lts:
        load_cmds.append(f'(command "_.-LINETYPE" "_L" "{lt}" "{lin_s}" "")')
    load_cmds.append(
        '(mapcar (function (lambda (n) (list n (if (tblsearch "LTYPE" n) "OK" "MISSING")))) '
        '(list "CAT6_LINE" "BVR2X4_LINE" "BV2X1.5_LINE" "RVV2X1.5_LINE" "KNX_LINE" "LED_LINE" "EIB" "RVVSP2X1_5_LONG"))'
    )
    res = server.run_lisp("\n".join(load_cmds), timeout=90)
    print("2. Reloaded all 8 custom linetypes:", res)

    # Save updated clean master template BEFORE drawing temp test strip
    server.autocad_file("save")
    shutil.copy2(WORK_DWG, TPL_DWG)
    print(f"3. Updated master template {TPL_DWG} ({TPL_DWG.stat().st_size:,} bytes)")

    # Draw visual verification strip of ALL 8 linetypes (both thin LINE and thick LWPOLYLINE cw=20!)
    draw_cmds = [
        '(setvar "CMDECHO" 0)',
        '(setvar "LTSCALE" 10.0)',
        '(setvar "CELTSCALE" 1.0)',
    ]
    y = 9000.0
    for lt, col, lts in all_lts:
        draw_cmds.append(
            f'(entmake (list \'(0 . "MTEXT") \'(100 . "AcDbEntity") \'(8 . "SCX-图例与文字") \'(62 . 7) '
            f'\'(100 . "AcDbMText") (list 10 200.0 {y + 60:.1f} 0.0) \'(40 . 180.0) \'(41 . 2600.0) '
            f'\'(71 . 4) \'(7 . "Standard") (cons 1 "{{\\\\fArial Unicode MS;{lt}}}")))'
        )
        # Thin LINE (group 10 & group 11!)
        draw_cmds.append(
            f'(entmake (list \'(0 . "LINE") \'(100 . "AcDbEntity") \'(8 . "0") (cons 6 "{lt}") (cons 62 {col}) (cons 48 {lts}) '
            f'\'(100 . "AcDbLine") (list 10 3000.0 {y + 220:.1f} 0.0) (list 11 14200.0 {y + 220:.1f} 0.0)))'
        )
        # Thick LWPOLYLINE (cw=20)
        draw_cmds.append(
            f'(entmake (list \'(0 . "LWPOLYLINE") \'(100 . "AcDbEntity") \'(8 . "0") (cons 6 "{lt}") (cons 62 {col}) (cons 48 {lts}) '
            f'\'(100 . "AcDbPolyline") \'(90 . 2) \'(70 . 0) \'(43 . 20.0) '
            f'(list 10 3000.0 {y - 100:.1f}) (list 10 14200.0 {y - 100:.1f})))'
        )
        y -= 1080.0

    pdf_p = SCRATCH_DIR / "scx_linetypes_verify.pdf"
    pdf_p.unlink(missing_ok=True)
    pdf_s = str(pdf_p).replace("\\", "/")
    draw_cmds.append('(command "_.ZOOM" "_E") (command "_.REGEN")')
    draw_cmds.append(
        f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" '
        f'"ISO A3 (420.00 x 297.00 MM)" "_M" "_L" "_N" "_W" '
        f'"0.000,0.000" "15000.000,10200.000" "_F" "_C" "_Y" "acad.ctb" "_Y" "_A" "{pdf_s}" "_N" "_Y")'
    )
    draw_cmds.append('"lt_plot_ok"')
    print("4. Plotting 8-linetype verification sheet:", server.run_lisp("\n".join(draw_cmds), timeout=120))

    doc = pymupdf.open(pdf_p)
    pix = doc[0].get_pixmap(dpi=240)
    png_p = SCRATCH_DIR / "scx_linetypes_verify.png"
    pix.save(str(png_p))
    doc.close()
    print(f"5. Saved visual verification PNG: {png_p} ({pix.width}x{pix.height})")

    close_if_open(WORK_DWG.name)
    WORK_DWG.unlink(missing_ok=True)


if __name__ == "__main__":
    main()

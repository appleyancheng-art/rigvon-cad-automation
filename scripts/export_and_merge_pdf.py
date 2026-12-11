"""Batch-plot all 10 sheets (P000-P009) from the active SCX drawing in AutoCAD 2026
and merge them into a single 10-page bookmarked ISO A3 vector PDF deliverable.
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
sys.path.insert(0, str(ROOT / "scripts"))
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

from scx_builder import SHEET_H, SHEET_PITCH_X, SHEET_W  # noqa: E402
import server  # noqa: E402

OUT_DIR = ROOT / "outputs" / "jinjiangfu_scx"
OUT_DIR.mkdir(parents=True, exist_ok=True)
MERGED_PDF = ROOT / "outputs" / "锦江府KNX智能施工图_沈晨笑标准版_全10页.pdf"

SHEETS = [
    ("P000", "P000 封面"),
    ("P001", "P001 KNX模块排布图"),
    ("P002", "P002 KNX设备系统图"),
    ("P003", "P003 KNX设备布线图"),
    ("P004", "P004 照明电源布线图"),
    ("P005", "P005 灯具布线图"),
    ("P006", "P006 吊顶灯带布线图"),
    ("P007", "P007 木作灯带布线图"),
    ("P008", "P008 灯具定位图"),
    ("P009", "P009 插座布置图"),
]


def main() -> None:
    t0 = time.perf_counter()
    work_dwg = ROOT / "outputs" / "_scx_speed_demo.dwg"
    print("1. Ensuring live-drawn DWG is active:", server.autocad_target(str(work_dwg)))

    plot_cmds = ['(setvar "CMDECHO" 0)']
    tmp_pairs: list[tuple[Path, Path, str]] = []
    for idx, (sno, title) in enumerate(SHEETS):
        ox = idx * SHEET_PITCH_X
        w = 27131.65 if sno == "P000" else SHEET_W
        h = 19185.95 if sno == "P000" else SHEET_H
        tmp_pdf = ROOT / "outputs" / f"_tmp_merge_{idx:02d}.pdf"
        tmp_pdf.unlink(missing_ok=True)
        final_single = OUT_DIR / f"{sno}.pdf"
        tmp_pairs.append((tmp_pdf, final_single, title))
        p_s = str(tmp_pdf).replace("\\", "/")
        plot_cmds.append(
            f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" '
            f'"ISO A3 (420.00 x 297.00 MM)" "_M" "_L" "_N" "_W" '
            f'"{ox:.3f},0.000" "{ox + w:.3f},{h:.3f}" '
            f'"_F" "_C" "_Y" "acad.ctb" "_Y" "_A" "{p_s}" "_N" "_Y")'
        )
    plot_cmds.append('"batch_plot_ok"')

    print("2. Batch-plotting all 10 ISO A3 vector PDFs:", server.run_lisp("\n".join(plot_cmds), timeout=300))

    merged = pymupdf.open()
    toc = []
    for page_idx, (tmp_pdf, final_single, title) in enumerate(tmp_pairs, start=1):
        shutil.copy2(tmp_pdf, final_single)
        tmp_pdf.unlink(missing_ok=True)
        src = pymupdf.open(final_single)
        merged.insert_pdf(src)
        src.close()
        toc.append([1, title, page_idx])

    merged.set_toc(toc)
    MERGED_PDF.unlink(missing_ok=True)
    merged.save(str(MERGED_PDF), deflate=True, garbage=3)
    page_count = len(merged)
    merged.close()

    dt = time.perf_counter() - t0
    print(f"3. Merged {page_count}-page bookmarked ISO A3 PDF in {dt:.2f}s:")
    print(f"   {MERGED_PDF} ({MERGED_PDF.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()

"""Generic Visual QA Renderer for Rigvon 沈晨笑标准版 (v3.0).

Renders every exported ISO A3 PDF page at 180 DPI plus high-resolution 450 DPI
microscope crops of key regions (P001 cabinet, P002 system joints, P003-P006 floorplan core)
so any AI agent (Antigravity / Codex / Claude / Doubao) MUST visually inspect results before delivery.

Usage:
  uv run --with pymupdf python3 engine/qa_render.py --pdf-dir <dir> --out-dir <qa_dir>
  uv run --with pymupdf python3 engine/qa_render.py --merged-pdf <file.pdf> --out-dir <qa_dir>
"""
from __future__ import annotations

import argparse
from pathlib import Path
import pymupdf


DEFAULT_ZOOM_CROPS: dict[str, list[tuple[str, tuple[float, float, float, float], int]]] = {
    "P001": [("zoom_P001_cabinet.png", (0.24, 0.16, 0.68, 0.74), 400)],
    "P002": [
        ("zoom_P002_left_power_K.png", (0.06, 0.14, 0.60, 0.56), 450),
        ("zoom_P002_right_devices.png", (0.55, 0.52, 0.85, 0.92), 450),
    ],
    "P003": [("zoom_P003_plan_core.png", (0.28, 0.18, 0.78, 0.82), 360)],
    "P004": [("zoom_P004_power_core.png", (0.30, 0.24, 0.80, 0.76), 420)],
    "P005": [("zoom_P005_lighting_core.png", (0.30, 0.22, 0.78, 0.78), 400)],
    "P006": [("zoom_P006_led_core.png", (0.28, 0.22, 0.78, 0.78), 400)],
}


def render_qa_from_pdf_dir(pdf_dir: Path, out_dir: Path, dpi: int = 180) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for pdf_path in sorted(pdf_dir.glob("P*.pdf")):
        sno = pdf_path.stem
        doc = pymupdf.open(pdf_path)
        if len(doc) == 0:
            doc.close()
            continue
        page = doc[0]
        full_png = out_dir / f"{sno}_full.png"
        page.get_pixmap(dpi=dpi).save(full_png)
        written.append(full_png)
        for zname, (fx0, fy0, fx1, fy1), zdpi in DEFAULT_ZOOM_CROPS.get(sno, []):
            r = page.rect
            clip = pymupdf.Rect(r.width * fx0, r.height * fy0, r.width * fx1, r.height * fy1)
            zpath = out_dir / zname
            page.get_pixmap(dpi=zdpi, clip=clip).save(zpath)
            written.append(zpath)
        doc.close()
    return written


def render_qa_from_merged(merged_pdf: Path, out_dir: Path, dpi: int = 180) -> list[Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    doc = pymupdf.open(merged_pdf)
    for idx, page in enumerate(doc):
        sno = f"P{idx:03d}"
        full_png = out_dir / f"{sno}_full.png"
        page.get_pixmap(dpi=dpi).save(full_png)
        written.append(full_png)
        for zname, (fx0, fy0, fx1, fy1), zdpi in DEFAULT_ZOOM_CROPS.get(sno, []):
            r = page.rect
            clip = pymupdf.Rect(r.width * fx0, r.height * fy0, r.width * fx1, r.height * fy1)
            zpath = out_dir / zname
            page.get_pixmap(dpi=zdpi, clip=clip).save(zpath)
            written.append(zpath)
    doc.close()
    return written


def main() -> None:
    ap = argparse.ArgumentParser(description="Render 180-DPI full sheets and 450-DPI zooms for Rigvon CAD QA.")
    ap.add_argument("--pdf-dir", type=Path, default=None, help="Directory containing P000.pdf .. P009.pdf")
    ap.add_argument("--merged-pdf", type=Path, default=None, help="Merged multi-page PDF")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory for QA PNGs")
    ap.add_argument("--dpi", type=int, default=180, help="Full-page render DPI (default 180)")
    args = ap.parse_args()

    if args.pdf_dir and args.pdf_dir.exists():
        files = render_qa_from_pdf_dir(args.pdf_dir, args.out_dir, dpi=args.dpi)
    elif args.merged_pdf and args.merged_pdf.exists():
        files = render_qa_from_merged(args.merged_pdf, args.out_dir, dpi=args.dpi)
    else:
        raise SystemExit("Provide either --pdf-dir or --merged-pdf")

    print(f"QA Rendered {len(files)} PNGs -> {args.out_dir}")
    for f in files:
        print(f"  - {f.name}")


if __name__ == "__main__":
    main()

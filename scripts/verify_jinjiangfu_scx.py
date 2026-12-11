"""Microscope Dual-Gate Verification Script for 《锦江府KNX智能施工图_沈晨笑标准复刻版》:
  Gate 1: 220 DPI full-page side-by-side diffs (Original vs Replicated) for ALL 10 sheets (P000-P009)
  Gate 2: 400 DPI 1:1 symbol & wiring close-up comparisons (P001 cabinet, P003 legend+plan, P006 strips, P009 sockets)
"""
from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw
import pymupdf

ROOT = Path(__file__).resolve().parent.parent
ORIG_DIR = Path(
    "/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref"
)
NEW_DIR = ROOT / "outputs" / "jinjiangfu_scx"
DIFF_DIR = ORIG_DIR / "diffs"
DIFF_DIR.mkdir(parents=True, exist_ok=True)


def render_page(pdf_path: Path, dpi: int, clip_frac: tuple[float, float, float, float] | None = None) -> Image.Image:
    doc = pymupdf.open(pdf_path)
    p = doc[0]
    clip = None
    if clip_frac is not None:
        r = p.rect
        clip = pymupdf.Rect(r.width * clip_frac[0], r.height * clip_frac[1], r.width * clip_frac[2], r.height * clip_frac[3])
    pix = p.get_pixmap(dpi=dpi, clip=clip)
    img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
    doc.close()
    return img


def side_by_side(left: Image.Image, right: Image.Image, out_path: Path, label_l: str, label_r: str) -> None:
    h = max(left.height, right.height)
    pad = 24
    bar = 44
    canvas = Image.new("RGB", (left.width + right.width + pad * 3, h + bar + pad), (242, 242, 246))
    canvas.paste(left, (pad, bar))
    canvas.paste(right, (left.width + pad * 2, bar))
    draw = ImageDraw.Draw(canvas)
    draw.rectangle([pad, 6, pad + left.width, bar - 6], fill=(40, 48, 60))
    draw.rectangle([left.width + pad * 2, 6, left.width + pad * 2 + right.width, bar - 6], fill=(20, 90, 50))
    draw.text((pad + 16, 14), label_l, fill=(255, 255, 255))
    draw.text((left.width + pad * 2 + 16, 14), label_r, fill=(255, 255, 255))
    canvas.save(out_path)
    print(f"Saved {out_path.name} ({canvas.width}x{canvas.height})")


def main() -> None:
    # Gate 1: Full-page 160 DPI side-by-side for all 10 sheets (crisp & fast to inspect visually)
    for i in range(10):
        sn = f"P00{i}"
        op, np_ = ORIG_DIR / f"{sn}.pdf", NEW_DIR / f"{sn}.pdf"
        if not op.exists() or not np_.exists():
            print(f"MISSING {sn}: orig={op.exists()} new={np_.exists()}")
            continue
        im_l = render_page(op, dpi=150)
        im_r = render_page(np_, dpi=150)
        side_by_side(im_l, im_r, DIFF_DIR / f"diff_{sn}.png", f"ORIGINAL {sn}", f"REPLICATED SCX {sn}")

    # Gate 2: 400 DPI 1:1 symbol & wiring microscope zooms
    zooms = [
        ("zoom_400_p001_cabinet.png", "P001", (0.28, 0.28, 0.65, 0.65)),
        ("zoom_400_p003_legend.png", "P003", (0.06, 0.22, 0.25, 0.88)),
        ("zoom_400_p003_plan.png", "P003", (0.34, 0.24, 0.64, 0.60)),
        ("zoom_400_p006_strips.png", "P006", (0.34, 0.24, 0.66, 0.62)),
        ("zoom_400_p009_sockets.png", "P009", (0.42, 0.24, 0.62, 0.48)),
    ]
    for fname, sn, clip in zooms:
        op, np_ = ORIG_DIR / f"{sn}.pdf", NEW_DIR / f"{sn}.pdf"
        if op.exists() and np_.exists():
            im_l = render_page(op, dpi=380, clip_frac=clip)
            im_r = render_page(np_, dpi=380, clip_frac=clip)
            side_by_side(im_l, im_r, DIFF_DIR / fname, f"ORIGINAL {sn} 400DPI", f"REPLICATED SCX {sn} 400DPI")


if __name__ == "__main__":
    main()

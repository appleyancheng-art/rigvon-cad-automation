"""Generic Visual QA Renderer for Rigvon 沈晨笑标准版 (v3.0).

Renders every exported ISO A3 PDF page at 180 DPI plus high-resolution 360–450 DPI
microscope crops of key regions (P001 cabinet, P002 system joints, P003-P006 floorplan core)
so any AI agent (Antigravity / Codex / Claude / Doubao) MUST visually inspect results before delivery.

Usage:
  uv run --with pymupdf python3 engine/qa_render.py --pdf-dir <dir> --out-dir <qa_dir>
  uv run --with pymupdf python3 engine/qa_render.py --merged-pdf <file.pdf> --out-dir <qa_dir>
"""
from __future__ import annotations

import argparse
import json
from scx_bases import file_hash
import re
from pathlib import Path
import pymupdf


DEFAULT_ZOOM_CROPS: dict[str, list[tuple[str, tuple[float, float, float, float], int]]] = {
    "P001": [("zoom_P001_cabinet.png", (0.24, 0.16, 0.68, 0.74), 400)],
    "P002": [
        ("zoom_P002_left_power_K.png", (0.06, 0.045, 0.62, 0.64), 450),
        ("zoom_P002_summary.png", (0.015, 0.865, 0.60, 0.978), 450),
        ("zoom_P002_right_devices.png", (0.55, 0.52, 0.85, 0.92), 450),
    ],
    "P003": [("zoom_P003_plan_core.png", (0.28, 0.18, 0.78, 0.82), 360)],
    "P004": [("zoom_P004_power_core.png", (0.30, 0.24, 0.80, 0.76), 420)],
    "P005": [("zoom_P005_lighting_core.png", (0.30, 0.22, 0.78, 0.78), 400)],
    "P006": [("zoom_P006_led_core.png", (0.28, 0.22, 0.78, 0.78), 400)],
    "P007": [("zoom_P007_wood.png", (0.30, 0.22, 0.78, 0.78), 400)],
    "P008": [("zoom_P008_dimensions.png", (0.30, 0.22, 0.78, 0.78), 450)],
}


def validate_roles(pages, roles):
    if roles is not None and (not isinstance(roles, dict) or set(roles) != set(pages)
                              or any(v not in (*DEFAULT_ZOOM_CROPS, "P000", "NETWORK", "SOCKETS")
                                     for v in roles.values())):
        raise ValueError("F08: invalid sheet role map")


def stale_qa(folder, written):
    """Only retire known output names. Leave manual crops and previews alone."""
    if folder.is_symlink():
        raise ValueError("B06: linked QA folder")
    suffixes = {name[10:] for group in DEFAULT_ZOOM_CROPS.values() for name, _, _ in group}
    current = {p.name for p in written}
    return [p for p in sorted(folder.glob("*.png")) if p.name not in current
            and ((re.match(r"zoom_P[0-9]{3}_", p.name) and p.name[10:] in suffixes) or re.fullmatch(r"(?:P[0-9]{3}_full|zoom_P[0-9]{3}_network)\.png", p.name))
            and p.is_file() and not p.is_symlink()]


def _finish(folder, written):
    from scx_delivery import publish_set
    if written and all(isinstance(p, Path) for p in written):
        obsolete = stale_qa(folder, written)
        if obsolete:
            publish_set(folder, [], lambda: None, retire=obsolete)
    return written


def _render(page, sno, out_dir, dpi, network=False, role=None):
    full = out_dir / f"{sno}_full.png"
    if out_dir.is_symlink() or full.is_symlink():
        raise ValueError("B06: linked QA image")
    page.get_pixmap(dpi=dpi).save(full)
    yield full
    crops = DEFAULT_ZOOM_CROPS.get(role or sno, [])
    if role == "NETWORK" or (role is None and network):
        crops = [(f"zoom_{sno}_network.png", (0.26, 0.18, 0.80, 0.82), 450)]
    for name, (a, b, c, d), zoom in crops:
        w, h = page.rect.width, page.rect.height
        path = out_dir / name.replace(role or sno, sno, 1)
        if path.is_symlink():
            raise ValueError("B06: linked QA crop")
        page.get_pixmap(dpi=zoom, clip=pymupdf.Rect(w*a, h*b, w*c, h*d)).save(path)
        yield path


def render_qa_from_pdf_dir(pdf_dir, out_dir, dpi=180, *, pages=None, network_page=None, roles=None):
    out_dir.mkdir(parents=True, exist_ok=True)
    record = None
    if pages is None:
        listing = pdf_dir / ".scx-pages.json"
        if not listing.is_file() or listing.is_symlink():
            raise ValueError("F08: select a verified batch directory or use the bookmarked merged PDF")
        record = json.loads(listing.read_text())
        pages, network_page = record["pages"], record.get("network")
        roles = record.get("roles")
    if not pages or len(set(pages)) != len(pages) or any(not re.fullmatch("P[0-9]{3}", p) for p in pages):
        raise ValueError("F08: invalid page list")
    validate_roles(pages, roles)
    if record and [file_hash(pdf_dir / f"{p}.pdf") for p in pages] != record["hashes"]:
        raise ValueError("F08: changed page after publication")
    net_pages = (
        set(network_page)
        if isinstance(network_page, (list, tuple, set))
        else ({network_page} if network_page else set())
    )
    written = []
    for sno in pages:
        with pymupdf.open(pdf_dir / f"{sno}.pdf") as doc:
            if len(doc) != 1 or not doc.is_pdf or doc.is_repaired:
                raise ValueError(f"F08: invalid single sheet {sno}")
            written.extend(_render(doc[0], sno, out_dir, dpi, sno in net_pages, (roles or {}).get(sno)))
    return _finish(out_dir, written)


def _bookmark_role(title):
    """Recover standard villa roles from older merged sheets lacking metadata."""
    description = title.partition(" ")[2]
    if description.startswith("KNX模块排布图"):
        return "P001"
    if description == "KNX全宅系统图":
        return "P002"
    if not description.startswith("[") or "] " not in description:
        return None
    labels = {"KNX设备布线图": "P003", "照明电源布线图": "P004", "灯具布线图": "P005",
              "吊顶灯带布线图": "P006", "木作灯带布线图": "P007", "灯具定位图": "P008",
              "网络监控弱电布线图": "NETWORK", "插座布置图": "SOCKETS"}
    return labels.get(description.partition("] ")[2])


def render_qa_from_merged(merged_pdf, out_dir, dpi=180):
    out_dir.mkdir(parents=True, exist_ok=True)
    written, seen = [], set()
    with pymupdf.open(merged_pdf) as doc:
        toc = doc.get_toc()
        if not doc.is_pdf or doc.is_repaired or not toc or len(doc) != len(toc):
            raise ValueError("F08: merged PDF requires one bookmark per sheet")
        for idx, (level, title, number) in enumerate(toc, 1):
            code = title.split(" ", 1)[0]
            if level != 1 or number != idx or not re.fullmatch("P[0-9]{3}", code) or code in seen:
                raise ValueError("F08: wrong or duplicate sheet bookmark")
            seen.add(code)
        keywords = (doc.metadata or {}).get("keywords") or ""
        roles = json.loads(keywords.removeprefix("scx-pages:")) if keywords.startswith("scx-pages:") else None
        validate_roles(seen, roles)
        for idx, (_, title, _) in enumerate(toc):
            sno = title.split(" ", 1)[0]
            role = roles[sno] if roles else _bookmark_role(title)
            written.extend(_render(doc[idx], sno, out_dir, dpi, "网络" in title, role))
    return _finish(out_dir, written)


def main() -> None:
    ap = argparse.ArgumentParser(description="Render 180-DPI full sheets and 360–450 DPI zooms for Rigvon CAD QA.")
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

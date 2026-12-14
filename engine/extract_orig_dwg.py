"""Generic Client Renovation DWG Inspector & Thin-Base Extractor (Rigvon SCX Standard v3.0).

Works on ANY Mac + AutoCAD 2024/2025/2026 with ZERO project-specific hardcoded coordinates!

Workflow for ANY new client project:
  Step 1 (--inspect):
    uv run --with "mcp>=1.2,<2" --with pyproj --with pillow python3 engine/extract_orig_dwg.py \\
        --inspect /path/to/client_orig.dwg --out-dir ./work/extracted
    -> Opens a read-only temp copy of the DWG in AutoCAD, dumps Modelspace geometry,
       auto-clusters disconnected drawing sheets/views (Floor Plan, Ceiling Plan, Elec Plan...),
       and renders `dwg_overview_clusters.png` + `clusters.json` with exact world bounds!

  Step 2 (--extract):
    uv run --with "mcp>=1.2,<2" --with pyproj --with pillow python3 engine/extract_orig_dwg.py \\
        --extract /path/to/client_orig.dwg --cluster 0 --name plan --out-dir ./work/extracted
    (or pass `--window xmin,ymin,xmax,ymax` directly)
    -> Exports:
       * `<name>_grey.lsp`  (normalized 0.05mm thin greyscale base block entities: SCX-底图-灰阶, (370 . 5))
       * `<name>_color.lsp` (normalized 0.09mm P008 color ceiling base: (370 . 9))
       * `<name>_meta.json` (exact orig center `(cx, cy)`, width/height, extracted room text labels, segments)
       * `<name>_grid.png`  (high-resolution coordinate-grid map with 1000mm major / 500mm minor ticks &
                             exact plan-relative `(rx, ry)` rulers so any AI agent can read REAL coordinates!)
"""
from __future__ import annotations

import argparse
import json
import math
import os
import re
import shutil
import sys
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))

STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)


def _lsp_str(s: str) -> str:
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _load_font(size: int = 16):
    for fp in (
        "/System/Library/Fonts/Supplemental/Arial Unicode.ttf",
        "/Library/Fonts/Arial Unicode.ttf",
        "/System/Library/Fonts/PingFang.ttc",
        "/System/Library/Fonts/STHeiti Medium.ttc",
    ):
        if Path(fp).exists():
            try:
                return ImageFont.truetype(fp, size)
            except Exception:
                continue
    return ImageFont.load_default()


def _dump_dwg_via_autocad(dwg_path: Path, out_tsv: Path) -> None:
    """Open a read-only copy of client DWG in AutoCAD and dump ALL Modelspace geometry to TSV.

    Expands 1-level INSERT blocks into world coordinates if needed? For speed and fidelity,
    exports LINE, LWPOLYLINE, CIRCLE, ARC, TEXT, MTEXT, INSERT with bounding coordinates.
    """
    os.environ["ACMCP_KEEP_FOCUS"] = "1"
    import server  # noqa: E402

    work_copy = STAGES / f"_inspect_{dwg_path.stem[:24]}.dwg"
    shutil.copy2(dwg_path, work_copy)
    os.chmod(work_copy, 0o644)

    print(f"Opening read-only copy in AutoCAD: {work_copy.name} ...")
    server.autocad_target(str(work_copy))
    time.sleep(0.6)

    tsv_s = str(out_tsv).replace("\\", "/")
    dump_lsp = f"""
    (setvar "CMDECHO" 0)
    (defun _s (_v) (rtos _v 2 2))
    (defun _clean (_str)
      (if (not _str) ""
        (vl-string-translate "\\t\\r\\n" "   " _str)))
    (setq _ss (ssget "_X" '((410 . "Model"))) _i 0 _n 0 _f (open "{tsv_s}" "w"))
    (if _ss
      (while (< _i (sslength _ss))
        (setq _en (ssname _ss _i) _e (entget _en) _t (cdr (assoc 0 _e)) _lay (cdr (assoc 8 _e)))
        (setq _col (if (assoc 62 _e) (cdr (assoc 62 _e)) 256))
        (if (/= (cond ((cdr (assoc 60 _e))) (0)) 1)
        (cond
          ((= _t "LINE")
           (setq _p1 (cdr (assoc 10 _e)) _p2 (cdr (assoc 11 _e)))
           (princ (strcat "LINE\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" (_s (car _p2)) "," (_s (cadr _p2)) "\\n") _f)
           (setq _n (1+ _n)))
          ((= _t "LWPOLYLINE")
           (setq _closed (if (= 1 (logand 1 (if (assoc 70 _e) (cdr (assoc 70 _e)) 0))) "1" "0") _pts "")
           (foreach _g _e
             (if (= (car _g) 10)
               (setq _pts (strcat _pts (if (= _pts "") "" ";") (_s (cadr _g)) "," (_s (caddr _g))))))
           (if (/= _pts "")
             (progn
               (princ (strcat "LWPOLYLINE\\t" _lay "\\t" (itoa _col) "\\t" _closed "\\t" _pts "\\n") _f)
               (setq _n (1+ _n)))))
          ((= _t "CIRCLE")
           (setq _p1 (cdr (assoc 10 _e)) _r (cdr (assoc 40 _e)))
           (princ (strcat "CIRCLE\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" (_s _r) "\\n") _f)
           (setq _n (1+ _n)))
          ((= _t "ARC")
           (setq _p1 (cdr (assoc 10 _e)) _r (cdr (assoc 40 _e)) _a1 (cdr (assoc 50 _e)) _a2 (cdr (assoc 51 _e)))
           (princ (strcat "ARC\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" (_s _r) "\\t" (_s _a1) "\\t" (_s _a2) "\\n") _f)
           (setq _n (1+ _n)))
          ((or (= _t "TEXT") (= _t "MTEXT"))
           (setq _p1 (cdr (assoc 10 _e)) _h (if (assoc 40 _e) (cdr (assoc 40 _e)) 150.0) _txt (_clean (cdr (assoc 1 _e))))
           (princ (strcat _t "\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" (_s _h) "\\t" _txt "\\n") _f)
           (setq _n (1+ _n)))
          ((= _t "INSERT")
           (setq _p1 (cdr (assoc 10 _e)) _bn (cdr (assoc 2 _e)))
           (setq _sx (if (assoc 41 _e) (cdr (assoc 41 _e)) 1.0))
           (setq _sy (if (assoc 42 _e) (cdr (assoc 42 _e)) 1.0))
           (setq _rot (if (assoc 50 _e) (cdr (assoc 50 _e)) 0.0))
           ;; Expand 1-level block geometry FIRST so we also capture real geometry bbox for remote-basepoint blocks!
           (setq _bdef (tblobjname "BLOCK" _bn) _has_gb nil _gx1 1e18 _gy1 1e18 _gx2 -1e18 _gy2 -1e18)
           (if (and _bdef (= (abs _sx) (abs _sy)) (< (abs _sx) 100.0))
             (progn
               (setq _cs (cos _rot) _sn (sin _rot) _bx0 (car _p1) _by0 (cadr _p1) _be (entnext _bdef) _bc 0)
               (while (and _be (< _bc 250))
                 (setq _bed (entget _be) _bt (cdr (assoc 0 _bed)))
                 (if (/= (cond ((cdr (assoc 60 _bed))) (0)) 1)
                 (cond
                   ((= _bt "LINE")
                    (setq _q1 (cdr (assoc 10 _bed)) _q2 (cdr (assoc 11 _bed)))
                    (setq _x1 (+ _bx0 (- (* (car _q1) _sx _cs) (* (cadr _q1) _sy _sn)))
                          _y1 (+ _by0 (+ (* (car _q1) _sx _sn) (* (cadr _q1) _sy _cs)))
                          _x2 (+ _bx0 (- (* (car _q2) _sx _cs) (* (cadr _q2) _sy _sn)))
                          _y2 (+ _by0 (+ (* (car _q2) _sx _sn) (* (cadr _q2) _sy _cs))))
                    (setq _has_gb T _gx1 (min _gx1 _x1 _x2) _gy1 (min _gy1 _y1 _y2) _gx2 (max _gx2 _x1 _x2) _gy2 (max _gy2 _y1 _y2))
                    (princ (strcat "LINE\\t" _lay "\\t" (itoa _col) "\\t" (_s _x1) "," (_s _y1) "\\t" (_s _x2) "," (_s _y2) "\\n") _f)
                    (setq _n (1+ _n)))
                   ((= _bt "CIRCLE")
                    (setq _q1 (cdr (assoc 10 _bed)) _br (* (cdr (assoc 40 _bed)) (abs _sx)))
                    (setq _x1 (+ _bx0 (- (* (car _q1) _sx _cs) (* (cadr _q1) _sy _sn)))
                          _y1 (+ _by0 (+ (* (car _q1) _sx _sn) (* (cadr _q1) _sy _cs))))
                    (setq _has_gb T _gx1 (min _gx1 (- _x1 _br)) _gy1 (min _gy1 (- _y1 _br)) _gx2 (max _gx2 (+ _x1 _br)) _gy2 (max _gy2 (+ _y1 _br)))
                    (princ (strcat "CIRCLE\\t" _lay "\\t" (itoa _col) "\\t" (_s _x1) "," (_s _y1) "\\t" (_s _br) "\\n") _f)
                    (setq _n (1+ _n)))
                   ((= _bt "LWPOLYLINE")
                    (setq _bcl (if (= 1 (logand 1 (if (assoc 70 _bed) (cdr (assoc 70 _bed)) 0))) "1" "0") _bpts "")
                    (foreach _bg _bed
                      (if (= (car _bg) 10)
                        (progn
                          (setq _lx (car (cdr _bg)) _ly (cadr (cdr _bg)))
                          (setq _wx (+ _bx0 (- (* _lx _sx _cs) (* _ly _sy _sn)))
                                _wy (+ _by0 (+ (* _lx _sx _sn) (* _ly _sy _cs))))
                          (setq _has_gb T _gx1 (min _gx1 _wx) _gy1 (min _gy1 _wy) _gx2 (max _gx2 _wx) _gy2 (max _gy2 _wy))
                          (setq _bpts (strcat _bpts (if (= _bpts "") "" ";") (_s _wx) "," (_s _wy))))))
                    (if (/= _bpts "")
                      (progn
                        (princ (strcat "LWPOLYLINE\\t" _lay "\\t" (itoa _col) "\\t" _bcl "\\t" _bpts "\\n") _f)
                        (setq _n (1+ _n)))))
                 ))
                 (setq _be (entnext _be) _bc (1+ _bc)))))
           (setq _gb_s (if _has_gb (strcat (_s _gx1) "," (_s _gy1) "," (_s _gx2) "," (_s _gy2)) ""))
           (princ (strcat "INSERT\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" _bn "\\t" (_s _sx) "," (_s _sy) "," (_s _rot) "\\t" _gb_s "\\n") _f)
           (setq _n (1+ _n)))
          ((member _t '("IMAGE" "OLE2FRAME" "SPLINE" "ELLIPSE" "HATCH" "SOLID" "3DFACE" "WIPEOUT"))
           ;; Capture non-standard / raster / camera / spline icons so NOTHING silently vanishes!
           (setq _ox1 1e18 _oy1 1e18 _ox2 -1e18 _oy2 -1e18 _ohas nil)
           (if (= _t "IMAGE")
             (progn
               (setq _ip (cdr (assoc 10 _e)) _u (cdr (assoc 11 _e)) _v (cdr (assoc 12 _e)) _sz (cdr (assoc 13 _e)))
               (if (and _ip _u _v _sz)
                 (progn
                   (setq _w1 (* (car _u) (car _sz)) _w2 (* (cadr _u) (car _sz))
                         _h1 (* (car _v) (cadr _sz)) _h2 (* (cadr _v) (cadr _sz)))
                   (setq _c0x (car _ip) _c0y (cadr _ip)
                         _c1x (+ _c0x _w1) _c1y (+ _c0y _w2)
                         _c2x (+ _c0x _h1) _c2y (+ _c0y _h2)
                         _c3x (+ _c0x _w1 _h1) _c3y (+ _c0y _w2 _h2))
                   (setq _ox1 (min _c0x _c1x _c2x _c3x) _oy1 (min _c0y _c1y _c2y _c3y)
                         _ox2 (max _c0x _c1x _c2x _c3x) _oy2 (max _c0y _c1y _c2y _c3y) _ohas T))))
             (foreach _og _e
               (if (and (member (car _og) '(10 11 12 13 14)) (listp (cdr _og)) (>= (length (cdr _og)) 2))
                 (progn
                   (setq _px (car (cdr _og)) _py (cadr (cdr _og)))
                   (if (and (numberp _px) (numberp _py))
                     (setq _ox1 (min _ox1 _px) _oy1 (min _oy1 _py) _ox2 (max _ox2 _px) _oy2 (max _oy2 _py) _ohas T))))))
           (if _ohas
             (progn
               (princ (strcat "OTHER\\t" _lay "\\t" (itoa _col) "\\t" _t "\\t" (_s _ox1) "," (_s _oy1) "," (_s _ox2) "," (_s _oy2) "\\n") _f)
               (setq _n (1+ _n)))))
        ))
        (setq _i (1+ _i))))
    (close _f)
    (strcat "dumped=" (itoa _n))
    """
    res = server.run_lisp(dump_lsp, timeout=300)
    print("AutoCAD dump result:", res)

    # Cleanly close temp inspection copy without modifying original DWG
    try:
        server.run_lisp('(command "_.CLOSE" "_N")', timeout=15)
    except Exception:
        pass
    work_copy.unlink(missing_ok=True)


def _parse_tsv(tsv_path: Path) -> list[dict]:
    ents: list[dict] = []
    raw = tsv_path.read_bytes()
    text = None
    for enc in ("utf-8", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        text = raw.decode("utf-8", errors="replace")

    for ln in text.splitlines():
        cols = ln.split("\t")
        if len(cols) < 5:
            continue
        et, lay = cols[0], cols[1]
        try:
            col = int(cols[2])
        except ValueError:
            col = 256
        try:
            if et == "LINE":
                x1, y1 = map(float, cols[3].split(","))
                x2, y2 = map(float, cols[4].split(","))
                if math.hypot(x2 - x1, y2 - y1) > 1e6:
                    continue
                ents.append({"t": "LINE", "lay": lay, "col": col, "pts": [(x1, y1), (x2, y2)],
                             "bbox": (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))})
            elif et == "LWPOLYLINE":
                closed = cols[3] == "1"
                pts = [tuple(map(float, p.split(","))) for p in cols[4].split(";") if "," in p]
                if len(pts) < 2:
                    continue
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                if max(xs) - min(xs) > 1e6 or max(ys) - min(ys) > 1e6:
                    continue
                ents.append({"t": "LWPOLYLINE", "lay": lay, "col": col, "closed": closed, "pts": pts,
                             "bbox": (min(xs), min(ys), max(xs), max(ys))})
            elif et == "CIRCLE":
                cx, cy = map(float, cols[3].split(","))
                r = float(cols[4])
                if r <= 0 or r > 5e4:
                    continue
                ents.append({"t": "CIRCLE", "lay": lay, "col": col, "c": (cx, cy), "r": r,
                             "bbox": (cx - r, cy - r, cx + r, cy + r)})
            elif et == "ARC":
                cx, cy = map(float, cols[3].split(","))
                r = float(cols[4])
                a1, a2 = float(cols[5]), float(cols[6])
                if r <= 0 or r > 5e4:
                    continue
                ents.append({"t": "ARC", "lay": lay, "col": col, "c": (cx, cy), "r": r, "a1": a1, "a2": a2,
                             "bbox": (cx - r, cy - r, cx + r, cy + r)})
            elif et in ("TEXT", "MTEXT"):
                x, y = map(float, cols[3].split(","))
                h = float(cols[4])
                txt = cols[5] if len(cols) > 5 else ""
                # Strip common MTEXT formatting codes like {\f...;text}
                clean_txt = re.sub(r"\\P", " ", txt)
                clean_txt = re.sub(r"\\[A-Za-z][^;]*;", "", clean_txt)
                clean_txt = clean_txt.replace("{", "").replace("}", "").strip()
                if clean_txt:
                    ents.append({"t": et, "lay": lay, "col": col, "c": (x, y), "h": h, "txt": clean_txt,
                                 "bbox": (x, y, x, y)})
            elif et == "INSERT":
                x, y = map(float, cols[3].split(","))
                bn = cols[4].strip()
                rot = 0.0
                if len(cols) > 5 and "," in cols[5]:
                    parts = cols[5].split(",")
                    if len(parts) >= 3:
                        rot = float(parts[2])
                bbox = (x, y, x, y)
                gc = (x, y)
                if len(cols) > 6 and cols[6].count(",") == 3:
                    gx1, gy1, gx2, gy2 = map(float, cols[6].split(","))
                    if (gx2 - gx1) < 50000 and (gy2 - gy1) < 50000:
                        bbox = (gx1, gy1, gx2, gy2)
                        gc = (0.5 * (gx1 + gx2), 0.5 * (gy1 + gy2))
                ents.append({"t": "INSERT", "lay": lay, "col": col, "c": gc, "insert_pt": (x, y), "bn": bn, "rot": rot,
                             "bbox": bbox})
            elif et == "OTHER":
                otype = cols[3].strip()
                ox1, oy1, ox2, oy2 = map(float, cols[4].split(","))
                if (ox2 - ox1) > 1e6 or (oy2 - oy1) > 1e6:
                    continue
                ents.append({"t": "OTHER", "otype": otype, "lay": lay, "col": col,
                             "c": (0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)),
                             "bbox": (ox1, oy1, ox2, oy2)})
        except Exception:
            continue
    return ents


def _cluster_views(ents: list[dict], cell_size: float = 3500.0, min_entities: int = 80) -> list[dict]:
    """Grid-based connected-component clustering to detect separate floorplan/ceiling views in Modelspace."""
    grid: dict[tuple[int, int], list[int]] = {}
    for idx, e in enumerate(ents):
        x1, y1, x2, y2 = e["bbox"]
        # Skip huge outer borders (>80m) when building density grid
        if (x2 - x1) > 80000 or (y2 - y1) > 80000:
            continue
        cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
        key = (int(math.floor(cx / cell_size)), int(math.floor(cy / cell_size)))
        grid.setdefault(key, []).append(idx)

    visited: set[tuple[int, int]] = set()
    clusters: list[dict] = []
    for cell in list(grid.keys()):
        if cell in visited:
            continue
        stack = [cell]
        visited.add(cell)
        comp_indices: list[int] = []
        while stack:
            gx, gy = stack.pop()
            comp_indices.extend(grid.get((gx, gy), []))
            for dx in (-1, 0, 1):
                for dy in (-1, 0, 1):
                    nb = (gx + dx, gy + dy)
                    if nb in grid and nb not in visited:
                        visited.add(nb)
                        stack.append(nb)
        if len(comp_indices) < min_entities:
            continue
        xs1 = [ents[i]["bbox"][0] for i in comp_indices]
        ys1 = [ents[i]["bbox"][1] for i in comp_indices]
        xs2 = [ents[i]["bbox"][2] for i in comp_indices]
        ys2 = [ents[i]["bbox"][3] for i in comp_indices]
        x1, y1, x2, y2 = min(xs1), min(ys1), max(xs2), max(ys2)
        w, h = x2 - x1, y2 - y1
        if w < 1500 or h < 1500:
            continue
        # Collect top readable Chinese titles inside this cluster
        sample_texts = []
        for i in comp_indices:
            if ents[i]["t"] in ("TEXT", "MTEXT"):
                t = ents[i]["txt"]
                if 2 <= len(t) <= 24 and any(k in t for k in ("平面", "顶面", "天花", "灯", "布置", "插座", "强电", "弱电", "客厅", "主卧", "餐厅", "厨房")):
                    if t not in sample_texts:
                        sample_texts.append(t)
        clusters.append({
            "count": len(comp_indices),
            "bbox": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
            "center": [round(0.5 * (x1 + x2), 1), round(0.5 * (y1 + y2), 1)],
            "size": [round(w, 1), round(h, 1)],
            "keywords": sample_texts[:10],
        })

    clusters.sort(key=lambda c: -c["count"])
    for idx, c in enumerate(clusters):
        c["id"] = idx
    return clusters


def _render_overview(ents: list[dict], clusters: list[dict], out_png: Path) -> None:
    if not clusters:
        print("No drawing clusters detected.")
        return
    xmin = min(c["bbox"][0] for c in clusters) - 2000
    ymin = min(c["bbox"][1] for c in clusters) - 2000
    xmax = max(c["bbox"][2] for c in clusters) + 2000
    ymax = max(c["bbox"][3] for c in clusters) + 2000
    W, H = 2200, 1400
    margin = 80
    scale = min((W - 2 * margin) / max(1.0, xmax - xmin), (H - 2 * margin) / max(1.0, ymax - ymin))

    def tp(x: float, y: float) -> tuple[float, float]:
        return (margin + (x - xmin) * scale, H - margin - (y - ymin) * scale)

    im = Image.new("RGB", (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    f_lbl = _load_font(22)
    f_sub = _load_font(15)

    for e in ents:
        ex1, ey1, ex2, ey2 = e["bbox"]
        if ex2 < xmin or ex1 > xmax or ey2 < ymin or ey1 > ymax:
            continue
        if e["t"] == "LINE":
            dr.line([tp(*e["pts"][0]), tp(*e["pts"][1])], fill=(150, 150, 150), width=1)
        elif e["t"] == "LWPOLYLINE":
            p_scr = [tp(x, y) for x, y in e["pts"]]
            if e.get("closed"):
                p_scr.append(p_scr[0])
            dr.line(p_scr, fill=(150, 150, 150), width=1)

    for c in clusters[:16]:
        x1, y1, x2, y2 = c["bbox"]
        p1, p2 = tp(x1, y2), tp(x2, y1)
        dr.rectangle([p1[0], p1[1], p2[0], p2[1]], outline=(220, 30, 30), width=3)
        tag = f"#{c['id']} ({c['size'][0]:.0f}x{c['size'][1]:.0f}mm, n={c['count']})"
        dr.rectangle([p1[0], max(4, p1[1] - 32), p1[0] + 440, p1[1]], fill=(255, 240, 240), outline=(220, 30, 30))
        dr.text((p1[0] + 6, max(6, p1[1] - 28)), tag, fill=(200, 0, 0), font=f_lbl)
        if c["keywords"]:
            dr.text((p1[0] + 6, p1[1] + 6), " / ".join(c["keywords"][:4]), fill=(20, 80, 180), font=f_sub)

    im.save(out_png)
    print(f"Saved cluster overview map -> {out_png}")


def _crop_window_to_walls(
    ents: list[dict],
    window: tuple[float, float, float, float],
    margin: float = 650.0,
) -> tuple[float, float, float, float]:
    """Trim huge outer client titleblock frames by tightening window to architectural wall/core layers."""
    x1, y1, x2, y2 = window
    w, h = x2 - x1, y2 - y1
    wall_kw = ("wall", "墙", "建筑", "stru", "柱", "门", "窗", "d-wall", "a-wall", "pub_walls")
    wall_boxes: list[tuple[float, float, float, float]] = []
    for e in ents:
        if e["t"] not in ("LINE", "LWPOLYLINE"):
            continue
        ex1, ey1, ex2, ey2 = e["bbox"]
        ecx, ecy = 0.5 * (ex1 + ex2), 0.5 * (ey1 + ey2)
        if not (x1 <= ecx <= x2 and y1 <= ecy <= y2):
            continue
        if (ex2 - ex1) > min(18000.0, w * 0.85) or (ey2 - ey1) > min(18000.0, h * 0.85):
            continue
        lay_l = e["lay"].lower()
        if any(k in lay_l for k in wall_kw):
            wall_boxes.append((ex1, ey1, ex2, ey2))
    if len(wall_boxes) >= 12:
        nx1 = min(b[0] for b in wall_boxes) - margin
        ny1 = min(b[1] for b in wall_boxes) - margin
        nx2 = max(b[2] for b in wall_boxes) + margin
        ny2 = max(b[3] for b in wall_boxes) + margin
        if (nx2 - nx1) >= 2000.0 and (ny2 - ny1) >= 2000.0:
            print(f"   [--crop-walls] Cropped outer frame {w:.0f}x{h:.0f}mm -> walls {nx2-nx1:.0f}x{ny2-ny1:.0f}mm ({len(wall_boxes)} wall entities)")
            return (max(x1, nx1), max(y1, ny1), min(x2, nx2), min(y2, ny2))
    return window


def _extract_window(
    ents: list[dict],
    window: tuple[float, float, float, float],
    name: str,
    out_dir: Path,
    crop_walls: bool = False,
    exclude_layers: list[str] | None = None,
    keep_orig_icons: bool = False,
) -> None:
    if crop_walls:
        window = _crop_window_to_walls(ents, window)
    x1, y1, x2, y2 = window
    cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    w, h = x2 - x1, y2 - y1
    excl_pats = [p.strip().lower() for p in (exclude_layers or []) if p.strip()]

    def _is_excluded(lay: str) -> bool:
        if not excl_pats:
            return False
        ll = lay.lower()
        return any(pat in ll for pat in excl_pats)

    def _in_win(e: dict) -> bool:
        ex1, ey1, ex2, ey2 = e["bbox"]
        ecx, ecy = 0.5 * (ex1 + ex2), 0.5 * (ey1 + ey2)
        return (x1 <= ecx <= x2 and y1 <= ecy <= y2 and (ex2 - ex1) <= w * 1.25 and (ey2 - ey1) <= h * 1.25)

    sub_all = [e for e in ents if _in_win(e)]
    sub = [e for e in sub_all if not _is_excluded(e["lay"])]
    if excl_pats:
        print(f"   [--exclude-layers] Stripped {len(sub_all) - len(sub)} entities matching {excl_pats}")
    print(f"Window [{x1:.0f},{y1:.0f}]..[{x2:.0f},{y2:.0f}] -> {len(sub)} entities, size={w:.0f}x{h:.0f}mm, center=({cx:.1f},{cy:.1f})")

    def _write_base_lsp(dst: Path, col_solid: int, col_dashed: int, lw_code: int) -> None:
        lines: list[str] = ['(if (not _base_ss) (setq _base_ss (ssadd)))']
        for e in sub:
            t = e["t"]
            c_use = col_dashed if e["col"] in (8, 9, 250, 251, 252, 253) else col_solid
            if t == "LINE":
                (ax, ay), (bx, by) = e["pts"]
                lines.append(
                    f'(if (entmake \'((0 . "LINE") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_code}) '
                    f'(100 . "AcDbLine") (10 {ax:.2f} {ay:.2f} 0.0) (11 {bx:.2f} {by:.2f} 0.0))) (ssadd (entlast) _base_ss))'
                )
            elif t == "LWPOLYLINE":
                pts = e["pts"]
                v_str = " ".join(f"(10 {px:.2f} {py:.2f})" for px, py in pts)
                fl = 1 if e.get("closed") else 0
                lines.append(
                    f'(if (entmake \'((0 . "LWPOLYLINE") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_code}) '
                    f'(100 . "AcDbPolyline") (90 . {len(pts)}) (70 . {fl}) (43 . 0.0) {v_str})) (ssadd (entlast) _base_ss))'
                )
            elif t == "CIRCLE":
                (px, py), r = e["c"], e["r"]
                lines.append(
                    f'(if (entmake \'((0 . "CIRCLE") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_code}) '
                    f'(100 . "AcDbCircle") (10 {px:.2f} {py:.2f} 0.0) (40 . {r:.2f}))) (ssadd (entlast) _base_ss))'
                )
            elif t == "ARC":
                (px, py), r, a1, a2 = e["c"], e["r"], e["a1"], e["a2"]
                lines.append(
                    f'(if (entmake \'((0 . "ARC") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_code}) '
                    f'(100 . "AcDbCircle") (10 {px:.2f} {py:.2f} 0.0) (40 . {r:.2f}) '
                    f'(100 . "AcDbArc") (50 . {a1:.5f}) (51 . {a2:.5f}))) (ssadd (entlast) _base_ss))'
                )
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")

    grey_lsp = out_dir / f"{name}_grey.lsp"
    color_lsp = out_dir / f"{name}_color.lsp"
    _write_base_lsp(grey_lsp, col_solid=8, col_dashed=252, lw_code=5)     # 0.05mm ultra-thin grey base!
    _write_base_lsp(color_lsp, col_solid=8, col_dashed=252, lw_code=9)    # v3.2 #04: crisp grey 0.09mm P008 base (NEVER bright yellow ACI 40!)

    # Normalized relative segments + structural wall segments (v3.3 panel wall-flush snap) + exact candidates
    rel_segs: list[list[float]] = []
    wall_segs: list[list[float]] = []
    texts: list[dict] = []
    inserts: list[dict] = []
    circle_lights: list[dict] = []
    other_objects: list[dict] = []
    orig_icon_boxes: list[dict] = []
    for e in sub:
        ll = e["lay"].lower()
        is_wall_lay = any(k in ll for k in ("wall", "墙", "colu", "柱", "平面布置"))
        if e["t"] == "LINE":
            (ax, ay), (bx, by) = e["pts"]
            seg = [round(ax - cx, 1), round(ay - cy, 1), round(bx - cx, 1), round(by - cy, 1)]
            rel_segs.append(seg)
            if is_wall_lay:
                wall_segs.append(seg)
        elif e["t"] == "LWPOLYLINE":
            pts = e["pts"]
            pairs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if e.get("closed") else [])
            for (ax, ay), (bx, by) in pairs:
                seg = [round(ax - cx, 1), round(ay - cy, 1), round(bx - cx, 1), round(by - cy, 1)]
                rel_segs.append(seg)
                if is_wall_lay:
                    wall_segs.append(seg)
    for e in sub_all:
        if e["t"] in ("TEXT", "MTEXT"):
            tx, ty = e["c"]
            texts.append({"text": e["txt"], "rx": round(tx - cx, 1), "ry": round(ty - cy, 1), "layer": e["lay"]})
        elif e["t"] == "INSERT":
            ix, iy = e["c"]
            bx1, by1, bx2, by2 = e["bbox"]
            hw, hh = round(0.5 * (bx2 - bx1), 1), round(0.5 * (by2 - by1), 1)
            rec = {
                "block": e["bn"], "rx": round(ix - cx, 1), "ry": round(iy - cy, 1),
                "rot": round(e["rot"], 3), "layer": e["lay"], "half_size": [hw, hh],
            }
            inserts.append(rec)
            if keep_orig_icons and 25.0 <= max(hw, hh) <= 900.0:
                orig_icon_boxes.append({"kind": "INSERT", "name": e["bn"], "pt": [rec["rx"], rec["ry"]], "box": [hw, hh, hw, hh], "layer": e["lay"]})
        elif e["t"] == "CIRCLE" and 20.0 <= e["r"] <= 180.0:
            ix, iy = e["c"]
            circle_lights.append({"rx": round(ix - cx, 1), "ry": round(iy - cy, 1), "r": round(e["r"], 1), "layer": e["lay"]})
            if keep_orig_icons:
                rr = round(e["r"], 1)
                orig_icon_boxes.append({"kind": "CIRCLE", "name": "CIRCLE", "pt": [round(ix - cx, 1), round(iy - cy, 1)], "box": [rr, rr, rr, rr], "layer": e["lay"]})
        elif e["t"] == "OTHER":
            ox_, oy_ = e["c"]
            bx1, by1, bx2, by2 = e["bbox"]
            hw, hh = round(0.5 * (bx2 - bx1), 1), round(0.5 * (by2 - by1), 1)
            other_objects.append({
                "type": e["otype"], "layer": e["lay"],
                "rx": round(ox_ - cx, 1), "ry": round(oy_ - cy, 1),
                "bbox_rel": [round(bx1 - cx, 1), round(by1 - cy, 1), round(bx2 - cx, 1), round(by2 - cy, 1)],
                "half_size": [hw, hh],
            })
            if keep_orig_icons and 25.0 <= max(hw, hh) <= 900.0:
                orig_icon_boxes.append({"kind": e["otype"], "name": e["otype"], "pt": [round(ox_ - cx, 1), round(oy_ - cy, 1)], "box": [hw, hh, hw, hh], "layer": e["lay"]})

    # Recommend optimal PLAN_S so the floorplan fits comfortably inside SCX_FRAME_A3 safe canvas (14800 x 14600 mm centered at 14900, 9650)
    rec_scale = round(min(14800.0 / max(1.0, w), 14600.0 / max(1.0, h), 1.15), 3)
    meta = {
        "name": name,
        "window": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
        "orig_center": [round(cx, 1), round(cy, 1)],
        "size_mm": [round(w, 1), round(h, 1)],
        "recommended_plan_scale": rec_scale,
        "recommended_plan_cx": 14900.0,
        "recommended_plan_cy": 9650.0,
        "grey_lsp": str(grey_lsp.resolve()),
        "color_lsp": str(color_lsp.resolve()),
        "entity_count": len(sub),
        "texts": texts,
        "inserts": inserts,
        "circle_lights": circle_lights,
        "other_objects": other_objects,
        "orig_icon_boxes": orig_icon_boxes,
        "segments": rel_segs,
        "wall_segments": wall_segs,
    }
    meta_path = out_dir / f"{name}_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    cand_path = out_dir / f"{name}_candidates.json"
    cand_path.write_text(json.dumps({
        "orig_center": [round(cx, 1), round(cy, 1)],
        "size_mm": [round(w, 1), round(h, 1)],
        "recommended_plan_scale": rec_scale,
        "texts": texts,
        "inserts": inserts,
        "circle_lights": circle_lights,
        "other_objects": other_objects,
        "orig_icon_boxes": orig_icon_boxes,
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    # Render high-resolution coordinate-grid PNG so ANY AI agent can accurately read (rx, ry) mm coordinates!
    W, H = 2200, 1800
    pad_l, pad_r, pad_t, pad_b = 120, 80, 90, 100
    rx_min, rx_max = -0.5 * w - 400, 0.5 * w + 400
    ry_min, ry_max = -0.5 * h - 400, 0.5 * h + 400
    sc = min((W - pad_l - pad_r) / (rx_max - rx_min), (H - pad_t - pad_b) / (ry_max - ry_min))
    ox = pad_l + 0.5 * ((W - pad_l - pad_r) - (rx_max - rx_min) * sc)
    oy = pad_t + 0.5 * ((H - pad_t - pad_b) - (ry_max - ry_min) * sc)

    def tp(rx: float, ry: float) -> tuple[float, float]:
        return (ox + (rx - rx_min) * sc, oy + (ry_max - ry) * sc)

    im = Image.new("RGB", (W, H), (255, 255, 255))
    dr = ImageDraw.Draw(im)
    f_grid = _load_font(15)
    f_txt = _load_font(16)
    f_hdr = _load_font(20)

    # 500mm minor & 1000mm major coordinate grid
    gx0 = int(math.floor(rx_min / 500.0)) * 500
    gx1 = int(math.ceil(rx_max / 500.0)) * 500
    for gx in range(gx0, gx1 + 1, 500):
        px, _ = tp(gx, 0)
        is_maj = (gx % 1000 == 0)
        col = (210, 225, 245) if is_maj else (238, 242, 248)
        dr.line([(px, pad_t), (px, H - pad_b)], fill=col, width=2 if gx == 0 else 1)
        if is_maj:
            dr.text((px - 22, H - pad_b + 8), str(gx), fill=(40, 80, 160), font=f_grid)
            dr.text((px - 22, pad_t - 24), str(gx), fill=(40, 80, 160), font=f_grid)

    gy0 = int(math.floor(ry_min / 500.0)) * 500
    gy1 = int(math.ceil(ry_max / 500.0)) * 500
    for gy in range(gy0, gy1 + 1, 500):
        _, py = tp(0, gy)
        is_maj = (gy % 1000 == 0)
        col = (210, 225, 245) if is_maj else (238, 242, 248)
        dr.line([(pad_l, py), (W - pad_r, py)], fill=col, width=2 if gy == 0 else 1)
        if is_maj:
            dr.text((12, py - 8), str(gy), fill=(40, 80, 160), font=f_grid)

    # Draw architectural geometry
    for ax, ay, bx, by in rel_segs:
        dr.line([tp(ax, ay), tp(bx, by)], fill=(65, 65, 65), width=2)
    for e in sub:
        if e["t"] == "CIRCLE":
            pcx, pcy = tp(e["c"][0] - cx, e["c"][1] - cy)
            rr = max(2.0, e["r"] * sc)
            dr.ellipse([pcx - rr, pcy - rr, pcx + rr, pcy + rr], outline=(200, 100, 20), width=2)

    for obj in other_objects[:120]:
        px, py = tp(obj["rx"], obj["ry"])
        dr.polygon([(px, py - 8), (px + 8, py), (px, py + 8), (px - 8, py)], outline=(150, 30, 200), width=2)
        if obj["type"] in ("IMAGE", "OLE2FRAME"):
            dr.text((px + 10, py - 8), obj["type"], fill=(150, 30, 200), font=f_txt)

    # Draw extracted labels (room names & hints)
    for item in texts[:120]:
        if len(item["text"]) <= 12:
            px, py = tp(item["rx"], item["ry"])
            dr.text((px, py), item["text"], fill=(180, 30, 30), font=f_txt)

    dr.text(
        (pad_l, 16),
        f"{name} Coordinate Grid (Plan-Relative mm, origin=(0,0) @ orig_center=({cx:.0f},{cy:.0f}), size={w:.0f}x{h:.0f}mm, rec PLAN_S={rec_scale})",
        fill=(20, 20, 20),
        font=f_hdr,
    )
    grid_png = out_dir / f"{name}_grid.png"
    im.save(grid_png)
    print(f"Exported: {grey_lsp.name}, {color_lsp.name}, {meta_path.name}, {grid_png.name}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Inspect and extract thin greyscale architectural bases from ANY client DWG.")
    ap.add_argument("--inspect", type=Path, default=None, help="Inspect DWG and render view clusters overview PNG")
    ap.add_argument("--extract", type=Path, default=None, help="Extract a specific window/cluster from DWG")
    ap.add_argument("--tsv", type=Path, default=None, help="Optional cached dump TSV (skips re-opening AutoCAD)")
    ap.add_argument("--cluster", type=int, default=None, help="Cluster ID from clusters.json to extract")
    ap.add_argument("--window", type=str, default=None, help="Manual world bbox xmin,ymin,xmax,ymax")
    ap.add_argument("--name", type=str, default="plan", help="Base name (e.g. 'plan' or 'ceil')")
    ap.add_argument("--crop-walls", action="store_true", help="Auto-crop outer titleblock frame to architectural wall bbox")
    ap.add_argument("--exclude-layers", type=str, default="", help="Comma-separated layer substrings to strip from grey base")
    ap.add_argument("--keep-orig-icons", action="store_true", help="Export measured bounding boxes of original icons for --keep-orig-icons wiring")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    args = ap.parse_args()

    args.out_dir.mkdir(parents=True, exist_ok=True)
    tsv_path = args.tsv or (args.out_dir / "_dwg_dump.tsv")

    dwg = args.inspect or args.extract
    if dwg and not tsv_path.exists():
        _dump_dwg_via_autocad(dwg, tsv_path)
    elif not tsv_path.exists():
        raise SystemExit("Provide --inspect <file.dwg>, --extract <file.dwg>, or an existing --tsv")

    ents = _parse_tsv(tsv_path)
    print(f"Parsed {len(ents)} Modelspace entities from {tsv_path.name}")

    if args.inspect:
        clusters = _cluster_views(ents)
        (args.out_dir / "clusters.json").write_text(json.dumps(clusters, ensure_ascii=False, indent=2), encoding="utf-8")
        _render_overview(ents, clusters, args.out_dir / "dwg_overview_clusters.png")
        for c in clusters[:12]:
            print(f"  Cluster #{c['id']}: size={c['size'][0]:.0f}x{c['size'][1]:.0f}mm  center={c['center']}  bbox={c['bbox']}  n={c['count']}  kw={c['keywords'][:4]}")

    if args.extract or args.cluster is not None or args.window:
        if args.window:
            win = tuple(map(float, args.window.split(",")))
            if len(win) != 4:
                raise SystemExit("--window must be xmin,ymin,xmax,ymax")
        elif args.cluster is not None:
            cfile = args.out_dir / "clusters.json"
            clusters = json.loads(cfile.read_text(encoding="utf-8")) if cfile.exists() else _cluster_views(ents)
            match = [c for c in clusters if c["id"] == args.cluster]
            if not match:
                raise SystemExit(f"Cluster #{args.cluster} not found")
            win = tuple(match[0]["bbox"])
        else:
            raise SystemExit("Specify --cluster <id> or --window xmin,ymin,xmax,ymax")
        excl = [s for s in args.exclude_layers.split(",") if s.strip()] if args.exclude_layers else []
        _extract_window(
            ents, win, args.name, args.out_dir,
            crop_walls=args.crop_walls,
            exclude_layers=excl,
            keep_orig_icons=args.keep_orig_icons,
        )


if __name__ == "__main__":
    main()

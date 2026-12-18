"""Generic Client Renovation DWG Inspector & Thin-Base Extractor (Rigvon SCX Standard v3.0).

Works on ANY Mac + AutoCAD 2024/2025/2026 with ZERO project-specific hardcoded coordinates!

Workflow for ANY new client project:
  Step 1 (--inspect):
    uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 engine/extract_orig_dwg.py \\
        --inspect /path/to/client_orig.dwg --out-dir ./work/extracted
    -> Opens a read-only temp copy of the DWG in AutoCAD, dumps Modelspace geometry,
       auto-clusters disconnected drawing sheets/views (Floor Plan, Ceiling Plan, Elec Plan...),
       and renders `dwg_overview_clusters.png` + `clusters.json` with exact world bounds!

  Step 2 (--extract):
    uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 engine/extract_orig_dwg.py \\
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
import tempfile
import unicodedata
import time
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
sys.path.insert(0, str(ROOT / "engine"))
from scx_bases import (  # noqa: E402
    CLUSTERS, DUMP_META, DUMP_NAME, dwg_source, file_hash, record_hash,
    fitted_scale, structural_layer, verified_dump, unique_icons,
)

STAGES = Path.home() / ".acmcp" / "stages"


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


def _dump_dwg_via_autocad(dwg_path: Path, out_tsv: Path) -> str:
    """Open a read-only copy of client DWG in AutoCAD and dump ALL Modelspace geometry to TSV.

    Expands 1-level INSERT blocks into world coordinates if needed? For speed and fidelity,
    exports LINE, LWPOLYLINE, CIRCLE, ARC, TEXT, MTEXT, INSERT with bounding coordinates.
    """
    import server
    from cad_engine import owned_copy

    with server.session_lease("extract", agent="extract_orig_dwg"), server.batch_focus():
        with owned_copy(server, dwg_path, STAGES, "inspect") as (work, _):
            res = server.run_lisp(_dump_lisp(out_tsv), timeout=300, expected_path=work)
            if server.missing_references():
                raise RuntimeError("A08: unresolved references, verify the source before caching")
            return res


def _dump_lisp(out_tsv: Path) -> str:
    """Build the export program separately so its format can be checked offline."""
    tsv_s = str(out_tsv.resolve()).replace("\\", "/")
    return f"""
    (setvar "CMDECHO" 0)
    (defun _s (_v) (rtos _v 2 8))
    (defun _world_angle (_a)
      (rem (+ (* 4.0 pi) _rot (angle '(0.0 0.0) (list (* _sx (cos _a)) (* _sy (sin _a))))) (* 2.0 pi)))
    (defun _loss (_reason)
      (princ (strcat "LOSS\\t" _lay "\\t0\\t" _reason "\\n") _f)
      (setq _n (1+ _n)))
    (defun _visible (_obj / _layer _rec _reason)
      (setq _layer (cdr (assoc 8 _obj)) _rec (if _layer (tblsearch "LAYER" _layer)))
      (setq _reason
        (cond ((eq 1 (cdr (assoc 60 _obj))) "hidden")
              ((and _rec (< (cdr (assoc 62 _rec)) 0)) "off")
              ((and _rec (= 1 (logand 1 (cdr (assoc 70 _rec))))) "frozen")
              (T nil)))
      (if _reason (_loss _reason))
      (not _reason))
    (defun _clean (_str)
      (if (not _str) ""
        (vl-string-translate "\\t\\r\\n" "   " _str)))
    (setq _ss (ssget "_X" '((410 . "Model"))) _i 0 _n 0 _f (open {_lsp_str(tsv_s)} "w"))
    (if _ss
      (while (< _i (sslength _ss))
        (setq _en (ssname _ss _i) _e (entget _en) _t (cdr (assoc 0 _e)) _lay (cdr (assoc 8 _e)))
        (setq _col (if (assoc 62 _e) (cdr (assoc 62 _e)) 256))
        (if (_visible _e)
        (cond
          ((= _t "LINE")
           (setq _p1 (cdr (assoc 10 _e)) _p2 (cdr (assoc 11 _e)))
           (princ (strcat "LINE\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" (_s (car _p2)) "," (_s (cadr _p2)) "\\n") _f)
           (setq _n (1+ _n)))
          ((= _t "LWPOLYLINE")
           (setq _closed (if (= 1 (logand 1 (if (assoc 70 _e) (cdr (assoc 70 _e)) 0))) "1" "0") _pts "")
           (foreach _g _e
             (if (= (car _g) 10)
               (setq _pts (strcat _pts (if (= _pts "") "" ";") (_s (cadr _g)) "," (_s (caddr _g)))))
             (if (= (car _g) 42) (setq _pts (strcat _pts "," (_s (cdr _g))))))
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
           (setq _p1 (cdr (assoc 10 _e)) _h (if (assoc 40 _e) (cdr (assoc 40 _e)) 150.0) _txt "")
           (if (= _t "MTEXT")
             (foreach _chunk _e (if (= (car _chunk) 3) (setq _txt (strcat _txt (cdr _chunk))))))
           (setq _txt (strcat (_clean _txt) (_clean (cdr (assoc 1 _e)))))
           (princ (strcat _t "\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" (_s _h) "\\t" _txt "\\n") _f)
           (setq _n (1+ _n)))
          ((= _t "INSERT")
           (setq _p1 (cdr (assoc 10 _e)) _bn (cdr (assoc 2 _e)))
           (setq _sx (if (assoc 41 _e) (cdr (assoc 41 _e)) 1.0))
           (setq _sy (if (assoc 42 _e) (cdr (assoc 42 _e)) 1.0))
           (setq _rot (if (assoc 50 _e) (cdr (assoc 50 _e)) 0.0))
           ;; Expand 1-level block geometry FIRST so we also capture real geometry bbox for remote-basepoint blocks!
           (setq _child_start _n _bdef (tblsearch "BLOCK" _bn) _has_gb nil _gx1 1e18 _gy1 1e18 _gx2 -1e18 _gy2 -1e18)
           (if (and _bdef (assoc 10 _bdef) (> (abs _sx) 1e-8) (> (abs _sy) 1e-8)
                    (equal (abs _sx) (abs _sy) 1e-6) (< (abs _sx) 100.0))
             (progn
               ;; P + R S (child - block base). Apply the base once, before all child types.
               (setq _cs (cos _rot) _sn (sin _rot) _base (cdr (assoc 10 _bdef))
                     _ux (* (car _base) _sx) _uy (* (cadr _base) _sy)
                     _bx0 (- (car _p1) (- (* _ux _cs) (* _uy _sn)))
                     _by0 (- (cadr _p1) (+ (* _ux _sn) (* _uy _cs)))
                     _be (entnext (tblobjname "BLOCK" _bn)) _bc 0)
               (while (and _be (< _bc 250))
                 (setq _bed (entget _be) _bt (cdr (assoc 0 _bed)))
                 (setq _blay (cdr (assoc 8 _bed)))
                 (if (= _blay "0")
                   (setq _blay _lay _bed (subst (cons 8 _lay) (assoc 8 _bed) _bed)))
                 (if (_visible _bed)
                 (cond
                   ((= _bt "LINE")
                    (setq _q1 (cdr (assoc 10 _bed)) _q2 (cdr (assoc 11 _bed)))
                    (setq _x1 (+ _bx0 (- (* (car _q1) _sx _cs) (* (cadr _q1) _sy _sn)))
                          _y1 (+ _by0 (+ (* (car _q1) _sx _sn) (* (cadr _q1) _sy _cs)))
                          _x2 (+ _bx0 (- (* (car _q2) _sx _cs) (* (cadr _q2) _sy _sn)))
                          _y2 (+ _by0 (+ (* (car _q2) _sx _sn) (* (cadr _q2) _sy _cs))))
                    (setq _has_gb T _gx1 (min _gx1 _x1 _x2) _gy1 (min _gy1 _y1 _y2) _gx2 (max _gx2 _x1 _x2) _gy2 (max _gy2 _y1 _y2))
                    (princ (strcat "LINE\\t" _blay "\\t" (itoa _col) "\\t" (_s _x1) "," (_s _y1) "\\t" (_s _x2) "," (_s _y2) "\\n") _f)
                    (setq _n (1+ _n)))
                   ((member _bt '("CIRCLE" "ARC"))
                    (setq _q1 (cdr (assoc 10 _bed)) _br (* (cdr (assoc 40 _bed)) (abs _sx)))
                    (setq _x1 (+ _bx0 (- (* (car _q1) _sx _cs) (* (cadr _q1) _sy _sn)))
                          _y1 (+ _by0 (+ (* (car _q1) _sx _sn) (* (cadr _q1) _sy _cs))))
                    (if (< _br 0.005) (_loss "zero_radius")
                      (progn
                        (setq _has_gb T _gx1 (min _gx1 (- _x1 _br)) _gy1 (min _gy1 (- _y1 _br)) _gx2 (max _gx2 (+ _x1 _br)) _gy2 (max _gy2 (+ _y1 _br)))
                        (setq _extra "")
                        (if (= _bt "ARC")
                          (progn
                            (setq _a1 (_world_angle (cdr (assoc 50 _bed))) _a2 (_world_angle (cdr (assoc 51 _bed))))
                            (if (< (* _sx _sy) 0) (setq _tmp _a1 _a1 _a2 _a2 _tmp))
                            (setq _extra (strcat "\\t" (_s _a1) "\\t" (_s _a2)))))
                        (princ (strcat _bt "\\t" _blay "\\t" (itoa _col) "\\t" (_s _x1) "," (_s _y1) "\\t" (_s _br) _extra "\\n") _f)
                        (setq _n (1+ _n)))))
                   ((= _bt "LWPOLYLINE")
                    (setq _bcl (if (= 1 (logand 1 (if (assoc 70 _bed) (cdr (assoc 70 _bed)) 0))) "1" "0") _bpts "")
                    (foreach _bg _bed
                      (if (= (car _bg) 10)
                        (progn
                          (setq _lx (car (cdr _bg)) _ly (cadr (cdr _bg)))
                          (setq _wx (+ _bx0 (- (* _lx _sx _cs) (* _ly _sy _sn)))
                                _wy (+ _by0 (+ (* _lx _sx _sn) (* _ly _sy _cs))))
                          (setq _has_gb T _gx1 (min _gx1 _wx) _gy1 (min _gy1 _wy) _gx2 (max _gx2 _wx) _gy2 (max _gy2 _wy))
                          (setq _bpts (strcat _bpts (if (= _bpts "") "" ";") (_s _wx) "," (_s _wy)))))
                      (if (= (car _bg) 42)
                        (setq _bpts (strcat _bpts "," (_s (* (cdr _bg) (if (< (* _sx _sy) 0) -1 1)))))))
                    (if (/= _bpts "")
                      (progn
                        (princ (strcat "LWPOLYLINE\\t" _blay "\\t" (itoa _col) "\\t" _bcl "\\t" _bpts "\\n") _f)
                        (setq _n (1+ _n)))))
                   ((= _bt "INSERT") (_loss "nested"))
                   ((/= _bt "ENDBLK") (_loss (strcat "block_" _bt)))
                 ))
                 (setq _be (if (= _bt "ENDBLK") nil (entnext _be)) _bc (1+ _bc)))
               (if _be (_loss "block_limit")))
             (_loss (if (not _bdef) "missing_block" "unsupported_scale")))
           (setq _gb_s (if _has_gb (strcat (_s _gx1) "," (_s _gy1) "," (_s _gx2) "," (_s _gy2)) ""))
           (princ (strcat "INSERT\\t" _lay "\\t" (itoa _col) "\\t" (_s (car _p1)) "," (_s (cadr _p1)) "\\t" _bn "\\t" (_s _sx) "," (_s _sy) "," (_s _rot) "\\t" _gb_s "\\t" (itoa (- _n _child_start)) "\\n") _f)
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
          (T (_loss (strcat "unsupported_" _t)))
        ))
        (setq _i (1+ _i))))
    (close _f)
    (strcat "dumped=" (itoa _n))
    """


def _finite_values(field: str) -> tuple[float, ...]:
    values = tuple(map(float, field.split(",")))
    if not all(map(math.isfinite, values)):
        raise ValueError("non-finite coordinates")
    return values


class DumpRows(list):
    """Geometry plus explicit omission counts, kept out of entity clustering."""
    def __init__(self):
        super().__init__()
        self.losses = {}


def _parse_tsv(tsv_path: Path, expected_rows: int | None = None) -> list[dict]:
    ents = DumpRows()
    raw = tsv_path.read_bytes()
    text = None
    for enc in ("utf-8-sig", "gb18030"):
        try:
            text = raw.decode(enc)
            break
        except UnicodeDecodeError:
            continue
    if text is None or "\x00" in text or "\ufffd" in text:
        raise ValueError("C06: invalid TSV encoding")
    # Do not split a Unicode line separator inside an MTEXT label.
    rows = text.replace("\r\n", "\n").replace("\r", "\n").removesuffix("\n").split("\n") if text else []
    if not rows or (expected_rows is not None and (
            len(rows) != expected_rows or not text.endswith(("\r", "\n")))):
        raise ValueError(f"C06: truncated TSV or row count mismatch ({len(rows)} vs {expected_rows})")
    failures = []
    filtered = []
    fields = {"LOSS": 4, "LINE": 5, "LWPOLYLINE": 5, "CIRCLE": 5, "ARC": 7,
              "TEXT": 6, "MTEXT": 6, "INSERT": 7, "OTHER": 5}
    starts = {}
    for number, ln in enumerate(rows, 1):
        starts[number] = len(ents)
        cols = ln.split("\t")
        try:
            et, lay = cols[:2]
            # Explicit legacy TSV may predate INSERT transforms and bounds.
            legacy = expected_rows is None and et == "INSERT" and len(cols) in (5, 6)
            if not legacy and not (et == "INSERT" and len(cols) == 8) and len(cols) != fields.get(et):
                raise ValueError("unknown type or incorrect field count")
            col = int(cols[2])
            if et == "LOSS":
                reason = cols[3]
                ents.losses[reason] = ents.losses.get(reason, 0) + 1
                continue
            if et == "LINE":
                x1, y1 = _finite_values(cols[3])
                x2, y2 = _finite_values(cols[4])
                if (x1, y1) == (x2, y2):
                    filtered.append(f"{number}: zero length LINE")
                    continue
                if math.hypot(x2 - x1, y2 - y1) > 1e6:
                    filtered.append(f"{number}: oversized LINE")
                    continue
                ents.append({"t": "LINE", "lay": lay, "col": col, "pts": [(x1, y1), (x2, y2)],
                             "bbox": (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))})
            elif et == "LWPOLYLINE":
                if cols[3] not in ("0", "1"):
                    raise ValueError("invalid closed flag")
                closed = cols[3] == "1"
                pts = [_finite_values(p) for p in cols[4].split(";")]
                if len(pts) < 2 or any(len(p) not in (2, 3) for p in pts):
                    raise ValueError("invalid polyline vertices")
                bulges = [p[2] if len(p) == 3 else 0. for p in pts]
                pts = [p[:2] for p in pts]
                if all(p == pts[0] for p in pts):
                    filtered.append(f"{number}: zero length LWPOLYLINE")
                    continue
                xs, ys = [p[0] for p in pts], [p[1] for p in pts]
                if max(xs) - min(xs) > 1e6 or max(ys) - min(ys) > 1e6:
                    filtered.append(f"{number}: oversized LWPOLYLINE")
                    continue
                ents.append({"t": "LWPOLYLINE", "lay": lay, "col": col, "closed": closed, "pts": pts, "bulges": bulges,
                             "bbox": (min(xs), min(ys), max(xs), max(ys))})
            elif et == "CIRCLE":
                cx, cy = _finite_values(cols[3])
                r = float(cols[4])
                if r <= 0 or not math.isfinite(r):
                    raise ValueError("invalid circle radius")
                if r > 5e4:
                    filtered.append(f"{number}: oversized CIRCLE")
                    continue
                ents.append({"t": "CIRCLE", "lay": lay, "col": col, "c": (cx, cy), "r": r,
                             "bbox": (cx - r, cy - r, cx + r, cy + r)})
            elif et == "ARC":
                cx, cy = _finite_values(cols[3])
                r = float(cols[4])
                a1, a2 = float(cols[5]), float(cols[6])
                if r <= 0 or not all(map(math.isfinite, (r, a1, a2))):
                    raise ValueError("invalid arc")
                if r > 5e4:
                    filtered.append(f"{number}: oversized ARC")
                    continue
                ents.append({"t": "ARC", "lay": lay, "col": col, "c": (cx, cy), "r": r, "a1": a1, "a2": a2,
                             "bbox": (cx - r, cy - r, cx + r, cy + r)})
            elif et in ("TEXT", "MTEXT"):
                x, y = _finite_values(cols[3])
                h = float(cols[4])
                txt = cols[5]
                if not math.isfinite(h):
                    raise ValueError("invalid text height")
                # Strip common MTEXT formatting codes like {\f...;text}
                clean_txt = re.sub(r"\\P", " ", txt)
                clean_txt = re.sub(r"\\[A-Za-z][^;]*;", "", clean_txt)
                clean_txt = clean_txt.replace("{", "").replace("}", "").strip()
                if not clean_txt:
                    filtered.append(f"{number}: empty {et}")
                    continue
                ents.append({"t": et, "lay": lay, "col": col, "c": (x, y), "h": h, "txt": clean_txt,
                             "bbox": (x, y, x, y)})
            elif et == "INSERT":
                x, y = _finite_values(cols[3])
                bn = cols[4].strip()
                if not bn or (expected_rows is not None and not cols[5]):
                    raise ValueError("missing block name or insert transform")
                rot = 0.0
                expanded = False
                if len(cols) > 5 and cols[5]:
                    _, _, rot = _finite_values(cols[5])
                bbox = (x, y, x, y)
                gc = (x, y)
                if len(cols) > 6 and cols[6]:
                    gx1, gy1, gx2, gy2 = _finite_values(cols[6])
                    if gx2 < gx1 or gy2 < gy1:
                        raise ValueError("invalid insert bounds")
                    if (gx2 - gx1) < 50000 and (gy2 - gy1) < 50000:
                        expanded = True
                        bbox = (gx1, gy1, gx2, gy2)
                        gc = (0.5 * (gx1 + gx2), 0.5 * (gy1 + gy2))
                # New dumps carry the exact child span (including filtered LOSS rows).
                children = []
                if len(cols) == 8:
                    span = int(cols[7])
                    if not 0 <= span < number:
                        raise ValueError("invalid child span")
                    children = ents[starts[number-span]:]
                    if any(ch["t"] not in ("LINE", "LWPOLYLINE", "CIRCLE", "ARC")
                           or "parent_id" in ch for ch in children):
                        raise ValueError("overlapping insert children")
                elif expanded:
                    # Legacy TSV: accept only a contiguous suffix with the same complete envelope.
                    for ch in reversed(ents):
                        if ch["t"] not in ("LINE", "LWPOLYLINE", "CIRCLE", "ARC") or "parent_id" in ch:
                            break
                        ax, ay, bx, by = ch["bbox"]
                        if ax < gx1-.1 or ay < gy1-.1 or bx > gx2+.1 or by > gy2+.1:
                            break
                        children.append(ch)
                    if children:
                        extent = [fn(c["bbox"][j] for c in children)
                                  for j, fn in enumerate((min, min, max, max))]
                        if any(abs(a-b) > .1 for a, b in zip(extent, bbox)):
                            children = []
                if expanded:
                    for ch in children:
                        ch.update(parent_id=number, parent_center=gc, parent_layer=lay)
                ents.append({"t": "INSERT", "parent_id": number, "lay": lay, "col": col, "c": gc, "insert_pt": (x, y), "expanded": expanded, "bn": bn, "rot": rot,
                             "bbox": bbox})
            elif et == "OTHER":
                otype = cols[3].strip()
                ox1, oy1, ox2, oy2 = _finite_values(cols[4])
                if not otype or ox2 < ox1 or oy2 < oy1:
                    raise ValueError("invalid object or bounds")
                if (ox2 - ox1) > 1e6 or (oy2 - oy1) > 1e6:
                    filtered.append(f"{number}: oversized OTHER")
                    continue
                ents.append({"t": "OTHER", "otype": otype, "lay": lay, "col": col,
                             "c": (0.5 * (ox1 + ox2), 0.5 * (oy1 + oy2)),
                             "bbox": (ox1, oy1, ox2, oy2)})
            if not all(map(math.isfinite, ents[-1]["bbox"])):
                raise ValueError("non-finite coordinates")
        except (IndexError, ValueError) as exc:
            failures.append(f"row {number}: {exc}")
    if ents.losses:
        print(f"[C04/C05] geometry omissions: {ents.losses}", file=sys.stderr)
    if filtered:
        print(f"[C06] filtered {len(filtered)} rows: {', '.join(filtered[:12])}", file=sys.stderr)
    if failures or not ents:
        detail = "; ".join(failures[:12]) or "no usable entities"
        raise ValueError(f"C06: invalid TSV ({len(failures)} malformed rows): {detail}")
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


def clip_line(a, b, window):
    """Liang-Barsky clipping. A point of tangency is not a drawable segment."""
    x, y = a
    dx, dy = b[0]-x, b[1]-y
    left, bottom, right, top = window
    lo, hi = 0., 1.
    for p, q in ((-dx, x-left), (dx, right-x), (-dy, y-bottom), (dy, top-y)):
        if not p:
            if q < 0:
                return None
        elif p < 0:
            lo = max(lo, q/p)
        else:
            hi = min(hi, q/p)
    if lo >= hi:
        return None
    return [(x+lo*dx, y+lo*dy), (x+hi*dx, y+hi*dy)]


# Smart layer exclusion presets for single-modelspace overlay DWGs (e.g. decorator drawings
# where furniture, sanitary fixtures, doors, ceiling dividers and lights share one footprint).
PRESET_PLAN_EXCLUDE: tuple[str, ...] = (
    "ibs-grid", "d-地花", "d-flowers", "em-power", "s_wall_hach",
    "rc-light", "t-天花", "ceiling divider", "t-l30p", "t-t4", "t-p35", "rc-ac",
)
PRESET_CEIL_EXCLUDE: tuple[str, ...] = (
    "ibs-grid", "d-地花", "d-flowers", "d-地面", "ground line", "d-地漏", "s_wall_hach",
    "em-power", "iff-furn", "ff-furn", "j-家具", "活动家具", "窗帘",
    "ids-fixt", "ff-fixt", "ae-eqpm",
    "门板", "door plank", "00-dr-open", "ids-doors",
    "平面低柜", "ff-light", "p-light", "平面灯具",
    "rc-ac", "rc-电", "rc-剖面", "equip_喷头",
)
EXACT_CEIL_EXCLUDE: frozenset[str] = frozenset({"em", ""})
_ORIG_LIGHT_RE = re.compile(r"rc-light|灯具点位|天花灯|照明灯", re.I)


def _is_orig_light_layer(lay: str) -> bool:
    return bool(_ORIG_LIGHT_RE.search(lay or ""))


def _arc_points(start, end, bulge):
    """DXF signed tan(sweep/4), with <2 mm sagitta including rounding to 0.1 mm."""
    x, y = start
    dx, dy = end[0] - x, end[1] - y
    chord = math.hypot(dx, dy)
    if not chord or not bulge or (abs(bulge) <= 1 and chord * abs(bulge) / 2 <= 1.92):
        return [start, end]
    sweep = 4 * math.atan(bulge)
    r = chord * (abs(bulge) + 1 / abs(bulge)) / 4
    if not math.isfinite(r):
        raise ValueError("C10: non-finite arc radius")
    # Avoid acos(1-epsilon) loss for large radii.
    step = min(math.pi/2, 4 * math.asin(math.sqrt(min(1., .96 / r))))
    n = max(2, math.ceil(abs(sweep) / step))
    if n > 100_000:
        raise ValueError("C10: excessive arc span, verify drawing units")
    k = (1 / bulge - bulge) / 4
    cx, cy = x + dx/2 - dy*k, y + dy/2 + dx*k
    angle = math.atan2(y-cy, x-cx)
    return [start, *((cx + r * math.cos(angle + sweep*i/n), cy + r * math.sin(angle + sweep*i/n))
                     for i in range(1, n)), end]


def _closed_light_center(pts, bulges):
    """A standalone symbol needs a real outline. Include the closing arc of a DONUT."""
    if any(bulges):
        pts = [p for a, b, bulge in zip(pts, pts[1:] + pts[:1], bulges, strict=True)
               for p in _arc_points(a, b, bulge)[:-1]]
    if len(pts) < 3:
        return None
    xs, ys = zip(*pts)
    w, h = max(xs)-min(xs), max(ys)-min(ys)
    if min(w, h) <= 0 or not 20 <= max(w, h) <= 800:
        return None
    # Translate before taking the shoelace sum for large world coordinates.
    x0, y0 = pts[0]
    if abs(math.fsum((x-x0)*(v-y0) - (y-y0)*(u-x0)
                     for (x,y), (u,v) in zip(pts, pts[1:]))) <= 2.:
        return None
    return (min(xs)+max(xs))/2, (min(ys)+max(ys))/2


def _extract_window(
    ents: list[dict],
    window: tuple[float, float, float, float],
    name: str,
    out_dir: Path,
    crop_walls: bool = False,
    exclude_layers: list[str] | None = None,
    keep_orig_icons: bool = False,
    source: dict | None = None,
    cluster_id: int | None = None,
    preset: str = "",
    keep_orig_lights: bool = False,
    rotate_deg: int = 0,
    exclude_light_zones: list[tuple[float, float, float, float]] | None = None,
    final_dir: Path | None = None,
) -> None:
    requested_window = window
    if crop_walls:
        window = _crop_window_to_walls(ents, window)
    x1, y1, x2, y2 = window
    cx, cy = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
    w, h = x2 - x1, y2 - y1
    rot_norm = int(rotate_deg) % 360
    if rot_norm not in (0, 90, 180, 270):
        raise ValueError(f"C01: --rotate must be 0, 90, 180, or 270 (got {rotate_deg})")
    rot_rad = math.radians(rot_norm)
    rw, rh = (h, w) if rot_norm in (90, 270) else (w, h)

    def _rot_rel(dx: float, dy: float) -> tuple[float, float]:
        if rot_norm == 90:
            return (-dy, dx)
        if rot_norm == 180:
            return (-dx, -dy)
        if rot_norm == 270:
            return (dy, -dx)
        return (dx, dy)

    def _rot_world(px: float, py: float) -> tuple[float, float]:
        if rot_norm == 0:
            return (px, py)
        rx, ry = _rot_rel(px - cx, py - cy)
        return (cx + rx, cy + ry)

    preset_norm = (preset or "").strip().lower()
    if preset_norm not in ("", "plan", "ceil"):
        raise ValueError(f"C01: --preset must be 'plan' or 'ceil' (got {preset!r})")
    excl_pats: list[str] = []
    exact_excl: set[str] = set()
    if preset_norm == "plan":
        excl_pats.extend(PRESET_PLAN_EXCLUDE)
    elif preset_norm == "ceil":
        excl_pats.extend(PRESET_CEIL_EXCLUDE)
        exact_excl.update(EXACT_CEIL_EXCLUDE)
        if not keep_orig_lights:
            excl_pats.append("rc-light")
    for p in (exclude_layers or []):
        ps = p.strip().lower()
        if ps and ps not in excl_pats:
            excl_pats.append(ps)
    if keep_orig_lights:
        excl_pats = [p for p in excl_pats if p != "rc-light"]

    def _is_excluded(lay: str) -> bool:
        ll = lay.strip().lower()
        if _is_orig_light_layer(lay):
            if any(p.strip().casefold() in ll for p in exclude_layers or [] if p.strip()):
                return True
            if keep_orig_lights:
                return False
            if preset_norm in ("ceil", "plan"):
                return True
        if ll in exact_excl:
            return True
        if not excl_pats:
            return False
        return any(pat in ll for pat in excl_pats)

    def _in_win(e: dict) -> bool:
        ex1, ey1, ex2, ey2 = e["bbox"]
        ecx, ecy = 0.5 * (ex1 + ex2), 0.5 * (ey1 + ey2)
        return (x1 <= ecx <= x2 and y1 <= ecy <= y2 and (ex2 - ex1) <= w * 1.25 and (ey2 - ey1) <= h * 1.25)

    sub_all = []
    clipped = outside = curve_review = 0
    for e in ents:
        a, b, c, d = e["bbox"]
        if a >= x1 and b >= y1 and c <= x2 and d <= y2:
            sub_all.append(e)
        elif e["t"] in ("LINE", "LWPOLYLINE") and not any(e.get("bulges", ())):
            pts = e["pts"]
            before = len(sub_all)
            for p, q in zip(pts, pts[1:] + (pts[:1] if e.get("closed") else [])):
                clipped_pts = clip_line(p, q, window)
                if clipped_pts:
                    sub_all.append(dict(e, t="LINE", pts=clipped_pts))
                    clipped += 1
            outside += len(sub_all) == before
        elif _in_win(e):
            sub_all.append(e)
            curve_review += e["t"] in ("CIRCLE", "ARC", "LWPOLYLINE")
        else:
            outside += 1
    print(f"[C10] outside={outside} clipped_segments={clipped} check_curves={curve_review}")
    norm_light_zones: list[tuple[float, float, float, float]] = []
    for z in (exclude_light_zones or []):
        zx1, zy1, zx2, zy2 = map(float, z)
        norm_light_zones.append((min(zx1, zx2), min(zy1, zy2), max(zx1, zx2), max(zy1, zy2)))

    def light_layer(e):
        parent = e.get("parent_layer")
        return parent if _is_orig_light_layer(parent) else e["lay"]

    def _in_excluded_light_zone(e: dict) -> bool:
        if not norm_light_zones or not _is_orig_light_layer(light_layer(e)):
            return False
        ex1, ey1, ex2, ey2 = e["bbox"]
        px, py = e.get("parent_center", ((ex1 + ex2) / 2, (ey1 + ey2) / 2))
        rx, ry = _rot_rel(px - cx, py - cy)
        return any(zx1 <= rx <= zx2 and zy1 <= ry <= zy2 for zx1, zy1, zx2, zy2 in norm_light_zones)

    sub = [e for e in sub_all if not _is_excluded(e["lay"]) and not _is_excluded(light_layer(e))
           and not _in_excluded_light_zone(e)]
    if excl_pats or norm_light_zones:
        print(f"   [--exclude-layers] Stripped {len(sub_all) - len(sub)} entities matching layers={excl_pats} light_zones={len(norm_light_zones)}")
    print(f"Window [{x1:.0f},{y1:.0f}]..[{x2:.0f},{y2:.0f}] -> {len(sub)} entities, size={w:.0f}x{h:.0f}mm, center=({cx:.1f},{cy:.1f})")

    def _write_base_lsp(dst: Path, col_solid: int, col_dashed: int, lw_code: int) -> int:
        lines: list[str] = ['(if (not _base_ss) (setq _base_ss (ssadd)))']
        two_pi = 2.0 * math.pi
        for e in sub:
            t = e["t"]
            is_kept_light = keep_orig_lights and _is_orig_light_layer(light_layer(e))
            if is_kept_light:
                c_use = 1
                lw_use = 18
            else:
                c_use = col_dashed if e["col"] in (8, 9, 250, 251, 252, 253) else col_solid
                lw_use = lw_code
            if t == "LINE":
                (ax, ay), (bx, by) = (_rot_world(*e["pts"][0]), _rot_world(*e["pts"][1]))
                lines.append(
                    f'(if (entmake \'((0 . "LINE") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_use}) '
                    f'(100 . "AcDbLine") (10 {ax:.2f} {ay:.2f} 0.0) (11 {bx:.2f} {by:.2f} 0.0))) (ssadd (entlast) _base_ss))'
                )
            elif t == "LWPOLYLINE":
                pts = [_rot_world(*pt) for pt in e["pts"]]
                bulges = e.get("bulges", [0.]*len(pts))
                v_str = " ".join(f"(10 {px:.2f} {py:.2f})" + (f" (42 . {bulge:.8f})" if bulge else "")
                                 for (px, py), bulge in zip(pts, bulges, strict=True))
                fl = 1 if e.get("closed") else 0
                lines.append(
                    f'(if (entmake \'((0 . "LWPOLYLINE") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_use}) '
                    f'(100 . "AcDbPolyline") (90 . {len(pts)}) (70 . {fl}) (43 . 0.0) {v_str})) (ssadd (entlast) _base_ss))'
                )
            elif t == "CIRCLE":
                (px, py), r = _rot_world(*e["c"]), e["r"]
                lines.append(
                    f'(if (entmake \'((0 . "CIRCLE") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_use}) '
                    f'(100 . "AcDbCircle") (10 {px:.2f} {py:.2f} 0.0) (40 . {r:.2f}))) (ssadd (entlast) _base_ss))'
                )
            elif t == "ARC":
                (px, py), r = _rot_world(*e["c"]), e["r"]
                a1 = (e["a1"] + rot_rad) % two_pi if rot_norm else e["a1"]
                a2 = (e["a2"] + rot_rad) % two_pi if rot_norm else e["a2"]
                lines.append(
                    f'(if (entmake \'((0 . "ARC") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") (62 . {c_use}) (370 . {lw_use}) '
                    f'(100 . "AcDbCircle") (10 {px:.2f} {py:.2f} 0.0) (40 . {r:.2f}) '
                    f'(100 . "AcDbArc") (50 . {a1:.8f}) (51 . {a2:.8f}))) (ssadd (entlast) _base_ss))'
                )
        dst.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return len(lines) - 1

    grey_lsp = out_dir / f"{name}_grey.lsp"
    color_lsp = out_dir / f"{name}_color.lsp"
    geometry_count = _write_base_lsp(grey_lsp, col_solid=8, col_dashed=252, lw_code=5)
    _write_base_lsp(color_lsp, col_solid=8, col_dashed=252, lw_code=9)    # v3.2 #04: crisp grey 0.09mm P008 base (NEVER bright yellow ACI 40!)

    # Normalized relative segments + structural wall segments (v3.3 panel wall-flush snap) + exact candidates
    rel_segs: list[list[float]] = []
    segment_layers = []
    arc_bulges = {}
    wall_segs: list[list[float]] = []
    wall_layers: list[str] = []
    texts: list[dict] = []
    inserts: list[dict] = []
    circle_lights: list[dict] = []
    other_objects: list[dict] = []
    orig_icon_boxes: list[dict] = []
    for e in sub:
        # Keep preserved original lamp blocks out of wall/ceiling geometry segments so P008 stays pure!
        if keep_orig_lights and _is_orig_light_layer(light_layer(e)):
            continue
        is_wall_lay = structural_layer(e["lay"])
        if e["t"] == "LINE":
            (ax, ay), (bx, by) = e["pts"]
            rx1, ry1 = _rot_rel(ax - cx, ay - cy)
            rx2, ry2 = _rot_rel(bx - cx, by - cy)
            seg = [round(rx1, 1), round(ry1, 1), round(rx2, 1), round(ry2, 1)]
            rel_segs.append(seg)
            segment_layers.append(e["lay"])
            if is_wall_lay:
                wall_segs.append(seg)
                wall_layers.append(e["lay"])
        elif e["t"] == "LWPOLYLINE":
            pts = e["pts"]
            is_closed_loop = bool(e.get("closed")) or (
                len(pts) >= 4 and math.hypot(pts[0][0] - pts[-1][0], pts[0][1] - pts[-1][1]) <= 2.0
            )
            pairs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if e.get("closed") else [])
            for index, ((ax, ay), (bx, by)) in enumerate(pairs):
                bulge = e["bulges"][index] if e.get("bulges") else 0.0
                rx1, ry1 = _rot_rel(ax - cx, ay - cy)
                rx2, ry2 = _rot_rel(bx - cx, by - cy)
                if bulge:
                    if not is_wall_lay and is_closed_loop:
                        arc = _arc_points((rx1, ry1), (rx2, ry2), bulge)
                        part = math.tan(math.atan(bulge) / (len(arc)-1))
                        for a, b in zip(arc, arc[1:]):
                            arc_bulges[str(len(rel_segs))] = part
                            rel_segs.append([round(c, 1) for c in (*a, *b)])
                            segment_layers.append(e["lay"])
                    continue
                seg = [round(rx1, 1), round(ry1, 1), round(rx2, 1), round(ry2, 1)]
                rel_segs.append(seg)
                segment_layers.append(e["lay"])
                if is_wall_lay:
                    wall_segs.append(seg)
                    wall_layers.append(e["lay"])
    drawn = [e for e in sub if e["t"] in ("LINE", "LWPOLYLINE", "CIRCLE", "ARC")]
    drawn_inserts = {e["parent_id"] for e in drawn if "parent_id" in e}
    for e in sub:
        if e["t"] in ("TEXT", "MTEXT"):
            tx, ty = _rot_rel(e["c"][0] - cx, e["c"][1] - cy)
            texts.append({"text": e["txt"], "rx": round(tx, 1), "ry": round(ty, 1), "layer": e["lay"]})
        elif e["t"] == "INSERT":
            ix, iy = _rot_rel(e["c"][0] - cx, e["c"][1] - cy)
            bx1, by1, bx2, by2 = e["bbox"]
            hw0, hh0 = round(0.5 * (bx2 - bx1), 1), round(0.5 * (by2 - by1), 1)
            hw, hh = (hh0, hw0) if rot_norm in (90, 270) else (hw0, hh0)
            rec = {
                "block": e["bn"], "rx": round(ix, 1), "ry": round(iy, 1),
                "rot": round((e["rot"] + rot_rad) % (2.0 * math.pi) if rot_norm else e["rot"], 3),
                "layer": e["lay"], "half_size": [hw, hh],
            }
            inserts.append(rec)
            if keep_orig_icons and e.get("parent_id") in drawn_inserts and 25.0 <= max(hw, hh) <= 900.0:
                orig_icon_boxes.append({"kind": "INSERT", "drawn": bool(e.get("expanded")), "name": e["bn"], "pt": [rec["rx"], rec["ry"]], "box": [hw, hh, hw, hh], "layer": e["lay"]})
        elif e["t"] == "CIRCLE" and 20.0 <= e["r"] <= 180.0:
            ix, iy = _rot_rel(e["c"][0] - cx, e["c"][1] - cy)
            circle_lights.append({"rx": round(ix, 1), "ry": round(iy, 1), "r": round(e["r"], 1), "layer": e["lay"]})
            if keep_orig_icons and not _is_excluded(e["lay"]):
                rr = round(e["r"], 1)
                orig_icon_boxes.append({"kind": "CIRCLE", "drawn": True, "name": "CIRCLE", "pt": [round(ix, 1), round(iy, 1)], "box": [rr, rr, rr, rr], "layer": e["lay"]})
        elif e["t"] == "OTHER":
            ox_, oy_ = _rot_rel(e["c"][0] - cx, e["c"][1] - cy)
            bx1, by1, bx2, by2 = e["bbox"]
            corners = [_rot_rel(px - cx, py - cy) for px in (bx1, bx2) for py in (by1, by2)]
            rbx1, rbx2 = min(p[0] for p in corners), max(p[0] for p in corners)
            rby1, rby2 = min(p[1] for p in corners), max(p[1] for p in corners)
            hw, hh = round(0.5 * (rbx2 - rbx1), 1), round(0.5 * (rby2 - rby1), 1)
            other_objects.append({
                "type": e["otype"], "layer": e["lay"],
                "rx": round(ox_, 1), "ry": round(oy_, 1),
                "bbox_rel": [round(rbx1, 1), round(rby1, 1), round(rbx2, 1), round(rby2, 1)],
                "half_size": [hw, hh],
            })
            # OTHER is diagnostic only, never an entmake or a wiring port.


    orig_icon_boxes = unique_icons(orig_icon_boxes)
    # Recommend optimal PLAN_S so the floorplan fits comfortably inside SCX_FRAME_A3 safe canvas (14800 x 14600 mm centered at 14900, 9650)
    rec_scale = fitted_scale(rw, rh, 14800.0, 14600.0)
    kept = set()
    if keep_orig_lights:
        for e in drawn:
            if not _is_orig_light_layer(light_layer(e)):
                continue
            if "parent_center" in e:
                px, py = e["parent_center"]
            elif e["t"] == "CIRCLE" and 10.0 <= e["r"] <= 300.0:
                px, py = e["c"]
            elif e["t"] == "LWPOLYLINE" and e["closed"]:
                center = _closed_light_center(e["pts"], e.get("bulges", ()))
                if center is None:
                    continue
                px, py = center
            else:
                continue
            lx, ly = _rot_rel(px - cx, py - cy)
            kept.add((round(lx, 1), round(ly, 1)))
    kept_light_pts = sorted(kept)
    sel_meta = {
        "window": requested_window, "cluster_id": cluster_id, "crop_walls": crop_walls,
        "exclude_layers": excl_pats, "keep_orig_icons": keep_orig_icons,
    }
    if preset_norm:
        sel_meta["preset"] = preset_norm
    if keep_orig_lights:
        sel_meta["keep_orig_lights"] = True
    if rot_norm:
        sel_meta["rotate_deg"] = rot_norm
    if norm_light_zones:
        sel_meta["exclude_light_zones"] = [[round(v, 1) for v in z] for z in norm_light_zones]
    meta = {
        "name": name,
        "source": source,
        "selection": sel_meta,
        "grey_sha256": file_hash(grey_lsp),
        "dump_losses": getattr(ents, "losses", {}),
        "window_stats": dict(outside=outside, clipped_segments=clipped, crossing_curves=curve_review,
                             excluded=len(sub_all)-len(sub)),
        "geometry_count": geometry_count,
        "window": [round(x1, 1), round(y1, 1), round(x2, 1), round(y2, 1)],
        "orig_center": [round(cx, 1), round(cy, 1)],
        "size_mm": [round(rw, 1), round(rh, 1)],
        "recommended_plan_scale": rec_scale,
        "recommended_plan_cx": 14900.0,
        "recommended_plan_cy": 9650.0,
        "light_evidence_version": 1,
        "grey_lsp": str(((final_dir or out_dir) / grey_lsp.name).resolve()),
        "color_lsp": str(((final_dir or out_dir) / color_lsp.name).resolve()),
        "entity_count": len(sub),
        "texts": texts,
        "inserts": inserts,
        "circle_lights": circle_lights,
        "other_objects": other_objects,
        "orig_icon_boxes": orig_icon_boxes,
        "segments": rel_segs,
        "segment_layers": segment_layers,
        "arc_bulges": arc_bulges,
        "wall_segments": wall_segs,
        "wall_segment_layers": wall_layers,
    }
    if kept_light_pts:
        meta["kept_light_pts"] = kept_light_pts
    meta["record_sha256"] = record_hash(meta)
    meta_path = out_dir / f"{name}_meta.json"
    meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    cand_path = out_dir / f"{name}_candidates.json"
    cand_path.write_text(json.dumps({
        "orig_center": [round(cx, 1), round(cy, 1)],
        "size_mm": [round(rw, 1), round(rh, 1)],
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
    rx_min, rx_max = -0.5 * rw - 400, 0.5 * rw + 400
    ry_min, ry_max = -0.5 * rh - 400, 0.5 * rh + 400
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
            rcx, rcy = _rot_rel(e["c"][0] - cx, e["c"][1] - cy)
            pcx, pcy = tp(rcx, rcy)
            rr = max(2.0, e["r"] * sc)
            col_c = (210, 30, 30) if (keep_orig_lights and _is_orig_light_layer(light_layer(e))) else (200, 100, 20)
            dr.ellipse([pcx - rr, pcy - rr, pcx + rr, pcy + rr], outline=col_c, width=2)
        elif keep_orig_lights and _is_orig_light_layer(light_layer(e)) and e["t"] in ("LINE", "LWPOLYLINE"):
            pts = e["pts"]
            pairs = list(zip(pts, pts[1:])) + ([(pts[-1], pts[0])] if e.get("closed") else [])
            for (ax, ay), (bx, by) in pairs:
                dr.line([tp(*_rot_rel(ax - cx, ay - cy)), tp(*_rot_rel(bx - cx, by - cy))], fill=(210, 30, 30), width=2)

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

    rot_tag = f", rot={rot_norm}deg" if rot_norm else ""
    dr.text(
        (pad_l, 16),
        f"{name} Coordinate Grid (Plan-Relative mm, origin=(0,0) @ orig_center=({cx:.0f},{cy:.0f}), size={rw:.0f}x{rh:.0f}mm{rot_tag}, rec PLAN_S={rec_scale})",
        fill=(20, 20, 20),
        font=f_hdr,
    )
    grid_png = out_dir / f"{name}_grid.png"
    im.save(grid_png)
    print(f"Exported: {grey_lsp.name}, {color_lsp.name}, {meta_path.name}, {grid_png.name}")


def _load_dump(dwg: Path | None, tsv: Path | None, folder: Path, *, cell_size: float = 3500.0) -> tuple[list, list, dict]:
    """Explicit TSV is always offline. Only a first run in a fresh directory may call CAD."""
    if tsv is not None:
        if not tsv.is_file():
            raise ValueError("C01: explicit offline TSV not found")
        ents = _parse_tsv(tsv)
        return ents, _cluster_views(ents, cell_size=cell_size), {"tsv_sha256": file_hash(tsv)}
    if dwg is None:
        raise ValueError("C01: provide --inspect/--extract or an explicit offline --tsv")
    dump, index, manifest = (folder / name for name in (DUMP_NAME, CLUSTERS, DUMP_META))
    if any(p.exists() for p in (dump, index, manifest)) or any(folder.glob("*_meta.json")):
        source = verified_dump(folder, dwg)
        ents = _parse_tsv(dump, expected_rows=source["rows"])
        if source.get("cluster_cell") == cell_size:
            return ents, json.loads(index.read_text(encoding="utf-8")), source
        clusters = _cluster_views(ents, cell_size=cell_size)
        # A legacy manifest may lack the cell size. Preserve it if the index is identical.
        from scx_delivery import publish_set
        with tempfile.TemporaryDirectory(dir=folder) as staging:
            new_index, new_manifest = Path(staging) / CLUSTERS, Path(staging) / DUMP_META
            new_index.write_text(json.dumps(clusters, ensure_ascii=False, indent=2), encoding="utf-8")
            digest = file_hash(new_index)
            if digest != source["clusters_sha256"] or "cluster_cell" in source:
                source.update(cluster_cell=cell_size, clusters_sha256=digest)
                new_manifest.write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8")
                publish_set(folder, [(new_index, index), (new_manifest, manifest)], lambda: None)
                print("[C01] 聚类参数已更新，旧底图如未通过来源校验须重新提取。")
        return ents, clusters, source

    source = dwg_source(dwg)
    # Publish the manifest last. Partial writes cannot form a valid cache hit.
    with tempfile.TemporaryDirectory(dir=folder) as staging:
        tmp_dump = Path(staging) / DUMP_NAME
        res = _dump_dwg_via_autocad(dwg, tmp_dump)
        match = re.fullmatch(r'("?)dumped=(\d+)\1', str(res).strip())
        if not match or not tmp_dump.is_file():
            raise ValueError("C06: incomplete AutoCAD dump or invalid receipt")
        rows = int(match[2])
        ents = _parse_tsv(tmp_dump, expected_rows=rows)
        if source != dwg_source(dwg):
            raise ValueError("C01: DWG changed during extraction")
        clusters = _cluster_views(ents, cell_size=cell_size)
        tmp_index, tmp_manifest = Path(staging) / CLUSTERS, Path(staging) / DUMP_META
        tmp_index.write_text(json.dumps(clusters, ensure_ascii=False, indent=2), encoding="utf-8")
        source.update(rows=rows, cluster_cell=cell_size, tsv_sha256=file_hash(tmp_dump), clusters_sha256=file_hash(tmp_index))
        tmp_manifest.write_text(json.dumps(source, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_dump.replace(dump)
        tmp_index.replace(index)
        tmp_manifest.replace(manifest)
    return ents, clusters, source


def _batch_windows(args):
    items = json.loads(args.extract_batch.read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        raise ValueError("C01: --extract-batch must be a non-empty JSON list")
    seen, jobs = set(), []
    flags = ("crop_walls", "keep_orig_icons", "keep_orig_lights")
    allowed = {"name", "window", "rotate", "preset", "exclude_layers", "exclude_light_zones", *flags}
    for i, item in enumerate(items):
        where = f"C01: extract-batch[{i}]"
        if not isinstance(item, dict) or set(item) - allowed:
            raise ValueError(f"{where} 无效对象或未知字段")
        name = item.get("name")
        if (not isinstance(name, str) or not name.strip() or name.strip() in (".", "..")
                or any(c in name for c in "/\\:\0\r\n")):
            raise ValueError(f"{where}.name 非法文件名")
        name = name.strip()
        key = unicodedata.normalize("NFC", name).casefold()
        if key in seen:
            raise ValueError(f"{where}.name 文件名重复")
        seen.add(key)

        def bounds(values, field):
            if (not isinstance(values, list) or len(values) != 4
                    or not all(type(n) in (int, float) and math.isfinite(n) for n in values)
                    or values[0] >= values[2] or values[1] >= values[3]):
                raise ValueError(f"{where}.{field} 须为有限的 [xmin,ymin,xmax,ymax]")
            return tuple(map(float, values))

        opts = {k: item.get(k, getattr(args, k)) for k in flags}
        if any(type(v) is not bool for v in opts.values()):
            raise ValueError(f"{where} 布尔字段须为 true/false")
        rot, preset = item.get("rotate", args.rotate), item.get("preset", args.preset)
        if type(rot) is not int or rot not in (0, 90, 180, 270) or preset not in ("", "plan", "ceil"):
            raise ValueError(f"{where} rotate / preset 无效")
        excl = item.get("exclude_layers", [s for s in args.exclude_layers.split(",") if s.strip()])
        zones = item.get("exclude_light_zones", [])
        if (not isinstance(excl, list) or not all(isinstance(s, str) and s.strip() for s in excl)
                or not isinstance(zones, list)):
            raise ValueError(f"{where} exclude_layers / exclude_light_zones 无效")
        opts.update(rotate_deg=rot, preset=preset, exclude_layers=excl,
                    exclude_light_zones=[bounds(z, "exclude_light_zones") for z in zones])
        jobs.append((name, bounds(item.get("window"), "window"), opts))
    return jobs


def _extract_batch(args, jobs):
    from scx_delivery import publish_set
    folder = args.out_dir
    folder.mkdir(parents=True, exist_ok=True)
    cache = (DUMP_NAME, CLUSTERS, DUMP_META)
    with tempfile.TemporaryDirectory(dir=folder, prefix=".scx-extract-") as tmp:
        stage = Path(tmp)
        snapshots = {}
        if not args.tsv and (any((folder / n).exists() for n in cache) or any(folder.glob("*_meta.json"))):
            verified_dump(folder, args.extract)
            for n in cache:
                snapshots[n] = file_hash(folder / n)
                shutil.copyfile(folder / n, stage / n)
        ents, _, source = _load_dump(args.extract, args.tsv, stage, cell_size=args.cluster_cell)
        for name, window, opts in jobs:
            _extract_window(ents, window, name, stage, source=source, final_dir=folder, **opts)
        if args.tsv:
            if file_hash(args.tsv) != source["tsv_sha256"]:
                raise ValueError("C01: TSV changed during extraction")
        else:
            verified_dump(stage, args.extract)
            if any(file_hash(folder / n) != digest for n, digest in snapshots.items()):
                raise ValueError("C01: cache changed during extraction")
        pairs = [(p, folder / p.name) for p in sorted(stage.iterdir(), key=lambda p: p.name == DUMP_META)
                 if p.is_file() and snapshots.get(p.name) != file_hash(p)]
        publish_set(folder, pairs, lambda: None)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Inspect and extract thin greyscale architectural bases from ANY client DWG.")
    ap.add_argument("--inspect", type=Path, default=None, help="Inspect DWG and render view clusters overview PNG")
    ap.add_argument("--extract", type=Path, default=None, help="Extract a specific window/cluster from DWG")
    ap.add_argument("--tsv", type=Path, default=None, help="Offline TSV review only. Use a separate output folder.")
    ap.add_argument("--cluster", type=int, default=None, help="Cluster ID from clusters.json to extract")
    ap.add_argument("--window", type=str, default=None,
                    help="Manual world bbox xmin,ymin,xmax,ymax (e.g. --window -12000,-1000,2500,2500)")
    ap.add_argument("--extract-batch", type=Path, default=None,
                    help="JSON list of {name, window:[x1,y1,x2,y2], crop_walls?, exclude_layers?} for multi-floor villa extraction")
    ap.add_argument("--cluster-cell", type=float, default=3500.0,
                    help="Clustering grid cell size in mm (default 3500; use 1500 for tightly stacked villa floors)")
    ap.add_argument("--name", type=str, default="plan", help="Base name (e.g. 'plan' or 'ceil')")
    ap.add_argument("--preset", type=str, default="", choices=["", "plan", "ceil"],
                    help="Smart layer-strip preset for single-stack overlay DWGs ('plan' strips ceiling/lights; 'ceil' strips furniture/sanitary/doors/sockets)")
    ap.add_argument("--keep-orig-lights", action="store_true",
                    help="Preserve original decorator light blocks (RC-LIGHT etc.) in crisp red inside ceil_grey.lsp")
    ap.add_argument("--rotate", type=int, default=0, choices=[0, 90, 180, 270],
                    help="Rotate extracted base CCW in degrees (e.g. --rotate 90 for tall portrait villa plans -> landscape A3)")
    ap.add_argument("--crop-walls", action="store_true", help="Auto-crop outer titleblock frame to architectural wall bbox")
    ap.add_argument("--exclude-layers", type=str, default="", help="Comma-separated layer substrings to strip from grey base")
    ap.add_argument("--keep-orig-icons", action="store_true", help="Export measured bounding boxes of original icons for --keep-orig-icons wiring")
    ap.add_argument("--out-dir", type=Path, required=True, help="Output directory")
    # argparse treats a negative comma-separated bbox as an option, unlike a single negative number.
    tokens = []
    for token in (sys.argv[1:] if argv is None else argv):
        if tokens and tokens[-1] == "--window" and re.match(r"^-(?:\d|\.\d)", token):
            tokens[-1] = f"--window={token}"
        else:
            tokens.append(token)
    args = ap.parse_args(tokens)

    if args.inspect and args.extract:
        ap.error("choose either --inspect or --extract")
    if args.window is not None and args.cluster is not None:
        ap.error("choose either --window or --cluster")
    if args.extract and args.window is None and args.cluster is None and args.extract_batch is None:
        ap.error("--extract requires --window, --cluster, or --extract-batch")
    if args.cluster is not None and args.cluster < 0:
        ap.error("cluster ID must be non-negative")
    if not (200.0 <= args.cluster_cell <= 50000.0):
        ap.error("--cluster-cell must be between 200 and 50000 mm")
    win = None
    if args.window is not None:
        try:
            win = _finite_values(args.window)
        except ValueError:
            ap.error("window must contain finite coordinates")
        if len(win) != 4 or win[0] >= win[2] or win[1] >= win[3]:
            ap.error("--window must be xmin,ymin,xmax,ymax")
    if not args.name or Path(args.name).name != args.name or args.name in (".", ".."):
        ap.error("--name must be a single file stem")
    if args.tsv and (args.out_dir / DUMP_META).exists():
        raise ValueError("C01: use a separate output directory for offline TSV review")
    if args.out_dir.is_symlink():
        raise ValueError("C01: linked extraction folder")
    if args.extract_batch is not None:
        if (args.inspect or args.cluster is not None or args.window is not None
                or bool(args.tsv) == bool(args.extract) or any(t.split("=")[0] == "--name" for t in tokens)):
            ap.error("--extract-batch requires exactly one of --tsv/--extract and cannot use --inspect/--name/--cluster/--window")
        _extract_batch(args, _batch_windows(args))
        return
    args.out_dir.mkdir(parents=True, exist_ok=True)
    ents, clusters, source = _load_dump(args.inspect or args.extract, args.tsv, args.out_dir, cell_size=args.cluster_cell)
    print(f"Parsed {len(ents)} Modelspace entities")

    if args.inspect:
        if args.tsv:
            (args.out_dir / CLUSTERS).write_text(json.dumps(clusters, ensure_ascii=False, indent=2), encoding="utf-8")
        _render_overview(ents, clusters, args.out_dir / "dwg_overview_clusters.png")
        for c in clusters[:12]:
            print(f"  Cluster #{c['id']}: size={c['size'][0]:.0f}x{c['size'][1]:.0f}mm  center={c['center']}  bbox={c['bbox']}  n={c['count']}  kw={c['keywords'][:4]}")

    if args.cluster is not None:
        match = [c for c in clusters if c["id"] == args.cluster]
        if not match:
            raise SystemExit(f"Cluster #{args.cluster} not found")
        win = tuple(match[0]["bbox"])
    if win is not None:
        excl = [s for s in args.exclude_layers.split(",") if s.strip()] if args.exclude_layers else []
        _extract_window(
            ents, win, args.name, args.out_dir,
            crop_walls=args.crop_walls,
            exclude_layers=excl,
            keep_orig_icons=args.keep_orig_icons,
            source=source,
            cluster_id=args.cluster,
            preset=args.preset,
            keep_orig_lights=args.keep_orig_lights,
            rotate_deg=args.rotate,
        )


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError) as exc:
        raise SystemExit(str(exc)) from exc

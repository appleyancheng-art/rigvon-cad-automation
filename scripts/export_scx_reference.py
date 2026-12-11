"""Locate all sheets (Cover P000 + P001-P009) in 《锦江府KNX智能施工图.dwg》,
dump full per-sheet forensic details, batch-plot every sheet to ISO A3 PDF,
and render 220 DPI PNGs for thorough visual analysis.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pymupdf

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

try:
    subprocess.Popen(
        ["caffeinate", "-d", "-i", "-w", str(os.getpid())],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
except Exception:
    pass

SRC_DWG = ROOT / "samples" / "jinjiangfu_scx.dwg"
OUT_DIR = Path(
    "/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref"
)
OUT_DIR.mkdir(parents=True, exist_ok=True)
PAGES_TXT = OUT_DIR / "scx_pages_raw.txt"
PAGES_UTF8 = OUT_DIR / "scx_pages_detail.txt"


def main() -> None:
    import time
    for _ in range(5):
        dlg0 = server.autocad_dialog()
        if not dlg0 or "no dialog" in dlg0.lower():
            break
        print("0. Dismissing existing dialog:", dlg0)
        pressed = False
        for btn in ("取消", "关闭", "确定", "Cancel", "OK"):
            if btn in dlg0:
                print("   Pressed:", btn, server.autocad_dialog(btn))
                pressed = True
                time.sleep(0.8)
                break
        if not pressed:
            break
    print("1. Ensuring jinjiangfu_scx.dwg active:", server.autocad_target(str(SRC_DWG)))

    raw_s = str(PAGES_TXT).replace("\\", "/")
    out_s = str(OUT_DIR).replace("\\", "/")

    # Step A: Exact bounding box extraction for 画框 block, all 画框 inserts,
    # and all entities inside the Cover region (x < first 画框 minX), plus per-sheet breakdown.
    lisp_scan = f"""
    (setvar "CMDECHO" 0)
    (setq _f (open "{raw_s}" "w"))
    (defun _w (_s) (princ (strcat _s "\\n") _f))

    ; 1. Exact full-precision bbox of block 画框
    (setq _b (tblsearch "BLOCK" "画框"))
    (setq _be (cdr (assoc -2 _b)))
    (setq _bminx 1e99 _bminy 1e99 _bmaxx -1e99 _bmaxy -1e99)
    (_w "=== BLOCK 画框 CONTENTS ===")
    (while _be
      (setq _ed (entget _be) _et (cdr (assoc 0 _ed)))
      (cond
        ((= _et "LWPOLYLINE")
          (foreach _g _ed
            (if (= (car _g) 10)
              (progn
                (setq _px (cadr _g) _py (caddr _g))
                (if (< _px _bminx) (setq _bminx _px))
                (if (< _py _bminy) (setq _bminy _py))
                (if (> _px _bmaxx) (setq _bmaxx _px))
                (if (> _py _bmaxy) (setq _bmaxy _py)))))
          (_w (strcat "  LWPOLY lay=" (cdr (assoc 8 _ed)) " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                      " pts=" (itoa (cdr (assoc 90 _ed))) " cw=" (rtos (if (assoc 43 _ed) (cdr (assoc 43 _ed)) 0.0) 2 2))))
        ((= _et "LINE")
          (setq _p1 (cdr (assoc 10 _ed)) _p2 (cdr (assoc 11 _ed)))
          (foreach _p (list _p1 _p2)
            (if (< (car _p) _bminx) (setq _bminx (car _p)))
            (if (< (cadr _p) _bminy) (setq _bminy (cadr _p)))
            (if (> (car _p) _bmaxx) (setq _bmaxx (car _p)))
            (if (> (cadr _p) _bmaxy) (setq _bmaxy (cadr _p))))
          (_w (strcat "  LINE lay=" (cdr (assoc 8 _ed)) " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                      " p1=(" (rtos (car _p1) 2 2) "," (rtos (cadr _p1) 2 2) ") p2=(" (rtos (car _p2) 2 2) "," (rtos (cadr _p2) 2 2) ")")))
        ((or (= _et "TEXT") (= _et "MTEXT"))
          (setq _p1 (cdr (assoc 10 _ed)))
          (_w (strcat "  " _et " lay=" (cdr (assoc 8 _ed)) " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                      " h=" (rtos (cdr (assoc 40 _ed)) 2 2) " pos=(" (rtos (car _p1) 2 2) "," (rtos (cadr _p1) 2 2) ")"
                      " style=" (if (assoc 7 _ed) (cdr (assoc 7 _ed)) "")
                      " txt=" (cdr (assoc 1 _ed)))))
        ((= _et "INSERT")
          (setq _p1 (cdr (assoc 10 _ed)))
          (_w (strcat "  INSERT name=" (cdr (assoc 2 _ed)) " pos=(" (rtos (car _p1) 2 2) "," (rtos (cadr _p1) 2 2) ")"
                      " sc=(" (rtos (cdr (assoc 41 _ed)) 2 4) "," (rtos (cdr (assoc 42 _ed)) 2 4) ")")))
      )
      (setq _be (entnext _be)))
    (_w (strcat "FRAME_LOCAL_BBOX: " (rtos _bminx 2 4) " " (rtos _bminy 2 4) " " (rtos _bmaxx 2 4) " " (rtos _bmaxy 2 4)))

    ; 2. Exact world bbox of every 画框 insert
    (_w "\\n=== SHEET FRAMES (画框 INSERTS) ===")
    (setq _ss (ssget "X" '((0 . "INSERT") (2 . "画框") (410 . "Model"))))
    (setq _frames '())
    (if _ss
      (progn
        (setq _i 0)
        (while (< _i (sslength _ss))
          (setq _ed (entget (ssname _ss _i)))
          (setq _ip (cdr (assoc 10 _ed)) _sx (cdr (assoc 41 _ed)) _sy (cdr (assoc 42 _ed)))
          (setq _wx1 (+ (car _ip) (* _bminx _sx))
                _wy1 (+ (cadr _ip) (* _bminy _sy))
                _wx2 (+ (car _ip) (* _bmaxx _sx))
                _wy2 (+ (cadr _ip) (* _bmaxy _sy)))
          (setq _frames (cons (list _wx1 _wy1 _wx2 _wy2 _sx _sy (car _ip) (cadr _ip)) _frames))
          (setq _i (1+ _i)))))
    (setq _frames (vl-sort _frames '(lambda (a b) (< (car a) (car b)))))
    (setq _idx 1)
    (foreach _fr _frames
      (_w (strcat "FRAME P00" (itoa _idx)
                  " wx1=" (rtos (nth 0 _fr) 2 2)
                  " wy1=" (rtos (nth 1 _fr) 2 2)
                  " wx2=" (rtos (nth 2 _fr) 2 2)
                  " wy2=" (rtos (nth 3 _fr) 2 2)
                  " w=" (rtos (- (nth 2 _fr) (nth 0 _fr)) 2 2)
                  " h=" (rtos (- (nth 3 _fr) (nth 1 _fr)) 2 2)
                  " sc=" (rtos (nth 4 _fr) 2 6)))
      (setq _idx (1+ _idx)))

    ; 3. Find Cover frame (left of P001)
    (setq _p1x1 (nth 0 (car _frames)))
    (_w "\\n=== COVER REGION (X < P001_x1) ===")
    (setq _cminx 1e99 _cminy 1e99 _cmaxx -1e99 _cmaxy -1e99)
    (setq _ssall (ssget "X" '((410 . "Model"))))
    (setq _i 0)
    (while (< _i (sslength _ssall))
      (setq _ed (entget (ssname _ssall _i)) _et (cdr (assoc 0 _ed)))
      (cond
        ((= _et "LWPOLYLINE")
          (setq _ok nil _lminx 1e99 _lminy 1e99 _lmaxx -1e99 _lmaxy -1e99)
          (foreach _g _ed
            (if (= (car _g) 10)
              (progn
                (setq _px (cadr _g) _py (caddr _g))
                (if (< _px _lminx) (setq _lminx _px))
                (if (< _py _lminy) (setq _lminy _py))
                (if (> _px _lmaxx) (setq _lmaxx _px))
                (if (> _py _lmaxy) (setq _lmaxy _py)))))
          (if (and (< _lmaxx _p1x1) (> _lminx 1880000.0))
            (progn
              (if (< _lminx _cminx) (setq _cminx _lminx))
              (if (< _lminy _cminy) (setq _cminy _lminy))
              (if (> _lmaxx _cmaxx) (setq _cmaxx _lmaxx))
              (if (> _lmaxy _cmaxy) (setq _cmaxy _lmaxy))
              (if (> (- _lmaxx _lminx) 5000.0)
                (_w (strcat "  COVER_LWPOLY lay=" (cdr (assoc 8 _ed)) " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                            " bbox=(" (rtos _lminx 2 2) "," (rtos _lminy 2 2) ")-(" (rtos _lmaxx 2 2) "," (rtos _lmaxy 2 2) ")"
                            " cw=" (rtos (if (assoc 43 _ed) (cdr (assoc 43 _ed)) 0.0) 2 2)))))))
        ((= _et "LINE")
          (setq _p1 (cdr (assoc 10 _ed)) _p2 (cdr (assoc 11 _ed)))
          (if (and (< (max (car _p1) (car _p2)) _p1x1) (> (min (car _p1) (car _p2)) 1880000.0))
            (progn
              (if (< (min (car _p1) (car _p2)) _cminx) (setq _cminx (min (car _p1) (car _p2))))
              (if (< (min (cadr _p1) (cadr _p2)) _cminy) (setq _cminy (min (cadr _p1) (cadr _p2))))
              (if (> (max (car _p1) (car _p2)) _cmaxx) (setq _cmaxx (max (car _p1) (car _p2))))
              (if (> (max (cadr _p1) (cadr _p2)) _cmaxy) (setq _cmaxy (max (cadr _p1) (cadr _p2)))))))
        ((or (= _et "TEXT") (= _et "MTEXT"))
          (setq _p1 (cdr (assoc 10 _ed)))
          (if (and (< (car _p1) _p1x1) (> (car _p1) 1880000.0))
            (_w (strcat "  COVER_" _et " lay=" (cdr (assoc 8 _ed)) " col=" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                        " h=" (rtos (cdr (assoc 40 _ed)) 2 2) " pos=(" (rtos (car _p1) 2 2) "," (rtos (cadr _p1) 2 2) ")"
                        " txt=" (cdr (assoc 1 _ed))))))
      )
      (setq _i (1+ _i)))
    (_w (strcat "COVER_BBOX: wx1=" (rtos _cminx 2 2) " wy1=" (rtos _cminy 2 2) " wx2=" (rtos _cmaxx 2 2) " wy2=" (rtos _cmaxy 2 2)
                " w=" (rtos (- _cmaxx _cminx) 2 2) " h=" (rtos (- _cmaxy _cminy) 2 2)))

    ; 4. Zoom extents so ssget "C" sees ALL sheets across the entire drawing!
    (command "_.ZOOM" "_E")
    (_w "\\n=== ALL TEXT & MTEXT BY SHEET ===")
    (setq _all_sheets (cons (list _cminx _cminy _cmaxx _cmaxy) (mapcar '(lambda (fr) (list (nth 0 fr) (nth 1 fr) (nth 2 fr) (nth 3 fr))) _frames)))
    (setq _si 0)
    (foreach _sh _all_sheets
      (setq _x1 (- (nth 0 _sh) 200.0) _y1 (- (nth 1 _sh) 200.0) _x2 (+ (nth 2 _sh) 200.0) _y2 (+ (nth 3 _sh) 200.0))
      (_w (strcat "\\n--- SHEET P00" (itoa _si) " [" (rtos (nth 0 _sh) 2 1) "," (rtos (nth 1 _sh) 2 1) " -> " (rtos (nth 2 _sh) 2 1) "," (rtos (nth 3 _sh) 2 1) "] ---"))
      (setq _ssw (ssget "C" (list _x1 _y1) (list _x2 _y2)))
      (setq _tcnt 0 _ecnt (if _ssw (sslength _ssw) 0))
      (_w (strcat "  Total crossing entities: " (itoa _ecnt)))
      (setq _types '() _lays '())
      (if _ssw
        (progn
          (setq _j 0)
          (while (< _j _ecnt)
            (setq _ed (entget (ssname _ssw _j)) _et (cdr (assoc 0 _ed)) _la (cdr (assoc 8 _ed)))
            (setq _a (assoc _et _types))
            (setq _types (if _a (subst (cons _et (1+ (cdr _a))) _a _types) (cons (cons _et 1) _types)))
            (setq _al (assoc _la _lays))
            (setq _lays (if _al (subst (cons _la (1+ (cdr _al))) _al _lays) (cons (cons _la 1) _lays)))
            (if (or (= _et "TEXT") (= _et "MTEXT"))
              (progn
                (setq _p1 (cdr (assoc 10 _ed)))
                (setq _col (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
                (setq _h (if (assoc 40 _ed) (cdr (assoc 40 _ed)) 0.0))
                (_w (strcat "  " _et " lay=" _la " col=" (itoa _col) " h=" (rtos _h 2 1)
                            " pos=(" (rtos (car _p1) 2 1) "," (rtos (cadr _p1) 2 1) ") txt=" (cdr (assoc 1 _ed))))))
            (setq _j (1+ _j)))))
      (_w (strcat "  TYPES: " (vl-princ-to-string _types)))
      (_w (strcat "  LAYERS: " (vl-princ-to-string _lays)))
      (setq _si (1+ _si)))

    (close _f)
    "scan_done"
    """
    print("2. Scanning exact sheet boxes & per-sheet details:", server._run_lisp(lisp_scan, timeout=120))

    raw = PAGES_TXT.read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")
    PAGES_UTF8.write_text(txt, encoding="utf-8")
    print(f"3. Saved UTF-8 detail report ({len(txt)} chars): {PAGES_UTF8}")

    # Parse exact sheet bboxes from output and batch-plot all sheets in ONE LISP call!
    sheets: list[tuple[str, float, float, float, float]] = []
    for line in txt.splitlines():
        if line.startswith("COVER_BBOX:"):
            parts = dict(p.split("=") for p in line.split()[1:])
            sheets.append((
                "P000",
                float(parts["wx1"]),
                float(parts["wy1"]),
                float(parts["wx2"]),
                float(parts["wy2"]),
            ))
        elif line.startswith("FRAME P00"):
            toks = line.split()
            name = toks[1]
            parts = dict(p.split("=") for p in toks[2:])
            sheets.append((
                name,
                float(parts["wx1"]),
                float(parts["wy1"]),
                float(parts["wx2"]),
                float(parts["wy2"]),
            ))
    sheets.sort(key=lambda s: s[0])
    print("4. Detected sheets to plot:")
    for s in sheets:
        print(f"   {s[0]}: ({s[1]:.1f}, {s[2]:.1f}) -> ({s[3]:.1f}, {s[4]:.1f})  [{s[3]-s[1]:.1f} x {s[4]-s[2]:.1f}]")

    # Delete stale PDFs
    for name, *_ in sheets:
        pdf_p = OUT_DIR / f"{name}.pdf"
        if pdf_p.exists():
            pdf_p.unlink()

    plot_cmds = ['(setvar "CMDECHO" 0)']
    for name, x1, y1, x2, y2 in sheets:
        pdf_s = str(OUT_DIR / f"{name}.pdf").replace("\\", "/")
        plot_cmds.append(
            f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" '
            f'"ISO A3 (420.00 x 297.00 MM)" "_M" "_L" "_N" "_W" '
            f'"{x1:.3f},{y1:.3f}" "{x2:.3f},{y2:.3f}" "_F" "_C" "_Y" "acad.ctb" "_Y" "_A" '
            f'"{pdf_s}" "_N" "_Y")'
        )
    plot_cmds.append('"plot_all_done"')
    print("5. Batch plotting all sheets to ISO A3 PDF:", server._run_lisp("\n".join(plot_cmds), timeout=300))

    print("6. Rendering 220 DPI PNGs...")
    for name, *_ in sheets:
        pdf_p = OUT_DIR / f"{name}.pdf"
        png_p = OUT_DIR / f"{name}.png"
        if not pdf_p.exists():
            print(f"   WARNING: missing {pdf_p}")
            continue
        doc = pymupdf.open(pdf_p)
        pix = doc[0].get_pixmap(dpi=220)
        pix.save(str(png_p))
        doc.close()
        print(f"   Rendered {png_p.name} ({pix.width}x{pix.height})")


if __name__ == "__main__":
    main()

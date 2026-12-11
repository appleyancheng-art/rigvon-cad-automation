"""Export v4 crisp-black modular bases from original architectural CAD (longxiwan_orig.dwg):
1. lxw_plan_furnished_v4.lsp: FULL furnished floorplan (beds, sofas, tables, toilets, walls, doors) in crisp black (col=0).
2. lxw_ceil_pure_v4.lsp: Pure ceiling plan (ZERO elevation MTEXTs & ZERO elevation triangles ▽—), crisp black walls + grey dashed coves.
3. lxw_outer_dims_v4.json: All exact 14810x12170 outer dimensions including original staggered text positions (11).
"""
from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

try:
    subprocess.Popen(["caffeinate", "-d", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except Exception:
    pass

ORIG_DWG = ROOT / "samples" / "longxiwan_orig.dwg"
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)


def main() -> None:
    print("1. Opening original architectural CAD:", server.autocad_target(str(ORIG_DWG)))

    plan_raw = str(STAGES / "lxw_plan_furnished_raw_v4.lsp").replace("\\", "/")
    ceil_raw = str(STAGES / "lxw_ceil_raw_v4.lsp").replace("\\", "/")
    dims_raw = str(STAGES / "lxw_dims_raw_v4.tsv").replace("\\", "/")

    # Export full furnished Plan area & Ceiling area (with layer tags logged on ceiling so we strip elevation triangles cleanly!)
    lisp = f"""
    (setvar "SECURELOAD" 0)
    (setvar "CMDECHO" 0)

    (defun _clean_ed (_ed / _out)
      (setq _out nil)
      (foreach _g _ed
        (cond
          ((member (car _g) (quote (-1 5 330 360 410))))
          ((= (type (cdr _g)) (quote ENAME)))
          (T (setq _out (cons _g _out)))))
      (reverse _out))

    (defun _norm_lt (_ed / _lt)
      (setq _lt (cdr (assoc 6 _ed)))
      (cond
        ((null _lt) _ed)
        ((member (strcase _lt) (quote ("CONTINUOUS" "BYLAYER" "BYBLOCK" "DASHED" "DASHDOT"))) _ed)
        (T (subst (cons 6 "DASHED") (assoc 6 _ed) _ed))))

    (defun _set_col_ltsc (_ed _col _ltsc)
      (setq _ed (_norm_lt _ed))
      (if (assoc 62 _ed) (setq _ed (subst (cons 62 _col) (assoc 62 _ed) _ed))
                         (setq _ed (append _ed (list (cons 62 _col)))))
      (if (assoc 48 _ed) (setq _ed (subst (cons 48 _ltsc) (assoc 48 _ed) _ed))
                         (setq _ed (append _ed (list (cons 48 _ltsc)))))
      _ed)

    ; Export block definitions used in plan/ceil (forced to layer 0, col 0 crisp black)
    (defun _write_blks (_f _used_blks / _bn _b _be _bed _ced _t)
      (foreach _bn _used_blks
        (setq _b (tblsearch "BLOCK" _bn))
        (if (and _b (/= (substr _bn 1 1) "*"))
          (progn
            (princ "(if (not (tblsearch \\"BLOCK\\" " _f) (prin1 _bn _f) (princ ")) (progn\\n" _f)
            (princ "(entmake (list (cons 0 \\"BLOCK\\") (cons 2 " _f) (prin1 _bn _f)
                   (princ ") (cons 70 0) (cons 10 (quote (0.0 0.0 0.0)))))\\n" _f)
            (setq _be (cdr (assoc -2 _b)))
            (while _be
              (setq _bed (entget _be) _t (cdr (assoc 0 _bed)))
              (if (not (member _t (quote ("HATCH" "DIMENSION" "MTEXT" "TEXT" "WIPEOUT" "POLYLINE" "VERTEX" "SEQEND"))))
                (progn
                  (setq _ced (_set_col_ltsc (_clean_ed _bed) 0 2.0))
                  (setq _ced (subst (cons 8 "0") (assoc 8 _ced) _ced))
                  (princ "(entmake (quote " _f) (prin1 _ced _f) (princ "))\\n" _f)))
              (setq _be (entnext _be)))
            (princ "(entmake (quote ((0 . \\"ENDBLK\\"))))\\n))\\n" _f)))))

    ; 1. Export FULL FURNISHED PLAN (keep ALL beds, sofas, dining table, toilets, walls, doors; drop HATCH/DIMENSION/TEXT/WIPEOUT)
    (command "_.ZOOM" "_W" (quote (1158000.0 -781000.0)) (quote (1181000.0 -759500.0)))
    (setq _ss (ssget "_W" (quote (1158500.0 -780500.0)) (quote (1180500.0 -760000.0))))
    (setq _used nil _i 0)
    (if _ss (while (< _i (sslength _ss))
      (setq _ed (entget (ssname _ss _i)))
      (if (= (cdr (assoc 0 _ed)) "INSERT")
        (progn (setq _bn (cdr (assoc 2 _ed)))
          (if (not (member _bn _used)) (setq _used (cons _bn _used)))))
      (setq _i (1+ _i))))
    (setq _fp (open "{plan_raw}" "w"))
    (_write_blks _fp _used)
    (setq _i 0 _np 0)
    (if _ss (while (< _i (sslength _ss))
      (setq _ed (entget (ssname _ss _i)) _t (cdr (assoc 0 _ed)))
      (if (not (member _t (quote ("HATCH" "DIMENSION" "MTEXT" "TEXT" "WIPEOUT" "POLYLINE"))))
        (progn
          (setq _ced (_set_col_ltsc (_clean_ed _ed) 0 2.0))
          (setq _ced (subst (cons 8 "RIGVON-底图-平面+顶面（250）") (assoc 8 _ced) _ced))
          (princ "(if (entmake (quote " _fp) (prin1 _ced _fp) (princ ")) (ssadd (entlast) _base_ss))\\n" _fp)
          (setq _np (1+ _np))))
      (setq _i (1+ _i))))
    (close _fp)

    ; 2. Export CEILING BASE (record original layer in comment so Python cleanly filters elevation triangles ▽—!)
    (command "_.ZOOM" "_W" (quote (1127800.0 -781000.0)) (quote (1151000.0 -759500.0)))
    (setq _ss (ssget "_W" (quote (1128362.0 -780500.0)) (quote (1150362.0 -760000.0))))
    (setq _used_c nil _i 0)
    (if _ss (while (< _i (sslength _ss))
      (setq _ed (entget (ssname _ss _i)))
      (if (and (= (cdr (assoc 0 _ed)) "INSERT") (not (wcmatch (cdr (assoc 2 _ed)) "LEGEND_*,MARKER_*")))
        (progn (setq _bn (cdr (assoc 2 _ed)))
          (if (not (member _bn _used_c)) (setq _used_c (cons _bn _used_c)))))
      (setq _i (1+ _i))))
    (setq _fc (open "{ceil_raw}" "w"))
    (_write_blks _fc _used_c)
    (setq _fd (open "{dims_raw}" "w"))
    (setq _i 0 _nc 0)
    (if _ss (while (< _i (sslength _ss))
      (setq _ed (entget (ssname _ss _i)) _t (cdr (assoc 0 _ed)) _lay (cdr (assoc 8 _ed)))
      (cond
        ((= _t "DIMENSION")
          (setq _p10 (cdr (assoc 10 _ed)) _p11 (cdr (assoc 11 _ed)) _p13 (cdr (assoc 13 _ed)) _p14 (cdr (assoc 14 _ed))
                _ang (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0))
          (princ (strcat (rtos (car _p13) 2 1) "," (rtos (cadr _p13) 2 1) "\\t"
                         (rtos (car _p14) 2 1) "," (rtos (cadr _p14) 2 1) "\\t"
                         (rtos (car _p10) 2 1) "," (rtos (cadr _p10) 2 1) "\\t"
                         (rtos (car _p11) 2 1) "," (rtos (cadr _p11) 2 1) "\\t"
                         (rtos _ang 2 4) "\\n") _fd))
        ((= _t "MTEXT")
          (setq _p10 (cdr (assoc 10 _ed)))
          (princ (strcat ";MTEXT_ELEV " (rtos (car _p10) 2 1) " " (rtos (cadr _p10) 2 1) " " _lay "\\n") _fc))
        ((and (not (member _t (quote ("HATCH" "TEXT" "WIPEOUT" "POLYLINE"))))
              (not (and (= _t "INSERT") (wcmatch (cdr (assoc 2 _ed)) "LEGEND_*,MARKER_*"))))
          (setq _lt (if (assoc 6 _ed) (strcase (cdr (assoc 6 _ed))) "CONTINUOUS"))
          (setq _col (if (member _lt (quote ("CONTINUOUS" "BYLAYER" "BYBLOCK"))) 0 250))
          (setq _ced (_set_col_ltsc (_clean_ed _ed) _col 2.0))
          (setq _ced (subst (cons 8 "RIGVON-底图-平面+顶面（250）") (assoc 8 _ced) _ced))
          (princ (strcat ";LAY:" _lay "\\n") _fc)
          (princ "(if (entmake (quote " _fc) (prin1 _ced _fc) (princ ")) (ssadd (entlast) _base_ss))\\n" _fc)
          (setq _nc (1+ _nc))))
      (setq _i (1+ _i))))
    (close _fc)
    (close _fd)
    (list _np _nc)
    """
    print("2. Exported raw furnished plan, ceiling & dims:", server.run_lisp(lisp, timeout=180))
    print("3. Closing original CAD:", server.autocad_file("close"))
    d = server.autocad_dialog()
    if "保存" in d:
        server.autocad_dialog("不保存")

    # Post-process ceiling LISP: strip ALL elevation triangle ▽— lines (either by elevation layer OR geometric match near MTEXT_ELEV!)
    raw_c = Path(ceil_raw).read_text(encoding="gb18030", errors="replace").splitlines()
    elev_pts: list[tuple[float, float]] = []
    for line in raw_c:
        if line.startswith(";MTEXT_ELEV "):
            parts = line.split()
            elev_pts.append((float(parts[1]), float(parts[2])))

    p10_re = re.compile(r"\(10\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")
    p11_re = re.compile(r"\(11\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)\s+([-+]?\d+(?:\.\d+)?(?:[eE][-+]?\d+)?)")

    clean_c = []
    dropped_elev = 0
    cur_lay = ""
    kept_c = 0
    for line in raw_c:
        if line.startswith(";MTEXT_ELEV "):
            continue
        if line.startswith(";LAY:"):
            cur_lay = line[5:].strip()
            continue
        if line.startswith("(if (entmake"):
            # Drop elevation symbol layer directly if named 标高/ELEV
            if any(k in cur_lay.upper() for k in ("标高", "ELEV", "LEVEL")):
                dropped_elev += 1
                continue
            # Geometric filter: any short line/45-deg triangle leg/tail within 650mm of an elevation MTEXT!
            if '(0 . "LINE")' in line:
                m10, m11 = p10_re.search(line), p11_re.search(line)
                if m10 and m11:
                    x1, y1 = float(m10.group(1)), float(m10.group(2))
                    x2, y2 = float(m11.group(1)), float(m11.group(2))
                    seg_len = math.hypot(x2 - x1, y2 - y1)
                    mx, my = (x1 + x2) / 2.0, (y1 + y2) / 2.0
                    if seg_len < 950.0 and any(math.hypot(mx - ex, my - ey) < 700.0 for ex, ey in elev_pts):
                        # Check if it's a diagonal triangle leg (45 deg) or small horizontal bar under MTEXT
                        dx, dy = abs(x2 - x1), abs(y2 - y1)
                        is_diag = dx > 20 and dy > 20
                        is_elev_bar = dy < 5 and seg_len < 850 and any(abs(ey - my) < 280 and abs(ex - mx) < 500 for ex, ey in elev_pts)
                        if is_diag or is_elev_bar:
                            dropped_elev += 1
                            continue
            kept_c += 1
        clean_c.append(line)

    out_plan = STAGES / "lxw_plan_furnished_v4.lsp"
    out_ceil = STAGES / "lxw_ceil_pure_v4.lsp"
    Path(plan_raw).rename(out_plan)
    out_ceil.write_bytes(("\n".join(clean_c) + "\n").encode("gb18030", errors="replace"))
    print(f"4. Wrote {out_plan.name} and {out_ceil.name} (kept={kept_c}, dropped {dropped_elev} elevation ▽— lines!)")

    # Parse outer dimensions with exact original (11) text coordinates!
    CX, CY = 1139105.0, -770602.0
    outer_dims = []
    for line in Path(dims_raw).read_text(encoding="gb18030", errors="replace").splitlines():
        if not line.strip():
            continue
        c13, c14, c10, c11, sang = line.split("\t")
        x13, y13 = (float(v) for v in c13.split(","))
        x14, y14 = (float(v) for v in c14.split(","))
        x10, y10 = (float(v) for v in c10.split(","))
        x11, y11 = (float(v) for v in c11.split(","))
        ang = float(sang)
        if abs(ang - 1.5708) < 0.2 or abs(ang - 4.7124) < 0.2:
            kind = "V"
        elif abs(ang) < 0.2 or abs(ang - 3.1416) < 0.2:
            kind = "H"
        else:
            kind = "H" if abs(x14 - x13) >= abs(y14 - y13) else "V"
        span = abs(x14 - x13) if kind == "H" else abs(y14 - y13)
        if span < 50.0:
            continue
        outer_dims.append({
            "kind": kind,
            "p1": [round(x13 - CX, 1), round(y13 - CY, 1)],
            "p2": [round(x14 - CX, 1), round(y14 - CY, 1)],
            "lpt": [round(x10 - CX, 1), round(y10 - CY, 1)],
            "tpt": [round(x11 - CX, 1), round(y11 - CY, 1)],
            "span": round(span, 1),
        })
    (STAGES / "lxw_outer_dims_v4.json").write_text(json.dumps(outer_dims, indent=2), encoding="utf-8")
    print(f"5. Wrote lxw_outer_dims_v4.json ({len(outer_dims)} exact outer dims with original staggered text coords!)")


if __name__ == "__main__":
    main()

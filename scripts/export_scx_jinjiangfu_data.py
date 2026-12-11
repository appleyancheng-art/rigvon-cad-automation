"""Extract clean modular architectural bases (via AutoCAD WBLOCK) and complete
sheet-local smart-home engineering & schematic data (JSON) from samples/jinjiangfu_scx.dwg.

All coordinates are converted to clean sheet-local A3 space [0..27181.9, 0..19221.5]
and every legacy offset block INSERT is mapped via exact affine math to its true
(0, 0)-centered SCX_* block world center!
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
from pathlib import Path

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
SCX_META_JSON = ROOT / "templates" / "scx_native_blocks.json"
OUT_DIR = Path(
    "/Users/yaoyancheng/.gemini/antigravity/brain/21f81c61-cd6d-4b28-a083-bbfa6f5dffa4/scratch/scx_ref"
)
OUT_DIR.mkdir(parents=True, exist_ok=True)
RAW_DUMP = OUT_DIR / "jjf_extract_raw.txt"
DATA_JSON = OUT_DIR / "jjf_smart_data.json"

# Exact sheet frame bottom-left origins (wx1, wy1) and bboxes in samples/jinjiangfu_scx.dwg
SHEETS = {
    "P001": (1935190.94, 18412.48, 1962372.84, 37633.97),
    "P002": (1969476.92, 18412.48, 1996658.81, 37633.97),
    "P003": (2003396.97, 18412.48, 2030578.87, 37633.97),
    "P004": (2036973.90, 18583.08, 2064155.80, 37804.56),
    "P005": (2071105.87, 18583.08, 2098287.77, 37804.56),
    "P006": (2105866.84, 18583.08, 2133048.74, 37804.56),
    "P007": (2140514.96, 18583.08, 2167696.86, 37804.56),
    "P008": (2180333.19, 18583.08, 2207515.09, 37804.56),
    "P009": (2216244.08, 18583.08, 2243425.98, 37804.56),
}

# Mapping from legacy source block names to clean (0,0)-centered SCX_* block names
SRC_TO_SCX = {
    "SC-智能中央控制箱体": "SCX_SMART_BOX",
    "强电箱": "SCX_POWER_BOX",
    "0814JIANXIUK": "SCX_AC_HATCH",
    "开关": "SCX_KNX_PANEL",
    "开合帘电机": "SCX_CURTAIN_MOTOR",
    "烟雾报警器": "SCX_SMOKE_SENSOR",
    "传感器": "SCX_PRESENCE_SENSOR",
    "2P-VIGI": "SCX_MOD_2P_VIGI",
    "辅助电源": "SCX_MOD_AUX_24V",
    "GVS KNX 总线电源": "SCX_MOD_KNX_PSU",
    "GVS-BTDG-02-64.1两通道DALI网关": "SCX_MOD_DALI_2CH",
    "zw$62A2": "SCX_MOD_HOMEKIT",
    "warema控制盒": "SCX_MOD_WAREMA",
    "开闭执行器": "SCX_MOD_ACTUATOR_12",
    "总开": "SCX_MOD_BREAKER_MAIN",
    "A$C766A0141": "SCX_DOWNLIGHT_CROSS",
    "A$C20453021": "SCX_WALL_LIGHT_STRIP",
    "ma66": "SCX_SOCKET_STD",
    "ma6": "SCX_SOCKET_ALT",
}


def compute_true_center(
    src_name: str,
    ix: float,
    iy: float,
    sx: float,
    sy: float,
    rot: float,
    meta: dict[str, dict],
) -> tuple[str, float, float, float]:
    """Compute exact world visual center (wcx, wcy) and adjusted rotation for a legacy offset INSERT."""
    scx_name = SRC_TO_SCX[src_name]
    m = meta[scx_name]
    ox, oy = m["orig_min_xy"]
    w, h = m["width"], m["height"]
    # Center in the extracted coordinate frame (after build_scx_template's extract_rot)
    cx_e = ox + 0.5 * w
    cy_e = oy + 0.5 * h
    if scx_name == "SCX_SMART_BOX":
        # SCX_SMART_BOX was rotated 180 deg (pi) during extraction so rot=0 is upright!
        lcx, lcy = -cx_e, -cy_e
        adj_rot = rot + math.pi
    else:
        lcx, lcy = cx_e, cy_e
        adj_rot = rot
    dx, dy = sx * lcx, sy * lcy
    c, s = math.cos(rot), math.sin(rot)
    wcx = ix + dx * c - dy * s
    wcy = iy + dx * s + dy * c
    # Normalize adj_rot into (-pi, pi]
    while adj_rot > math.pi:
        adj_rot -= 2.0 * math.pi
    while adj_rot <= -math.pi:
        adj_rot += 2.0 * math.pi
    return scx_name, wcx, wcy, adj_rot


def main() -> None:
    meta = json.loads(SCX_META_JSON.read_text(encoding="utf-8"))["blocks"]
    print("1. Ensuring jinjiangfu_scx.dwg active:", server.autocad_target(str(SRC_DWG)))

    # Clean stale WBLOCK base DWGs
    base_plan = OUT_DIR / "base_plan_grey.dwg"
    base_ceil = OUT_DIR / "base_ceiling_grey.dwg"
    base_p008 = OUT_DIR / "base_p008_colored_dim.dwg"
    base_p009 = OUT_DIR / "base_p009_sockets_bg.dwg"
    for p in (base_plan, base_ceil, base_p008, base_p009):
        p.unlink(missing_ok=True)

    raw_s = str(RAW_DUMP).replace("\\", "/")
    bp_s = str(base_plan).replace("\\", "/")
    bc_s = str(base_ceil).replace("\\", "/")
    b8_s = str(base_p008).replace("\\", "/")
    b9_s = str(base_p009).replace("\\", "/")

    # Single read-only AutoLISP pass that:
    #   A) WBLOCKs the 4 clean architectural base DWGs (strictly excluding 画框, smart devices, wiring, left legends!)
    #      Note: WBLOCK deletes selected entities from the in-memory drawing, so we IMMEDIATELY call U (Undo) or
    #      better: use _.-WBLOCK then (command "_.OOPS") after each WBLOCK so jinjiangfu_scx.dwg stays 100% untouched!
    #   B) Dumps ALL smart-home overlays (P001-P009) in raw high-precision TSV lines!
    sheet_lisp = " ".join(
        f'(list "{k}" {v[0]:.4f} {v[1]:.4f} {v[2]:.4f} {v[3]:.4f})' for k, v in SHEETS.items()
    )

    lisp = f"""
    (setvar "CMDECHO" 0)
    (command "_.ZOOM" "_E")

    ; ---------- PART A: WBLOCK 4 CLEAN ARCHITECTURAL BASES (ORIGIN = SHEET FRAME BOTTOM-LEFT) ----------
    (defun _wblock_filtered (_x1 _y1 _x2 _y2 _ox _oy _outpath _excl_blks _excl_lays _min_x_floor / _ss _res _i _en _ed _et _la _bn _p _keep)
      (setq _ss (ssget "C" (list _x1 _y1) (list _x2 _y2)))
      (setq _res (ssadd))
      (if _ss
        (progn
          (setq _i 0)
          (while (< _i (sslength _ss))
            (setq _en (ssname _ss _i) _ed (entget _en) _et (cdr (assoc 0 _ed)) _la (cdr (assoc 8 _ed)))
            (setq _keep T)
            ; Exclude frame & specified smart/device blocks
            (if (= _et "INSERT")
              (progn
                (setq _bn (cdr (assoc 2 _ed)))
                (if (member _bn _excl_blks) (setq _keep nil))))
            ; Exclude specified smart/overlay layers (e.g., layer "0" wiring & legend texts, RC-LIGHT on P004/P005)
            (if (and _keep (member _la _excl_lays)) (setq _keep nil))
            ; Also exclude left legend column items when _min_x_floor > 0 (e.g., X < frame_x1 + 5800)
            (if (and _keep (> _min_x_floor 0.0) (assoc 10 _ed) (not (= _et "INSERT")) (not (= _et "HATCH")) (not (= _et "DIMENSION")))
              (if (< (car (cdr (assoc 10 _ed))) _min_x_floor) (setq _keep nil)))
            (if _keep (ssadd _en _res))
            (setq _i (1+ _i)))))
      (if (> (sslength _res) 0)
        (progn
          (command "_.-WBLOCK" _outpath "" (list _ox _oy 0.0) _res "")
          (command "_.OOPS")))
      (sslength _res))

    ; 1. Greyscale Ground Floorplan Base (from P004: cleanest ground plan with full furniture & outer dims!)
    (setq _n_plan (_wblock_filtered 2037100.0 18700.0 2060500.0 37600.0 2036973.90 18583.08 "{bp_s}"
      '("画框" "强电箱" "0814JIANXIUK") '("0" "RC-LIGHT-天花灯具" "C-顶面设备（风口、换气扇、投影仪）") 2042000.0))

    ; 2. Greyscale Ceiling Plan Base (from P005: cleanest ceiling plan with AC fan-coils snj & outer dims!)
    (setq _n_ceil (_wblock_filtered 2071200.0 18700.0 2094600.0 37600.0 2071105.87 18583.08 "{bc_s}"
      '("画框" "0814JIANXIUK" "A$C766A0141") '("0" "RC-LIGHT-天花灯具" "C-顶面设备（风口、换气扇、投影仪）") 2076000.0))

    ; 3. P008 Colored Ceiling + Lighting Dim Base (exclude only 画框 & A$C766A0141 downlights!)
    (setq _n_p8 (_wblock_filtered 2180450.0 18700.0 2203800.0 37600.0 2180333.19 18583.08 "{b8_s}"
      '("画框" "A$C766A0141") '("0") 0.0))

    ; 4. P009 Sockets Background Base (full furniture + 73 appliance texts + EL-DIM + outer dims, excluding 画框, ma66, ma6!)
    (setq _n_p9 (_wblock_filtered 2216350.0 18700.0 2239800.0 37600.0 2216244.08 18583.08 "{b9_s}"
      '("画框" "ma66" "ma6") '("0") 0.0))

    ; ---------- PART B: DUMP ALL SMART OVERLAYS & SCHEMATIC ENTITIES FOR P001..P009 ----------
    (setq _f (open "{raw_s}" "w"))
    (defun _w (_s) (princ (strcat _s "\\n") _f))
    (_w (strcat "WBLOCK_COUNTS|" (itoa _n_plan) "|" (itoa _n_ceil) "|" (itoa _n_p8) "|" (itoa _n_p9)))

    (defun _safe_txt (_s)
      (if _s (vl-string-translate "\\n\\r\\t|" "    " _s) ""))

    (setq _target_blks '("SC-智能中央控制箱体" "强电箱" "0814JIANXIUK" "开关" "开合帘电机"
                         "烟雾报警器" "传感器" "2P-VIGI" "辅助电源" "GVS KNX 总线电源"
                         "GVS-BTDG-02-64.1两通道DALI网关" "zw$62A2" "warema控制盒"
                         "开闭执行器" "总开" "A$C766A0141" "A$C20453021" "ma66" "ma6"))

    (setq _sheets (list {sheet_lisp}))
    (foreach _sh _sheets
      (setq _sn (nth 0 _sh) _x1 (nth 1 _sh) _y1 (nth 2 _sh) _x2 (nth 3 _sh) _y2 (nth 4 _sh))
      (_w (strcat "SHEET|" _sn "|" (rtos _x1 2 4) "|" (rtos _y1 2 4)))
      (setq _ss (ssget "C" (list (+ _x1 50.0) (+ _y1 50.0)) (list (- _x2 50.0) (- _y2 50.0))))
      (if _ss
        (progn
          (setq _i 0)
          (while (< _i (sslength _ss))
            (setq _en (ssname _ss _i) _ed (entget _en) _et (cdr (assoc 0 _ed)) _la (cdr (assoc 8 _ed)))
            (setq _col (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
            (setq _tc (if (assoc 420 _ed) (cdr (assoc 420 _ed)) -1))
            (setq _lt (if (assoc 6 _ed) (cdr (assoc 6 _ed)) "ByLayer"))
            (setq _lts (if (assoc 48 _ed) (cdr (assoc 48 _ed)) 1.0))

            (cond
              ; 1. Smart/Module/Light/Socket INSERTs (with any ATTRIB sub-entities like ma66 离地高度!)
              ((and (= _et "INSERT") (member (cdr (assoc 2 _ed)) _target_blks))
                (setq _bn (cdr (assoc 2 _ed)) _ip (cdr (assoc 10 _ed))
                      _sx (cdr (assoc 41 _ed)) _sy (cdr (assoc 42 _ed))
                      _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0))
                (setq _attrs "")
                (if (= (if (assoc 66 _ed) (cdr (assoc 66 _ed)) 0) 1)
                  (progn
                    (setq _ae (entnext _en))
                    (while (and _ae (= (cdr (assoc 0 (entget _ae))) "ATTRIB"))
                      (setq _aed (entget _ae) _ap (cdr (assoc 10 _aed))
                            _ah (cdr (assoc 40 _aed)) _ar (if (assoc 50 _aed) (cdr (assoc 50 _aed)) 0.0)
                            _av (cdr (assoc 1 _aed)) _at (cdr (assoc 2 _aed))
                            _afl (if (assoc 70 _aed) (cdr (assoc 70 _aed)) 0))
                      (setq _attrs (strcat _attrs (if (= _attrs "") "" ";")
                                           _at "=" (_safe_txt _av) "@"
                                           (rtos (car _ap) 2 2) "," (rtos (cadr _ap) 2 2) ","
                                           (rtos _ah 2 2) "," (rtos _ar 2 4) "," (itoa _afl)))
                      (setq _ae (entnext _ae)))))
                (_w (strcat "INS|" _sn "|" _bn "|" _la "|" (itoa _col) "|"
                            (rtos (car _ip) 2 4) "|" (rtos (cadr _ip) 2 4) "|"
                            (rtos _sx 2 6) "|" (rtos _sy 2 6) "|" (rtos _rot 2 6) "|" _attrs)))

              ; 2. Sheet-specific vector overlays & schematic primitives:
              ;    - P002: ALL LINE, LWPOLYLINE, CIRCLE, ARC, MTEXT, TEXT (entire schematic!)
              ;    - P001: TEXT (the 7 module labels!)
              ;    - P003: layer 0 LWPOLYLINE/LINE/MTEXT (wiring, IR emitter marker, red callouts, legend)
              ;    - P004: layer 0 & RC-LIGHT-天花灯具 LWPOLYLINE/LINE/CIRCLE/MTEXT (orange 2*2.5 wires + 220V lamp circles)
              ;    - P005: layer 0 LWPOLYLINE/MTEXT (orange 2*1.5 + blue DALI wires)
              ;    - P006: layer 0 & RC-FIN-天花轮廓线 (non-col-8 = orange luminous panels!) LWPOLYLINE/LINE/MTEXT (cyan wires + red LED_LINE + orange panels)
              ;    - P007: layer 0 LINE/LWPOLYLINE/MTEXT (red LED_LINE + red callouts + note)
              ((or (= _sn "P002")
                   (and (= _sn "P001") (= _et "TEXT"))
                   (and (= _sn "P003") (= _la "0"))
                   (and (= _sn "P004") (or (= _la "0") (= _la "RC-LIGHT-天花灯具")))
                   (and (= _sn "P005") (= _la "0"))
                   (and (= _sn "P006") (or (= _la "0") (and (= _la "RC-FIN-天花轮廓线") (/= _col 8))))
                   (and (= _sn "P007") (= _la "0")))
                (cond
                  ((= _et "LINE")
                    (setq _p1 (cdr (assoc 10 _ed)) _p2 (cdr (assoc 11 _ed)))
                    (_w (strcat "LINE|" _sn "|" _la "|" (itoa _col) "|" (itoa _tc) "|" _lt "|" (rtos _lts 2 4) "|"
                                (rtos (car _p1) 2 3) "|" (rtos (cadr _p1) 2 3) "|"
                                (rtos (car _p2) 2 3) "|" (rtos (cadr _p2) 2 3))))
                  ((= _et "LWPOLYLINE")
                    (setq _fl (cdr (assoc 70 _ed)) _cw (if (assoc 43 _ed) (cdr (assoc 43 _ed)) 0.0))
                    (setq _pts "")
                    (foreach _g _ed
                      (if (= (car _g) 10)
                        (setq _pts (strcat _pts (if (= _pts "") "" ";") (rtos (cadr _g) 2 3) "," (rtos (caddr _g) 2 3)))))
                    (_w (strcat "POLY|" _sn "|" _la "|" (itoa _col) "|" (itoa _tc) "|" _lt "|" (rtos _lts 2 4) "|"
                                (itoa _fl) "|" (rtos _cw 2 3) "|" _pts)))
                  ((= _et "CIRCLE")
                    (setq _p1 (cdr (assoc 10 _ed)) _r (cdr (assoc 40 _ed)))
                    (_w (strcat "CIRC|" _sn "|" _la "|" (itoa _col) "|" _lt "|" (rtos _lts 2 4) "|"
                                (rtos (car _p1) 2 3) "|" (rtos (cadr _p1) 2 3) "|" (rtos _r 2 3))))
                  ((= _et "ARC")
                    (setq _p1 (cdr (assoc 10 _ed)) _r (cdr (assoc 40 _ed))
                          _a1 (cdr (assoc 50 _ed)) _a2 (cdr (assoc 51 _ed)))
                    (_w (strcat "ARC|" _sn "|" _la "|" (itoa _col) "|"
                                (rtos (car _p1) 2 3) "|" (rtos (cadr _p1) 2 3) "|" (rtos _r 2 3) "|"
                                (rtos _a1 2 6) "|" (rtos _a2 2 6))))
                  ((or (= _et "TEXT") (= _et "MTEXT"))
                    (setq _p1 (cdr (assoc 10 _ed)) _h (cdr (assoc 40 _ed))
                          _wd (if (assoc 41 _ed) (cdr (assoc 41 _ed)) 0.0)
                          _att (if (assoc 71 _ed) (cdr (assoc 71 _ed)) 1)
                          _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0))
                    ; Preserve full MTEXT (1 + 3 groups if any)
                    (setq _fulltxt "")
                    (foreach _g _ed
                      (if (or (= (car _g) 3) (= (car _g) 1))
                        (setq _fulltxt (strcat _fulltxt (cdr _g)))))
                    ; Encode newlines inside MTEXT as \\P so single-line TSV stays intact!
                    (while (vl-string-search "\\n" _fulltxt)
                      (setq _kp (vl-string-search "\\n" _fulltxt))
                      (setq _fulltxt (strcat (substr _fulltxt 1 _kp) "\\\\P" (substr _fulltxt (+ _kp 2)))))
                    (_w (strcat _et "|" _sn "|" _la "|" (itoa _col) "|" (rtos (car _p1) 2 3) "|" (rtos (cadr _p1) 2 3) "|"
                                (rtos _h 2 3) "|" (rtos _wd 2 3) "|" (itoa _att) "|" (rtos _rot 2 6) "|" _fulltxt)))
                ))
            )
            (setq _i (1+ _i))))))

    ; Also capture P001 red TEXT module labels directly via ssget "X" (in case missing Windows SHX font hides them from ssget "C")
    (setq _ss_p1t (ssget "X" '((0 . "TEXT") (410 . "Model"))))
    (if _ss_p1t
      (progn
        (setq _i 0)
        (while (< _i (sslength _ss_p1t))
          (setq _ed (entget (ssname _ss_p1t _i)) _p1 (cdr (assoc 10 _ed)))
          (if (and (>= (car _p1) 1935190.0) (<= (car _p1) 1962373.0)
                   (>= (cadr _p1) 18412.0) (<= (cadr _p1) 37634.0))
            (_w (strcat "TEXT|P001|" (cdr (assoc 8 _ed)) "|" (itoa (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256)) "|"
                        (rtos (car _p1) 2 3) "|" (rtos (cadr _p1) 2 3) "|"
                        (rtos (cdr (assoc 40 _ed)) 2 3) "|0.0|1|0.0|" (cdr (assoc 1 _ed)))))
          (setq _i (1+ _i)))))

    (close _f)
    "export_jjf_done"
    """

    print("2. Exporting 4 clean WBLOCK architectural bases + full P001-P009 smart overlays...")
    res = server._run_lisp(lisp, timeout=180)
    print("   Result:", res)

    raw = RAW_DUMP.read_bytes()
    try:
        txt = raw.decode("utf-8")
    except UnicodeDecodeError:
        txt = raw.decode("gb18030", errors="replace")

    data: dict[str, dict] = {k: {"inserts": [], "lines": [], "polys": [], "circles": [], "arcs": [], "texts": []} for k in SHEETS}
    wblock_counts = ""

    for line in txt.splitlines():
        if not line:
            continue
        parts = line.split("|")
        tag = parts[0]
        if tag == "WBLOCK_COUNTS":
            wblock_counts = line
            continue
        if tag == "SHEET":
            continue
        sn = parts[1]
        ox, oy, _, _ = SHEETS[sn]

        if tag == "INS":
            _, _, bn, lay, col, ix, iy, sx, sy, rot, attrs_s = parts[0], parts[1], parts[2], parts[3], int(parts[4]), float(parts[5]), float(parts[6]), float(parts[7]), float(parts[8]), float(parts[9]), "|".join(parts[10:])
            scx_name, wcx, wcy, adj_rot = compute_true_center(bn, ix, iy, sx, sy, rot, meta)
            # Filter out items that belong to adjacent sheets (whose true center lies outside [0..27200, 0..19250])
            lx, ly = wcx - ox, wcy - oy
            if not (-300.0 <= lx <= 27500.0 and -300.0 <= ly <= 19500.0):
                continue
            attrs = []
            if attrs_s:
                for tok in attrs_s.split(";"):
                    if "=" in tok and "@" in tok:
                        k_at, rest = tok.split("=", 1)
                        val, coords = rest.rsplit("@", 1)
                        ax, ay, ah, ar, afl = coords.split(",")
                        attrs.append({
                            "tag": k_at,
                            "value": val,
                            "x": round(float(ax) - ox, 2),
                            "y": round(float(ay) - oy, 2),
                            "h": round(float(ah), 2),
                            "rot": round(float(ar), 4),
                            "flags": int(afl),
                        })
            data[sn]["inserts"].append({
                "src": bn,
                "scx": scx_name,
                "layer": lay,
                "color": col,
                "x": round(lx, 2),
                "y": round(ly, 2),
                "sx": round(sx, 6),
                "sy": round(sy, 6),
                "rot": round(adj_rot, 6),
                "attrs": attrs,
            })
        elif tag == "LINE":
            _, _, lay, col, tc, lt, lts, x1, y1, x2, y2 = parts
            lx1, ly1, lx2, ly2 = float(x1) - ox, float(y1) - oy, float(x2) - ox, float(y2) - oy
            if not (-200 <= min(lx1, lx2) and max(lx1, lx2) <= 27400 and -200 <= min(ly1, ly2) and max(ly1, ly2) <= 19400):
                continue
            data[sn]["lines"].append({
                "layer": lay, "color": int(col), "tc": int(tc), "lt": lt, "lts": float(lts),
                "x1": round(lx1, 2), "y1": round(ly1, 2), "x2": round(lx2, 2), "y2": round(ly2, 2),
            })
        elif tag == "POLY":
            _, _, lay, col, tc, lt, lts, fl, cw, pts_s = parts[0], parts[1], parts[2], int(parts[3]), int(parts[4]), parts[5], float(parts[6]), int(parts[7]), float(parts[8]), parts[9]
            pts = []
            for pt in pts_s.split(";"):
                if "," in pt:
                    px, py = pt.split(",")
                    pts.append([round(float(px) - ox, 2), round(float(py) - oy, 2)])
            if not pts:
                continue
            xs = [p[0] for p in pts]
            ys = [p[1] for p in pts]
            if max(xs) < -200 or min(xs) > 27400 or max(ys) < -200 or min(ys) > 19400:
                continue
            data[sn]["polys"].append({
                "layer": lay, "color": col, "tc": tc, "lt": lt, "lts": lts,
                "closed": bool(fl & 1), "cw": cw, "pts": pts,
            })
        elif tag == "CIRC":
            _, _, lay, col, lt, lts, cx, cy, r = parts
            lx, ly = float(cx) - ox, float(cy) - oy
            if not (-200 <= lx <= 27400 and -200 <= ly <= 19400):
                continue
            data[sn]["circles"].append({
                "layer": lay, "color": int(col), "lt": lt, "lts": float(lts),
                "x": round(lx, 2), "y": round(ly, 2), "r": round(float(r), 2),
            })
        elif tag == "ARC":
            _, _, lay, col, cx, cy, r, a1, a2 = parts
            lx, ly = float(cx) - ox, float(cy) - oy
            if not (-200 <= lx <= 27400 and -200 <= ly <= 19400):
                continue
            data[sn]["arcs"].append({
                "layer": lay, "color": int(col),
                "x": round(lx, 2), "y": round(ly, 2), "r": round(float(r), 2),
                "a1": round(float(a1), 6), "a2": round(float(a2), 6),
            })
        elif tag in ("TEXT", "MTEXT"):
            _, _, lay, col, px, py, h, wd, att, rot = parts[0], parts[1], parts[2], int(parts[3]), float(parts[4]), float(parts[5]), float(parts[6]), float(parts[7]), int(parts[8]), float(parts[9])
            body = "|".join(parts[10:])
            lx, ly = px - ox, py - oy
            if not (-200 <= lx <= 27400 and -200 <= ly <= 19400):
                continue
            data[sn]["texts"].append({
                "kind": tag, "layer": lay, "color": col,
                "x": round(lx, 2), "y": round(ly, 2),
                "h": round(h, 2), "w": round(wd, 2), "attach": att, "rot": round(rot, 6),
                "raw": body,
            })

    DATA_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print("3.", wblock_counts)
    print(f"4. Saved structured smart data JSON: {DATA_JSON} ({DATA_JSON.stat().st_size:,} bytes)")
    for sn, d in data.items():
        print(
            f"   {sn}: inserts={len(d['inserts']):3d}  polys={len(d['polys']):3d}  "
            f"lines={len(d['lines']):3d}  circs={len(d['circles']):2d}  "
            f"arcs={len(d['arcs']):2d}  texts={len(d['texts']):2d}"
        )
    for p in (base_plan, base_ceil, base_p008, base_p009):
        print(f"   WBLOCK {p.name}: exists={p.exists()} size={p.stat().st_size if p.exists() else 0:,} bytes")


if __name__ == "__main__":
    main()

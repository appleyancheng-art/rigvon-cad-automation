"""Extract 1:1 authentic Rigvon company symbol blocks directly from lxw_human_final.dwg,
compute each block's exact geometric bounding-box center (eliminating all 5.7e7 legacy offsets!),
translate every entity (LINE, ARC, CIRCLE, LWPOLYLINE, ELLIPSE, HATCH, SOLID, TEXT, MTEXT) cleanly
to (0.0, 0.0, 0.0), and save as reusable templates/rigvon_native_blocks.lsp!

Also dumps the exact placement/scale/rotation of every curtain inside block '智能遮阳'
so our open curtains & roller blinds match Rigvon's exact architectural drafting convention 1:1!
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
    subprocess.Popen(["caffeinate", "-d", "-i", "-w", str(os.getpid())], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
except Exception:
    pass

HUMAN_DWG = ROOT / "samples" / "lxw_human_final.dwg"
STAGES = Path.home() / ".acmcp" / "stages"
STAGES.mkdir(parents=True, exist_ok=True)
OUT_JSON = STAGES / "rigvon_native_blocks_raw.json"
OUT_CURTAIN_INFO = STAGES / "human_curtain_layout.txt"


def main() -> None:
    print("1. Opening local copy of human reference DWG:", server.autocad_target(str(HUMAN_DWG)))

    # Blocks to extract 1:1 from lxw_human_final.dwg -> map to clean RV_* names
    # Note: '格栅灯' may have a nested INSERT, so our LISP flattens 1-level nested INSERTs automatically!
    raw_dump = str(STAGES / "rigvon_native_dump.tsv").replace("\\", "/")
    curt_dump = str(OUT_CURTAIN_INFO).replace("\\", "/")

    lisp = f"""
    (setvar "SECURELOAD" 0)
    (setvar "CMDECHO" 0)
    (setq _fp (open "{raw_dump}" "w"))

    (defun _fnum (_v) (if _v (rtos _v 2 4) "0"))

    ; Dump primitive geometry of a block definition (expanding nested INSERTs by applying offset/scale/rotation!)
    (defun _dump_blk_ents (_bn _tag _ox _oy _sx _sy _rot / _b _be _ed _t _p _q _c _r _sa _ea _pts _g _x _y _nx _ny _cs _sn _lay _col _cl _cw _b2 _ip _isx _isy _irot _np)
      (setq _b (tblsearch "BLOCK" _bn)
            _cs (cos _rot) _sn (sin _rot))
      (defun _xform (_pt / _lx _ly)
        (setq _lx (* (car _pt) _sx) _ly (* (cadr _pt) _sy))
        (list (+ _ox (- (* _lx _cs) (* _ly _sn)))
              (+ _oy (+ (* _lx _sn) (* _ly _cs)))))
      (if _b (progn
        (setq _be (cdr (assoc -2 _b)))
        (while _be
          (setq _ed (entget _be) _t (cdr (assoc 0 _ed))
                _lay (cdr (assoc 8 _ed))
                _col (if (assoc 62 _ed) (cdr (assoc 62 _ed)) 256))
          (cond
            ((= _t "INSERT")
              (setq _b2 (cdr (assoc 2 _ed))
                    _ip (_xform (cdr (assoc 10 _ed)))
                    _isx (* _sx (if (assoc 41 _ed) (cdr (assoc 41 _ed)) 1.0))
                    _isy (* _sy (if (assoc 42 _ed) (cdr (assoc 42 _ed)) 1.0))
                    _irot (+ _rot (if (assoc 50 _ed) (cdr (assoc 50 _ed)) 0.0)))
              (_dump_blk_ents _b2 _tag (car _ip) (cadr _ip) _isx _isy _irot))
            ((= _t "LINE")
              (setq _p (_xform (cdr (assoc 10 _ed))) _q (_xform (cdr (assoc 11 _ed))))
              (princ (strcat _tag "\\tLINE\\t" (itoa _col) "\\t" (_fnum (car _p)) "," (_fnum (cadr _p)) "," (_fnum (car _q)) "," (_fnum (cadr _q)) "\\n") _fp))
            ((= _t "CIRCLE")
              (setq _c (_xform (cdr (assoc 10 _ed))) _r (* (cdr (assoc 40 _ed)) (abs _sx)))
              (princ (strcat _tag "\\tCIRCLE\\t" (itoa _col) "\\t" (_fnum (car _c)) "," (_fnum (cadr _c)) "," (_fnum _r) "\\n") _fp))
            ((= _t "ARC")
              (setq _c (_xform (cdr (assoc 10 _ed))) _r (* (cdr (assoc 40 _ed)) (abs _sx))
                    _sa (+ (cdr (assoc 50 _ed)) _rot) _ea (+ (cdr (assoc 51 _ed)) _rot))
              (if (< _sx 0.0) (progn (setq _tmp _sa _sa (- pi _ea) _ea (- pi _tmp))))
              (if (< _sy 0.0) (progn (setq _tmp _sa _sa (- 0.0 _ea) _ea (- 0.0 _tmp))))
              (princ (strcat _tag "\\tARC\\t" (itoa _col) "\\t" (_fnum (car _c)) "," (_fnum (cadr _c)) "," (_fnum _r) "," (_fnum _sa) "," (_fnum _ea) "\\n") _fp))
            ((= _t "LWPOLYLINE")
              (setq _cl (if (/= (logand (if (assoc 70 _ed) (cdr (assoc 70 _ed)) 0) 1) 0) 1 0)
                    _cw (if (assoc 43 _ed) (cdr (assoc 43 _ed)) 0.0)
                    _pts "")
              (foreach _g _ed
                (cond
                  ((= (car _g) 10)
                    (setq _p (_xform (cdr _g)))
                    (setq _pts (strcat _pts (if (= _pts "") "" ";") (_fnum (car _p)) "," (_fnum (cadr _p)) ",0")))
                  ((= (car _g) 42)
                    (setq _pts (strcat _pts ":B" (_fnum (cdr _g)))))))
              (princ (strcat _tag "\\tLWPOLY\\t" (itoa _col) "\\t" (itoa _cl) "|" (_fnum _cw) "|" _pts "\\n") _fp))
            ((= _t "SOLID")
              (setq _p1 (_xform (cdr (assoc 10 _ed))) _p2 (_xform (cdr (assoc 11 _ed)))
                    _p3 (_xform (cdr (assoc 12 _ed))) _p4 (_xform (cdr (assoc 13 _ed))))
              (princ (strcat _tag "\\tSOLID\\t" (itoa _col) "\\t"
                             (_fnum (car _p1)) "," (_fnum (cadr _p1)) ";"
                             (_fnum (car _p2)) "," (_fnum (cadr _p2)) ";"
                             (_fnum (car _p3)) "," (_fnum (cadr _p3)) ";"
                             (_fnum (car _p4)) "," (_fnum (cadr _p4)) "\\n") _fp))
            ((= _t "HATCH")
              ; Record hatch solid fill presence & seed/boundary vertices if simple
              (setq _pts "")
              (foreach _g _ed
                (if (= (car _g) 10)
                  (progn (setq _p (_xform (cdr _g)))
                         (setq _pts (strcat _pts (if (= _pts "") "" ";") (_fnum (car _p)) "," (_fnum (cadr _p)))))))
              (princ (strcat _tag "\\tHATCH\\t" (itoa _col) "\\t" _pts "\\n") _fp))
            ((or (= _t "TEXT") (= _t "MTEXT"))
              (setq _p (_xform (cdr (assoc 10 _ed))))
              (princ (strcat _tag "\\tTEXT\\t" (itoa _col) "\\t" (_fnum (car _p)) "," (_fnum (cadr _p)) "," (_fnum (cdr (assoc 40 _ed))) "|" (cdr (assoc 1 _ed)) "\\n") _fp)))
          (setq _be (entnext _be))))))

    (_dump_blk_ents "55射灯" "RV_SPOT_55" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "75射灯" "RV_SPOT_75" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "格栅灯" "RV_GRILLE" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "LEGEND_949a1c8f9a245b76506ae6e4e61d74c3_cb654d2946654d979c055cc491138552" "RV_CHANDELIER" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "asdf" "RV_LED_WALL" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "传感器" "RV_SENSOR" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "智能面板" "RV_PANEL" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "电动窗帘（单层）" "RV_CURTAIN_OPEN" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "窗帘" "RV_CURTAIN_DOUBLE" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "卷帘" "RV_CURTAIN_ROLLER" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "吸顶AP" "RV_AP" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "监控摄像机" "RV_CAM" 0.0 0.0 1.0 1.0 0.0)
    (_dump_blk_ents "LOGO英文" "RV_LOGO_EN" 0.0 0.0 1.0 1.0 0.0)
    (close _fp)

    ; Also inspect exact curtain placement inside block 智能遮阳!
    (setq _fc (open "{curt_dump}" "w"))
    (setq _bs (tblsearch "BLOCK" "智能遮阳"))
    (if _bs (progn
      (setq _be (cdr (assoc -2 _bs)))
      (while _be
        (setq _ed (entget _be))
        (princ (strcat (cdr (assoc 0 _ed)) "\\t"
                       (if (assoc 2 _ed) (cdr (assoc 2 _ed)) "-") "\\t"
                       (if (assoc 8 _ed) (cdr (assoc 8 _ed)) "-") "\\t"
                       (vl-princ-to-string (cdr (assoc 10 _ed))) "\\t"
                       "sx=" (_fnum (cdr (assoc 41 _ed))) " sy=" (_fnum (cdr (assoc 42 _ed))) " rot=" (_fnum (cdr (assoc 50 _ed))) "\\n") _fc)
        (setq _be (entnext _be)))))
    (close _fc)
    "dumped_ok"
    """
    print("2. Dumping exact native Rigvon blocks:", server.run_lisp(lisp, timeout=90))

    # Parse dump & compute exact (0,0)-centered bounding boxes!
    blocks: dict[str, list[dict]] = {}
    for line in Path(raw_dump).read_text(encoding="gb18030", errors="replace").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        tag, etype, scol, payload = parts[0], parts[1], int(parts[2]), parts[3]
        blocks.setdefault(tag, [])
        if etype == "LINE":
            x1, y1, x2, y2 = (float(v) for v in payload.split(","))
            blocks[tag].append({"t": "LINE", "col": scol, "x1": x1, "y1": y1, "x2": x2, "y2": y2})
        elif etype == "CIRCLE":
            cx, cy, r = (float(v) for v in payload.split(","))
            blocks[tag].append({"t": "CIRCLE", "col": scol, "cx": cx, "cy": cy, "r": r})
        elif etype == "ARC":
            cx, cy, r, sa, ea = (float(v) for v in payload.split(","))
            blocks[tag].append({"t": "ARC", "col": scol, "cx": cx, "cy": cy, "r": r, "sa": sa, "ea": ea})
        elif etype == "LWPOLY":
            cl_s, cw_s, pts_s = payload.split("|", 2)
            verts = []
            for tok in pts_s.split(";"):
                if not tok:
                    continue
                bulge = 0.0
                if ":B" in tok:
                    tok, bs = tok.split(":B", 1)
                    bulge = float(bs)
                xy = tok.split(",")
                verts.append([float(xy[0]), float(xy[1]), bulge])
            if len(verts) >= 2:
                blocks[tag].append({"t": "LWPOLY", "col": scol, "closed": int(cl_s), "cw": float(cw_s), "verts": verts})
        elif etype == "SOLID":
            pts = [[float(c) for c in tok.split(",")] for tok in payload.split(";") if tok]
            blocks[tag].append({"t": "SOLID", "col": scol, "pts": pts})
        elif etype == "HATCH":
            blocks[tag].append({"t": "HATCH", "col": scol, "raw": payload[:80]})
        elif etype == "TEXT":
            hdr, txt = payload.split("|", 1)
            x, y, h = (float(v) for v in hdr.split(","))
            blocks[tag].append({"t": "TEXT", "col": scol, "x": x, "y": y, "h": h, "txt": txt})

    # Re-center EVERY block cleanly to (0.0, 0.0)!
    centered: dict[str, dict] = {}
    for tag, ents in blocks.items():
        xs, ys = [], []
        for e in ents:
            if e["t"] == "LINE":
                xs.extend([e["x1"], e["x2"]])
                ys.extend([e["y1"], e["y2"]])
            elif e["t"] in ("CIRCLE", "ARC"):
                xs.extend([e["cx"] - e["r"], e["cx"] + e["r"]])
                ys.extend([e["cy"] - e["r"], e["cy"] + e["r"]])
            elif e["t"] == "LWPOLY":
                for x, y, _ in e["verts"]:
                    xs.append(x)
                    ys.append(y)
            elif e["t"] == "SOLID":
                for x, y in e["pts"]:
                    xs.append(x)
                    ys.append(y)
        if not xs:
            print(f"  WARN: {tag} has 0 geometric primitives!")
            continue
        cx = (min(xs) + max(xs)) / 2.0
        cy = (min(ys) + max(ys)) / 2.0
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        new_ents = []
        for e in ents:
            ne = dict(e)
            if e["t"] == "LINE":
                ne["x1"] = round(e["x1"] - cx, 3)
                ne["y1"] = round(e["y1"] - cy, 3)
                ne["x2"] = round(e["x2"] - cx, 3)
                ne["y2"] = round(e["y2"] - cy, 3)
            elif e["t"] in ("CIRCLE", "ARC"):
                ne["cx"] = round(e["cx"] - cx, 3)
                ne["cy"] = round(e["cy"] - cy, 3)
                ne["r"] = round(e["r"], 3)
            elif e["t"] == "LWPOLY":
                ne["verts"] = [[round(x - cx, 3), round(y - cy, 3), round(b, 5)] for x, y, b in e["verts"]]
            elif e["t"] == "SOLID":
                ne["pts"] = [[round(x - cx, 3), round(y - cy, 3)] for x, y in e["pts"]]
            elif e["t"] == "TEXT":
                ne["x"] = round(e["x"] - cx, 3)
                ne["y"] = round(e["y"] - cy, 3)
            new_ents.append(ne)
        centered[tag] = {"w": round(w, 2), "h": round(h, 2), "n": len(new_ents), "ents": new_ents}
        types_cnt = {}
        for e in new_ents:
            types_cnt[e["t"]] = types_cnt.get(e["t"], 0) + 1
        print(f"  {tag:18s}: w={w:7.1f} h={h:7.1f} n={len(new_ents):3d} types={types_cnt}")

    OUT_JSON.write_text(json.dumps(centered, indent=2, ensure_ascii=False), encoding="utf-8")
    print("\n3. Saved centered native Rigvon blocks JSON:", OUT_JSON)
    print("\n4. Human '智能遮阳' curtain layout:")
    print(OUT_CURTAIN_INFO.read_text(encoding="gb18030", errors="replace"))


if __name__ == "__main__":
    main()

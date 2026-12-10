"""End-to-end basic read/write verification for AutoCAD 2026 via autocad-mac-mcp."""
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402


def main() -> None:
    dxf_path = str(ROOT / "tests" / "test_base.dxf")
    dwg_out = str(ROOT / "tests" / f"test_saved_{int(time.time())}.dwg")
    Path(dwg_out).unlink(missing_ok=True)

    print("=== 1. Target & Open Drawings ===")
    print("target:", server.autocad_target(dxf_path))
    print("drawings:\n" + server.autocad_drawings())

    print("\n=== 2. Read Drawing Info & Entities ===")
    print("info:", server.autocad_drawing_info())
    print("entities:\n" + server.autocad_entities())

    # Read block attributes of existing RV_TEST_DEVICE
    attrs_before = server.autocad_lisp("""
      (setq _ss (ssget "_X" '((0 . "INSERT") (2 . "RV_TEST_DEVICE"))))
      (setq _res nil)
      (if _ss (progn
        (setq _en (ssname _ss 0) _nxt (entnext _en))
        (while (and _nxt (= (cdr (assoc 0 (entget _nxt))) "ATTRIB"))
          (setq _ed (entget _nxt))
          (setq _res (cons (cons (cdr (assoc 2 _ed)) (cdr (assoc 1 _ed))) _res))
          (setq _nxt (entnext _nxt)))))
      (reverse _res)
    """)
    print("existing block attrs:", attrs_before)

    print("\n=== 3. Draw Line, Chinese Text, and Insert Block ===")
    draw_res = server.autocad_draw([
        {"type": "line", "layer": "RV-BUS", "points": [[0, -20], [300, -20]]},
        {"type": "text", "layer": "RV-TEXT", "points": [[10, 130]], "height": 10, "text": "睿光智能 KNX 调光测试"},
        {"type": "insert", "layer": "RV-EQPT", "block": "RV_TEST_DEVICE", "points": [[200, 50]], "scale": 1.0, "rotation": 0},
    ])
    print("draw result:", draw_res)

    print("\n=== 4. Modify Entity Layer/Color & Modify Block Attribute ===")
    # Find the new RV-BUS line handle and change its color to 1 (red)
    ents_after_draw = server.autocad_entities(layer="RV-BUS", types="LINE")
    print("RV-BUS entities:\n" + ents_after_draw)
    line_handle = ents_after_draw.splitlines()[1].split("\t")[0]
    mod_res = server.autocad_modify([line_handle], color=1)
    print("modify line color:", mod_res)

    # Modify DEV_ID attribute of any RV_TEST_DEVICE that has ATTRIBs
    attr_mod = server.autocad_lisp("""
      (setq _ss (ssget "_X" '((0 . "INSERT") (2 . "RV_TEST_DEVICE"))))
      (setq _changed 0 _i 0)
      (if _ss (while (< _i (sslength _ss))
        (setq _en (ssname _ss _i) _nxt (entnext _en))
        (while (and _nxt (= (cdr (assoc 0 (entget _nxt))) "ATTRIB"))
          (setq _ed (entget _nxt))
          (if (= (cdr (assoc 2 _ed)) "DEV_ID")
            (progn
              (entmod (subst (cons 1 "KNX-01-MOD") (assoc 1 _ed) _ed))
              (entupd _en)
              (setq _changed (1+ _changed))))
          (setq _nxt (entnext _nxt)))
        (setq _i (1+ _i))))
      _changed
    """)
    print("attribute modified count:", attr_mod)

    print("\n=== 5. Save As DWG, Close, Reopen & Verify ===")
    print("saveas:", server.autocad_file("saveas", dwg_out))
    print("close:", server.autocad_file("close"))
    time.sleep(1.0)
    print("reopen:", server.autocad_target(dwg_out))
    print("reopened info:", server.autocad_drawing_info())
    print("reopened entities:\n" + server.autocad_entities())

    reopened_text = server.autocad_lisp("""
      (setq _ss (ssget "_X" '((0 . "TEXT"))))
      (if _ss (cdr (assoc 1 (entget (ssname _ss 0)))) "NONE")
    """)
    print("reopened Chinese text:", reopened_text)

    reopened_attrs = server.autocad_lisp("""
      (setq _ss (ssget "_X" '((0 . "INSERT") (2 . "RV_TEST_DEVICE"))))
      (setq _res nil)
      (if _ss (progn
        (setq _i 0)
        (while (< _i (sslength _ss))
          (setq _en (ssname _ss _i) _nxt (entnext _en))
          (while (and _nxt (= (cdr (assoc 0 (entget _nxt))) "ATTRIB"))
            (setq _ed (entget _nxt))
            (if (= (cdr (assoc 2 _ed)) "DEV_ID")
              (setq _res (cons (cdr (assoc 1 _ed)) _res)))
            (setq _nxt (entnext _nxt)))
          (setq _i (1+ _i)))))
      (reverse _res)
    """)
    print("reopened block DEV_ID attrs:", reopened_attrs)


if __name__ == "__main__":
    main()

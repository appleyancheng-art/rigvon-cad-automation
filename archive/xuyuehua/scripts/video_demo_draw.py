"""One-take video demo script: draw all 6346 entities on a pre-opened blank canvas."""
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["ACMCP_KEEP_FOCUS"] = "1"
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

STAGES_DIR = Path.home() / ".acmcp" / "stages"

STAGES = [
    ("1/8 图框与图例", "stage_1_frames.lsp"),
    ("2/8 建筑底图", "stage_2_baseplans.lsp"),
    ("3/8 智能设备与灯具", "stage_3_devices.lsp"),
    ("4/8 多段线与填充", "stage_4_poly_hatch.lsp"),
    ("5/8 结构线条", "stage_5_lines_0.lsp"),
    ("6/8 强弱电与EIB/灯带布线", "stage_6_wiring_splines.lsp"),
    ("7/8 圆弧与网络线", "stage_7_arcs_circles.lsp"),
    ("8/8 尺寸标注与施工规范", "stage_8_dims_texts.lsp"),
]


def main() -> None:
    print("Starting live video drawing demo...")
    time.sleep(1.0)
    for label, fname in STAGES:
        fpath = str(STAGES_DIR / fname).replace("\\", "/")
        res = server.run_lisp(
            f'(setq _ok 0 _fail 0) (load "{fpath}") (command "_.REGEN") (list _ok _fail)',
            timeout=180,
        )
        print(f"[{label}] -> {res}")
        time.sleep(0.4)

    # Zoom back to the 13-page window (avoid ZOOM _E since a block origin sits at x=5.7e7)
    server.run_lisp('(command "_.ZOOM" "_W" (quote (270000.0 315000.0)) (quote (755000.0 348000.0))) (command "_.REGEN") "done"', timeout=60)
    print("QSAVE:", server.autocad_file("save"))
    print("Video demo drawing completed!")


if __name__ == "__main__":
    main()

"""Reusable AutoCAD 2026 for Mac drawing engine for Rigvon IntelliCasa."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

DEFAULT_TEMPLATE = ROOT / "templates" / "rigvon_template.dwg"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _build_rigvon_standard_blocks_lisp() -> str:
    """Return AutoLISP that defines clean (0,0)-centered Rigvon device blocks matching the top legend bar."""
    # All internal entities live on layer "0" with color 0 (ByBlock) so INSERT inherits target layer color!
    def _circ(r: float) -> str:
        return f'(entmake (list (cons 0 "CIRCLE") (cons 8 "0") (cons 62 0) (cons 10 (quote (0.0 0.0 0.0))) (cons 40 {r})))'

    def _ln(x1: float, y1: float, x2: float, y2: float) -> str:
        return (
            f'(entmake (list (cons 0 "LINE") (cons 8 "0") (cons 62 0) '
            f'(cons 10 (list {x1} {y1} 0.0)) (cons 11 (list {x2} {y2} 0.0))))'
        )

    def _pl(pts: list[tuple[float, float]], closed: bool = False) -> str:
        vs = " ".join(f"(cons 10 (list {x} {y}))" for x, y in pts)
        return (
            f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 "0") (cons 62 0) '
            f'(cons 100 "AcDbPolyline") (cons 90 {len(pts)}) (cons 70 {1 if closed else 0}) {vs}))'
        )

    def _blk(name: str, body: list[str]) -> str:
        inner = "\n  ".join(body)
        return (
            f'(if (not (tblsearch "BLOCK" "{name}")) (progn\n'
            f'  (entmake (list (cons 0 "BLOCK") (cons 2 "{name}") (cons 70 0) (cons 10 (quote (0.0 0.0 0.0)))))\n'
            f'  {inner}\n'
            f'  (entmake (quote ((0 . "ENDBLK"))))))'
        )

    # Open curtain wavy zigzag track (width 1100mm, height 76mm, end motor cap)
    open_pts = []
    n_waves = 16
    w_open = 1040.0
    for i in range(n_waves + 1):
        x = -w_open / 2.0 + i * (w_open / n_waves)
        y = 36.0 if (i % 2 == 0) else -36.0
        open_pts.append((round(x, 1), y))
    open_body = [
        _pl(open_pts, closed=False),
        _pl([(w_open / 2.0, -40.0), (w_open / 2.0 + 65.0, -40.0), (w_open / 2.0 + 65.0, 40.0), (w_open / 2.0, 40.0)], closed=True),
    ]

    # Roller blind double parallel rail + fine diagonal pleats (width 900mm, height 64mm)
    roll_pts = []
    n_pleats = 20
    w_roll = 900.0
    for i in range(n_pleats + 1):
        x = -w_roll / 2.0 + i * (w_roll / n_pleats)
        y = 26.0 if (i % 2 == 0) else -26.0
        roll_pts.append((round(x, 1), y))
    roll_body = [
        _ln(-w_roll / 2.0, 32.0, w_roll / 2.0, 32.0),
        _ln(-w_roll / 2.0, -32.0, w_roll / 2.0, -32.0),
        _pl(roll_pts, closed=False),
    ]

    blocks = [
        # 55mm small spotlight (double concentric circle + crosshairs)
        _blk("RV_SPOT_55", [
            _circ(24.0), _circ(30.0),
            _ln(-50.0, 0.0, 50.0, 0.0), _ln(0.0, -50.0, 0.0, 50.0),
        ]),
        # 75mm large spotlight (clearly larger concentric circle + crosshairs)
        _blk("RV_SPOT_75", [
            _circ(40.0), _circ(48.0),
            _ln(-76.0, 0.0, 76.0, 0.0), _ln(0.0, -76.0, 0.0, 76.0),
        ]),
        # 280x36mm magnetic grille light (3-cell vertical bar)
        _blk("RV_GRILLE", [
            _pl([(-28.0, -140.0), (28.0, -140.0), (28.0, 140.0), (-28.0, 140.0)], closed=True),
            _ln(-28.0, -47.0, 28.0, -47.0),
            _ln(-28.0, 47.0, 28.0, 47.0),
            _ln(0.0, -140.0, 0.0, 140.0),
        ]),
        # Presence sensor (35mm ceiling cutout, green double circle + crosshairs)
        _blk("RV_SENSOR", [
            _circ(54.0), _circ(72.0),
            _ln(-96.0, 0.0, 96.0, 0.0), _ln(0.0, -96.0, 0.0, 96.0),
        ]),
        # KNX Smart Panel (clean 190x190 switch plate with inner frame + 2x2 button grid)
        _blk("RV_PANEL", [
            _pl([(-95.0, -95.0), (95.0, -95.0), (95.0, 95.0), (-95.0, 95.0)], closed=True),
            _pl([(-68.0, -68.0), (68.0, -68.0), (68.0, 68.0), (-68.0, 68.0)], closed=True),
            _ln(-68.0, 0.0, 68.0, 0.0),
            _ln(0.0, -68.0, 0.0, 68.0),
        ]),
        _blk("RV_CURTAIN_OPEN", open_body),
        _blk("RV_CURTAIN_ROLLER", roll_body),
    ]
    return "\n".join(blocks)


class RigvonCadSession:
    """Manage a clean AutoCAD 2026 drawing session on a template copy."""

    def __init__(self, work_name: str | None = None, keep_focus: bool = True) -> None:
        if keep_focus:
            os.environ["ACMCP_KEEP_FOCUS"] = "1"
        ts = int(time.time())
        self.work_dwg = ROOT / "outputs" / (work_name or f"work_{ts}.dwg")
        self.work_dwg.parent.mkdir(parents=True, exist_ok=True)
        self._forms: list[str] = []
        # Prevent macOS display sleep while this AutoCAD automation process is actively running
        try:
            subprocess.Popen(
                ["caffeinate", "-d", "-i", "-w", str(os.getpid())],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except Exception:
            pass

    def open_blank_canvas(
        self,
        template: Path = DEFAULT_TEMPLATE,
        zoom_window: tuple[float, float, float, float] = (300000.0, 314000.0, 640000.0, 342000.0),
    ) -> str:
        """Copy template to unique ASCII work file, clear modelspace, define standard blocks, and set safe vars."""
        try:
            cur_name = server.run_lisp('(getvar "DWGNAME")', timeout=10).strip('"')
        except Exception:
            cur_name = ""
        if cur_name != self.work_dwg.name:
            self.work_dwg.unlink(missing_ok=True)
            shutil.copy2(template, self.work_dwg)
            target_res = server.autocad_target(str(self.work_dwg))
        else:
            target_res = f"ready: {cur_name}"

        x1, y1, x2, y2 = zoom_window
        adir = str(Path.home() / ".acmcp").replace("\\", "/")
        sdir = str(Path.home() / ".acmcp" / "stages").replace("\\", "/")
        blk_defs = _build_rigvon_standard_blocks_lisp()
        dash_lt = (
            '(if (not (tblsearch "LTYPE" "DASHED")) '
            '(entmake (quote ((0 . "LTYPE") (100 . "AcDbSymbolTableRecord") (100 . "AcDbLinetypeTableRecord") '
            '(2 . "DASHED") (70 . 0) (3 . "Dashed __ __ __") (72 . 65) (73 . 2) (40 . 19.05) '
            '(49 . 12.7) (74 . 0) (49 . -6.35) (74 . 0)))))'
        )
        server.run_lisp(
            f"""
            (setvar "SECURELOAD" 0)
            (setvar "TRUSTEDPATHS" (strcat (getvar "TRUSTEDPATHS") ";{adir};{sdir}"))
            (setvar "CECOLOR" "BYLAYER")
            (setvar "CELTYPE" "BYLAYER")
            (setvar "OSMODE" 0)
            (setq _ss (ssget "_X" (quote ((410 . "Model")))))
            (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i)))))
            {dash_lt}
            {blk_defs}
            (command "_.ZOOM" "_W" (quote ({x1} {y1})) (quote ({x2} {y2})))
            (command "_.REGEN")
            "ready"
            """,
            timeout=90,
        )
        return target_res

    def add_line(self, layer: str, p1: tuple[float, float], p2: tuple[float, float], color: int = 256) -> None:
        self._forms.append(
            f'(entmake (list (cons 0 "LINE") (cons 8 {_lsp_str(layer)}) (cons 62 {color}) '
            f'(cons 10 (list {p1[0]} {p1[1]} 0.0)) (cons 11 (list {p2[0]} {p2[1]} 0.0))))'
        )

    def add_circle(self, layer: str, center: tuple[float, float], radius: float, color: int = 256) -> None:
        self._forms.append(
            f'(entmake (list (cons 0 "CIRCLE") (cons 8 {_lsp_str(layer)}) (cons 62 {color}) '
            f'(cons 10 (list {center[0]} {center[1]} 0.0)) (cons 40 {radius})))'
        )

    def add_polyline(
        self,
        layer: str,
        points: list[tuple[float, float]],
        closed: bool = False,
        color: int = 256,
        ltscale: float | None = None,
        const_width: float | None = None,
    ) -> None:
        vs = " ".join(f"(cons 10 (list {x} {y}))" for x, y in points)
        c_flag = 1 if closed else 0
        extra = ""
        if ltscale is not None:
            extra += f" (cons 48 {ltscale})"
        if const_width is not None:
            extra += f" (cons 43 {const_width})"
        self._forms.append(
            f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {_lsp_str(layer)}) '
            f'(cons 62 {color}){extra} (cons 100 "AcDbPolyline") (cons 90 {len(points)}) (cons 70 {c_flag}) {vs}))'
        )

    def add_rect(
        self,
        layer: str,
        x: float,
        y: float,
        w: float,
        h: float,
        color: int = 256,
        ltscale: float | None = None,
        const_width: float | None = None,
    ) -> None:
        self.add_polyline(
            layer,
            [(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
            closed=True,
            color=color,
            ltscale=ltscale,
            const_width=const_width,
        )

    def add_insert(
        self,
        layer: str,
        block: str,
        pos: tuple[float, float],
        scale: float = 1.0,
        rotation: float = 0.0,
        color: int = 256,
    ) -> None:
        self._forms.append(
            f'(entmake (list (cons 0 "INSERT") (cons 8 {_lsp_str(layer)}) (cons 62 {color}) '
            f'(cons 2 {_lsp_str(block)}) (cons 10 (list {pos[0]} {pos[1]} 0.0)) '
            f'(cons 41 {scale}) (cons 42 {scale}) (cons 43 {scale}) (cons 50 {rotation})))'
        )

    def add_mtext(
        self,
        layer: str,
        pos: tuple[float, float],
        text: str,
        height: float = 100.0,
        width: float = 2000.0,
        style: str = "黑体",
        attachment: int = 1,
        color: int = 256,
    ) -> None:
        """Append MTEXT; splits text > 240 chars into DXF group 3 chunks + group 1 tail."""
        chunks = [text[i:i + 240] for i in range(0, len(text), 240)] or [""]
        g3 = " ".join(f"(cons 3 {_lsp_str(c)})" for c in chunks[:-1])
        g1 = f"(cons 1 {_lsp_str(chunks[-1])})"
        self._forms.append(
            f'(entmake (list (cons 0 "MTEXT") (cons 100 "AcDbEntity") (cons 8 {_lsp_str(layer)}) '
            f'(cons 62 {color}) (cons 100 "AcDbMText") (cons 10 (list {pos[0]} {pos[1]} 0.0)) '
            f'(cons 40 {height}) (cons 41 {width}) (cons 71 {attachment}) (cons 7 {_lsp_str(style)}) {g3} {g1}))'
        )

    def add_dim_linear_batch(
        self,
        layer: str,
        dims: list[tuple[str, tuple[float, float], tuple[float, float], tuple[float, float]]],
        dimstyle: str = "睿光标注",
        dimtxt: float = 135.0,
        dimasz: float = 65.0,
        copy_deltas: list[tuple[float, float]] | None = None,
    ) -> int:
        """Create real, native, visible AutoCAD DIMENSION entities via _.DIMLINEAR with OSMODE=0, optionally copying them."""
        if not dims:
            return 0
        cmds = [
            '(setvar "OSMODE" 0)',
            '(setvar "CMDECHO" 0)',
            f'(setvar "CLAYER" {_lsp_str(layer)})',
            '(setvar "CECOLOR" "BYLAYER")',
            '(setvar "CELTYPE" "BYLAYER")',
            f'(if (tblsearch "DIMSTYLE" {_lsp_str(dimstyle)}) (command "_.-DIMSTYLE" "_R" {_lsp_str(dimstyle)}))',
            f'(setvar "DIMTXT" {dimtxt})',
            f'(setvar "DIMASZ" {dimasz})',
            '(setvar "DIMEXO" 40.0)',
            '(setvar "DIMEXE" 60.0)',
            '(setvar "DIMGAP" 35.0)',
            '(setvar "DIMDEC" 0)',
            '(setvar "DIMSCALE" 1.0)',
            '(setq _dim_ss (ssadd))',
        ]
        for kind, p1, p2, lpt in dims:
            orient = "_H" if kind == "H" else "_V"
            cmds.append(
                f'(command "_.DIMLINEAR" (list {p1[0]} {p1[1]} 0.0) (list {p2[0]} {p2[1]} 0.0) "{orient}" (list {lpt[0]} {lpt[1]} 0.0))'
            )
            cmds.append('(if (entlast) (ssadd (entlast) _dim_ss))')
        if copy_deltas:
            for dx, dy in copy_deltas:
                cmds.append(f'(command "_.COPY" _dim_ss "" (quote (0.0 0.0 0.0)) (list {dx} {dy} 0.0))')
        cmds.append('(setvar "CLAYER" "0")')
        cmds.append('(sslength _dim_ss)')
        res = server.run_lisp("\n".join(cmds), timeout=180)
        return int(res.strip())

    def flush(self, chunk_size: int = 180, regen: bool = True) -> int:
        """Send queued entities to AutoCAD in serial batches and return drawn count."""
        total = 0
        for i in range(0, len(self._forms), chunk_size):
            batch = self._forms[i:i + chunk_size]
            regen_cmd = '(command "_.REGEN")' if (regen and i + chunk_size >= len(self._forms)) else ""
            res = server.run_lisp(
                f'(setq _c 0) (foreach _x (list {" ".join(batch)}) (if _x (setq _c (1+ _c)))) {regen_cmd} _c',
                timeout=120,
            )
            total += int(res.strip())
        self._forms.clear()
        return total

    def save_and_export_batch(
        self,
        final_dwg: Path,
        pdf_jobs: list[tuple[Path, tuple[float, float, float, float]]],
        ctb: str = "acad.ctb",
    ) -> None:
        """Save work DWG, copy to final Chinese path, and export ALL A3 PDFs in ONE single run_lisp call."""
        server.autocad_file("save")
        final_dwg.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.work_dwg, final_dwg)

        if not pdf_jobs:
            return

        tmp_pairs: list[tuple[Path, Path]] = []
        plot_cmds: list[str] = []
        for idx, (final_pdf, (x1, y1, x2, y2)) in enumerate(pdf_jobs):
            tmp_pdf = self.work_dwg.parent / f"_tmp_plot_{idx:02d}.pdf"
            tmp_pdf.unlink(missing_ok=True)
            tmp_pairs.append((tmp_pdf, final_pdf))
            plot_cmds.append(
                f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)" '
                f'"_M" "_L" "_N" "_W" "{x1},{y1}" "{x2},{y2}" '
                f'"_F" "_C" "_Y" {_lsp_str(ctb)} "_Y" "_A" '
                f'{_lsp_str(str(tmp_pdf))} "_N" "_Y")'
            )

        plot_cmds.append('"pdf_batch_ok"')
        server.run_lisp("\n".join(plot_cmds), timeout=240)
        for tmp_pdf, final_pdf in tmp_pairs:
            final_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tmp_pdf, final_pdf)
            tmp_pdf.unlink(missing_ok=True)

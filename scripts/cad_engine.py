"""Reusable AutoCAD 2026 for Mac drawing engine for Rigvon IntelliCasa."""
import os
import shutil
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
import server  # noqa: E402

DEFAULT_TEMPLATE = ROOT / "templates" / "rigvon_template.dwg"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


class RigvonCadSession:
    """Manage a clean AutoCAD 2026 drawing session on a template copy."""

    def __init__(self, work_name: str | None = None, keep_focus: bool = True) -> None:
        if keep_focus:
            os.environ["ACMCP_KEEP_FOCUS"] = "1"
        ts = int(time.time())
        self.work_dwg = ROOT / "outputs" / (work_name or f"work_{ts}.dwg")
        self.work_dwg.parent.mkdir(parents=True, exist_ok=True)
        self._forms: list[str] = []

    def open_blank_canvas(
        self,
        template: Path = DEFAULT_TEMPLATE,
        zoom_window: tuple[float, float, float, float] = (527000.0, 316000.0, 565000.0, 343000.0),
    ) -> str:
        """Copy template to unique ASCII work file, clear modelspace, and set safe vars."""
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
        server.run_lisp(
            f"""
            (setvar "SECURELOAD" 0)
            (setvar "TRUSTEDPATHS" (strcat (getvar "TRUSTEDPATHS") ";{adir}"))
            (setvar "CECOLOR" "BYLAYER")
            (setq _ss (ssget "_X" (quote ((410 . "Model")))))
            (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i)))))
            (command "_.ZOOM" "_W" (quote ({x1} {y1})) (quote ({x2} {y2})))
            (command "_.REGEN")
            "ready"
            """,
            timeout=60,
        )
        return target_res

    def add_line(self, layer: str, p1: tuple[float, float], p2: tuple[float, float], color: int = 256) -> None:
        self._forms.append(
            f'(entmake (list (cons 0 "LINE") (cons 8 {_lsp_str(layer)}) (cons 62 {color}) '
            f'(cons 10 (list {p1[0]} {p1[1]} 0.0)) (cons 11 (list {p2[0]} {p2[1]} 0.0))))'
        )

    def add_polyline(
        self,
        layer: str,
        points: list[tuple[float, float]],
        closed: bool = False,
        color: int = 256,
    ) -> None:
        vs = " ".join(f"(cons 10 (list {x} {y}))" for x, y in points)
        c_flag = 1 if closed else 0
        self._forms.append(
            f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {_lsp_str(layer)}) '
            f'(cons 62 {color}) (cons 100 "AcDbPolyline") (cons 90 {len(points)}) (cons 70 {c_flag}) {vs}))'
        )

    def add_rect(
        self,
        layer: str,
        x: float,
        y: float,
        w: float,
        h: float,
        color: int = 256,
    ) -> None:
        self.add_polyline(layer, [(x, y), (x + w, y), (x + w, y + h), (x, y + h)], closed=True, color=color)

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

    def flush(self, chunk_size: int = 200, regen: bool = True) -> int:
        """Send queued entities to AutoCAD in serial batches and return drawn count."""
        total = 0
        for i in range(0, len(self._forms), chunk_size):
            batch = self._forms[i:i + chunk_size]
            regen_cmd = '(command "_.REGEN")' if regen else ""
            res = server.run_lisp(
                f'(setq _c 0) (foreach _x (list {" ".join(batch)}) (if _x (setq _c (1+ _c)))) {regen_cmd} _c',
                timeout=120,
            )
            total += int(res.strip())
        self._forms.clear()
        return total

    def save_and_export(
        self,
        final_dwg: Path,
        final_pdf: Path | None = None,
        plot_window: tuple[float, float, float, float] | None = None,
        ctb: str = "acad.ctb",
    ) -> None:
        """Save work DWG, optionally plot A3 PDF, and copy to final Chinese/target paths."""
        server.autocad_file("save")
        final_dwg.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.work_dwg, final_dwg)

        if final_pdf and plot_window:
            tmp_pdf = self.work_dwg.with_suffix(".pdf")
            tmp_pdf.unlink(missing_ok=True)
            x1, y1, x2, y2 = plot_window
            server.run_lisp(
                f"""
                (command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)"
                         "_M" "_L" "_N" "_W" "{x1},{y1}" "{x2},{y2}"
                         "_F" "_C" "_Y" {_lsp_str(ctb)} "_Y" "_A"
                         {_lsp_str(str(tmp_pdf))} "_N" "_Y")
                "pdf_ok"
                """,
                timeout=120,
            )
            final_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tmp_pdf, final_pdf)

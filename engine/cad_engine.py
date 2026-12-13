"""Reusable AutoCAD 2026 for Mac drawing engine for Rigvon IntelliCasa (v4 modular architecture)."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "autocad-mac-mcp"))
server = None  # Lazy-loaded when RigvonCadSession starts (allows offline --preview-only without mcp)


def _get_server():
    global server
    if server is None:
        import server as _srv  # noqa: E402
        server = _srv
    return server

DEFAULT_TEMPLATE = ROOT / "templates" / "rigvon_scx_standard.dwg"


def _lsp_str(v: str) -> str:
    return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'


class RigvonCadSession:
    """Manage a clean AutoCAD 2026 drawing session on the zero-defect Rigvon standard template."""

    def __init__(self, work_name: str | None = None, keep_focus: bool = True) -> None:
        _get_server()
        if keep_focus:
            os.environ["ACMCP_KEEP_FOCUS"] = "1"
        ts = int(time.time())
        self.work_dwg = ROOT / "outputs" / (work_name or f"work_{ts}.dwg")
        self.work_dwg.parent.mkdir(parents=True, exist_ok=True)
        self._forms: list[str] = []
        self._splines: list[tuple[str, list[tuple[float, float]], int]] = []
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
        project_name: str = "",
        draw_date: str = "",
        zoom_window: tuple[float, float, float, float] = (-2000.0, -2000.0, 320000.0, 21000.0),
        ltscale: float = 10.0,
        celtscale: float = 0.3,
    ) -> str:
        """Copy clean master template to work file (closing any open stale tab first!), clear modelspace, and set title metadata."""
        try:
            open_list = server.autocad_drawings()
            if self.work_dwg.name in open_list:
                server.autocad_switch_drawing(self.work_dwg.name)
                server.autocad_file("close")
                dlg = server.autocad_dialog()
                if "保存" in dlg:
                    server.autocad_dialog("不保存")
        except Exception:
            pass
        self.work_dwg.unlink(missing_ok=True)
        shutil.copy2(template, self.work_dwg)
        target_res = server.autocad_target(str(self.work_dwg))

        x1, y1, x2, y2 = zoom_window
        adir = str(Path.home() / ".acmcp").replace("\\", "/")
        sdir = str(Path.home() / ".acmcp" / "stages").replace("\\", "/")
        tdir = str(ROOT / "templates").replace("\\", "/")

        proj_sub = ""
        if project_name:
            proj_sub += (
                f'((or (wcmatch _s "*{{{{PROJECT_NAME}}}}*") (wcmatch _s "*江山云著*")) '
                f'(entmod (subst (cons 1 (vl-string-subst {_lsp_str(project_name)} '
                f'(if (wcmatch _s "*{{{{PROJECT_NAME}}}}*") "{{{{PROJECT_NAME}}}}" "江山云著3-1101") _s)) (assoc 1 _ed) _ed)))'
            )
        if draw_date:
            proj_sub += (
                f'((or (wcmatch _s "*{{{{DRAW_DATE}}}}*") (wcmatch _s "*2026-09-16*")) '
                f'(entmod (subst (cons 1 (vl-string-subst {_lsp_str(draw_date)} '
                f'(if (wcmatch _s "*{{{{DRAW_DATE}}}}*") "{{{{DRAW_DATE}}}}" "2026-09-16") _s)) (assoc 1 _ed) _ed)))'
            )

        meta_lisp = ""
        if proj_sub:
            meta_lisp = f"""
            (setq _b (tblsearch "BLOCK" "新图框"))
            (if _b (progn
              (setq _e (cdr (assoc -2 _b)))
              (while _e
                (setq _ed (entget _e))
                (if (member (cdr (assoc 0 _ed)) (quote ("TEXT" "MTEXT")))
                  (progn (setq _s (cdr (assoc 1 _ed))) (cond {proj_sub})))
                (setq _e (entnext _e)))))
            """

        server.run_lisp(
            f"""
            (setvar "SECURELOAD" 0)
            (setvar "CMDECHO" 0)
            (setvar "TRUSTEDPATHS" (strcat (getvar "TRUSTEDPATHS") ";{adir};{sdir};{tdir}"))
            (setvar "CECOLOR" "BYLAYER")
            (setvar "CELTYPE" "BYLAYER")
            (setvar "LTSCALE" {ltscale})
            (setvar "CELTSCALE" {celtscale})
            (setvar "OSMODE" 0)
            (setq _ss (ssget "_X" (quote ((410 . "Model")))))
            (if _ss (progn (setq _i 0) (while (< _i (sslength _ss)) (entdel (ssname _ss _i)) (setq _i (1+ _i)))))
            {meta_lisp}
            (command "_.ZOOM" "_W" (quote ({x1} {y1})) (quote ({x2} {y2})))
            (command "_.REGEN")
            "ready"
            """,
            timeout=90,
        )
        return target_res

    def build_base_block_from_lsp(
        self,
        block_name: str,
        lsp_path: Path,
        src_origin: tuple[float, float],
    ) -> int:
        """Load a clean exported base LISP and wrap ALL newly created entities into ONE modular AutoCAD BLOCK centered at (0,0)!

        Double-protected: collects entities added to `_base_ss` AND walks `(entnext _prev_last)` after `(load ...)`,
        so even bare `(entmake ...)` LSP files NEVER produce 0-entity blocks or leave ghost walls in Modelspace!
        """
        lsp_s = str(lsp_path).replace("\\", "/")
        ox, oy = src_origin
        res = server.run_lisp(
            f"""
            (setvar "CMDECHO" 0)
            (setvar "OSMODE" 0)
            (setvar "EXPERT" 5)
            (setq _prev_last (entlast))
            (setq _base_ss (ssadd))
            (load "{lsp_s}")
            (if (or (not _base_ss) (= (sslength _base_ss) 0))
              (progn
                (setq _base_ss (ssadd))
                (setq _cur (if _prev_last (entnext _prev_last) (entnext)))
                (while _cur
                  (ssadd _cur _base_ss)
                  (setq _cur (entnext _cur)))))
            (setq _n (if _base_ss (sslength _base_ss) 0))
            (if (> _n 0)
              (command "_.-BLOCK" {_lsp_str(block_name)} (list {ox} {oy} 0.0) _base_ss ""))
            _n
            """,
            timeout=180,
        )
        return int(res.strip())

    def build_outer_dims_block(
        self,
        block_name: str,
        dims_v4: list[dict],
        layer: str = "RIGVON-标注-外框标注（250）",
    ) -> int:
        """Create native outer 14810x12170 dimensions preserving exact original staggered text positions (11),
        with soft grey dim lines (252) + crisp black text (0), wrapped into ONE modular AutoCAD BLOCK at (0,0)!"""
        if not dims_v4:
            return 0
        cmds = [
            '(setvar "OSMODE" 0)',
            '(setvar "CMDECHO" 0)',
            '(setvar "EXPERT" 5)',
            f'(setvar "CLAYER" {_lsp_str(layer)})',
            '(setvar "CECOLOR" "BYLAYER")',
            '(setvar "CELTYPE" "BYLAYER")',
            '(if (tblsearch "DIMSTYLE" "外框标注") (command "_.-DIMSTYLE" "_R" "外框标注"))',
            '(setvar "DIMTXT" 142.86)',
            '(setvar "DIMASZ" 35.71)',
            '(setvar "DIMCLRD" 252)',
            '(setvar "DIMCLRE" 252)',
            '(setvar "DIMCLRT" 7)',
            '(setvar "DIMDEC" 0)',
            '(setvar "DIMSCALE" 1.0)',
            '(setvar "DIMTMOVE" 2)',
            '(setq _od_ss (ssadd))',
        ]
        for d in dims_v4:
            orient = "_H" if d["kind"] == "H" else "_V"
            x1, y1 = d["p1"]
            x2, y2 = d["p2"]
            lx, ly = d["lpt"]
            tx, ty = d["tpt"]
            cmds.append(
                f'(command "_.DIMLINEAR" (list {x1} {y1} 0.0) (list {x2} {y2} 0.0) "{orient}" (list {lx} {ly} 0.0))'
            )
            # For tight spans (<400mm), restore exact original staggered text midpoint (11) to guarantee ZERO overlap!
            if d.get("span", 9999) < 420.0:
                cmds.append(
                    f'(setq _le (entlast) _led (entget _le)) '
                    f'(if _led (entmod (subst (cons 11 (list {tx} {ty} 0.0)) (assoc 11 _led) '
                    f'(subst (cons 70 (logior (cdr (assoc 70 _led)) 128)) (assoc 70 _led) _led))))'
                )
            cmds.append('(if (entlast) (ssadd (entlast) _od_ss))')
        cmds.append('(setq _on (if _od_ss (sslength _od_ss) 0))')
        cmds.append(
            f'(if (> _on 0) (command "_.-BLOCK" {_lsp_str(block_name)} (quote (0.0 0.0 0.0)) _od_ss ""))'
        )
        cmds.append('(setvar "CLAYER" "0")')
        cmds.append('_on')
        res = server.run_lisp("\n".join(cmds), timeout=180)
        return int(res.strip())

    def add_line(
        self,
        layer: str,
        p1: tuple[float, float],
        p2: tuple[float, float],
        color: int = 256,
        ltscale: float | None = None,
    ) -> None:
        extra = f" (cons 48 {ltscale})" if ltscale is not None else ""
        self._forms.append(
            f'(entmake (list (cons 0 "LINE") (cons 8 {_lsp_str(layer)}) (cons 62 {color}){extra} '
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
        ent_extra = f" (cons 48 {ltscale})" if ltscale is not None else ""
        pl_extra = f" (cons 43 {const_width})" if const_width is not None else ""
        self._forms.append(
            f'(entmake (list (cons 0 "LWPOLYLINE") (cons 100 "AcDbEntity") (cons 8 {_lsp_str(layer)}) '
            f'(cons 62 {color}){ent_extra} (cons 100 "AcDbPolyline") (cons 90 {len(points)}) (cons 70 {c_flag}){pl_extra} {vs}))'
        )

    def add_solid_bar(
        self,
        layer: str,
        x1: float,
        y: float,
        x2: float,
        thickness: float = 90.0,
        color: int = 0,
    ) -> None:
        """Draw a crisp solid horizontal divider bar (Cover / P010 Construction Spec)."""
        self.add_polyline(layer, [(x1, y), (x2, y)], closed=False, color=color, const_width=thickness)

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
        sx: float | None = None,
        sy: float | None = None,
    ) -> None:
        fx = scale if sx is None else sx
        fy = scale if sy is None else sy
        self._forms.append(
            f'(entmake (list (cons 0 "INSERT") (cons 8 {_lsp_str(layer)}) (cons 62 {color}) '
            f'(cons 2 {_lsp_str(block)}) (cons 10 (list {pos[0]} {pos[1]} 0.0)) '
            f'(cons 41 {fx}) (cons 42 {fy}) (cons 43 1.0) (cons 50 {rotation})))'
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
        chunks = [text[i:i + 240] for i in range(0, len(text), 240)] or [""]
        g3 = " ".join(f"(cons 3 {_lsp_str(c)})" for c in chunks[:-1])
        g1 = f"(cons 1 {_lsp_str(chunks[-1])})"
        self._forms.append(
            f'(entmake (list (cons 0 "MTEXT") (cons 100 "AcDbEntity") (cons 8 {_lsp_str(layer)}) '
            f'(cons 62 {color}) (cons 100 "AcDbMText") (cons 10 (list {pos[0]} {pos[1]} 0.0)) '
            f'(cons 40 {height}) (cons 41 {width}) (cons 71 {attachment}) (cons 7 {_lsp_str(style)}) {g3} {g1}))'
        )

    def add_spline(
        self,
        layer: str,
        fit_points: list[tuple[float, float]],
        color: int = 256,
    ) -> None:
        """Queue a true native editable AutoCAD quadratic Bézier SPLINE via pure entmake (3 control points)."""
        if len(fit_points) >= 3:
            p0, pm, p1 = fit_points[0], fit_points[len(fit_points) // 2], fit_points[-1]
            # Convert midpoint pm on curve into exact quadratic Bézier control point pc = 2*pm - 0.5*(p0+p1)
            cx = round(2.0 * pm[0] - 0.5 * (p0[0] + p1[0]), 1)
            cy = round(2.0 * pm[1] - 0.5 * (p0[1] + p1[1]), 1)
            self._splines.append((layer, [p0, (cx, cy), p1], color))

    def flush_splines(self) -> int:
        """Create all queued native AutoCAD SPLINE entities via fast zero-prompt entmake."""
        if not self._splines:
            return 0
        forms = []
        for lay, pts, col in self._splines:
            (x0, y0), (cx, cy), (x1, y1) = pts[0], pts[1], pts[2]
            forms.append(
                f'(entmake (list (cons 0 "SPLINE") (cons 100 "AcDbEntity") (cons 8 {_lsp_str(lay)}) '
                f'(cons 62 {col}) (cons 100 "AcDbSpline") (cons 210 (quote (0.0 0.0 1.0))) '
                f'(cons 70 8) (cons 71 2) (cons 72 6) (cons 73 3) (cons 74 0) '
                f'(cons 42 1e-7) (cons 43 1e-7) '
                f'(cons 40 0.0) (cons 40 0.0) (cons 40 0.0) (cons 40 1.0) (cons 40 1.0) (cons 40 1.0) '
                f'(cons 10 (list {x0} {y0} 0.0)) (cons 10 (list {cx} {cy} 0.0)) (cons 10 (list {x1} {y1} 0.0))))'
            )
        res = server.run_lisp(
            f'(setq _sc 0) (foreach _x (list {" ".join(forms)}) (if _x (setq _sc (1+ _sc)))) _sc',
            timeout=120,
        )
        n = int(res.strip())
        self._splines.clear()
        return n

    def add_dim_linear_batch(
        self,
        layer: str,
        dims: list[tuple],
        dimstyle: str = "睿光标注",
        dimtxt: float = 115.0,
        dimasz: float = 48.0,
        dimcol: int = 220,
    ) -> int:
        """Create real, native, visible AutoCAD DIMENSION entities via _.DIMLINEAR with OSMODE=0.
        Supports optional 5th item tpt=(tx, ty) for DIMTMOVE=2 collision-free text placement."""
        if not dims:
            return 0
        cmds = [
            '(setvar "OSMODE" 0)',
            '(setvar "CMDECHO" 0)',
            '(setvar "EXPERT" 5)',
            f'(setvar "CLAYER" {_lsp_str(layer)})',
            '(setvar "CECOLOR" "BYLAYER")',
            '(setvar "CELTYPE" "BYLAYER")',
            f'(if (tblsearch "DIMSTYLE" {_lsp_str(dimstyle)}) (command "_.-DIMSTYLE" "_R" {_lsp_str(dimstyle)}))',
            f'(setvar "DIMTXT" {dimtxt})',
            f'(setvar "DIMASZ" {dimasz})',
            f'(setvar "DIMCLRD" {dimcol})',
            f'(setvar "DIMCLRE" {dimcol})',
            f'(setvar "DIMCLRT" {dimcol})',
            '(setvar "DIMEXO" 35.0)',
            '(setvar "DIMEXE" 50.0)',
            '(setvar "DIMGAP" 28.0)',
            '(setvar "DIMDEC" 0)',
            '(setvar "DIMSCALE" 1.0)',
            '(setvar "DIMTAD" 1)',
            '(setvar "DIMTIH" 0)',
            '(setvar "DIMTOH" 0)',
            '(setvar "DIMTMOVE" 2)',
            '(setq _dim_ss (ssadd))',
        ]
        for item in dims:
            kind, p1, p2, lpt = item[0], item[1], item[2], item[3]
            tpt = item[4] if len(item) >= 5 else None
            orient = "_H" if kind == "H" else "_V"
            cmds.append(
                f'(command "_.DIMLINEAR" (list {p1[0]} {p1[1]} 0.0) (list {p2[0]} {p2[1]} 0.0) "{orient}" (list {lpt[0]} {lpt[1]} 0.0))'
            )
            if tpt is not None:
                cmds.append(
                    f'(setq _le (entlast) _led (entget _le)) '
                    f'(if _led (entmod (subst (cons 11 (list {tpt[0]} {tpt[1]} 0.0)) (assoc 11 _led) '
                    f'(subst (cons 70 (logior (cdr (assoc 70 _led)) 128)) (assoc 70 _led) _led))))'
                )
            cmds.append('(if (entlast) (ssadd (entlast) _dim_ss))')
        cmds.append('(setvar "CLAYER" "0")')
        cmds.append('(sslength _dim_ss)')
        res = server.run_lisp("\n".join(cmds), timeout=180)
        return int(res.strip())

    def flush(self, chunk_size: int = 180, regen: bool = True) -> int:
        """Write all queued AutoLISP (entmake ...) forms to a multi-line staged .lsp and load in ONE call.

        Replaces legacy single-line `(foreach _x (list ...))` concatenation that produced 44KB lines
        and caused AutoCAD for Mac to hang 120s on 1000+ entities. Multi-line staged `(load ...)`
        writes 1000+ entities reliably in ~3 seconds with 0 failures.
        """
        _ = chunk_size  # kept for backward signature compatibility
        if not self._forms:
            return 0
        stages_dir = Path.home() / ".acmcp" / "stages"
        stages_dir.mkdir(parents=True, exist_ok=True)
        flush_lsp = stages_dir / "_flush_all.lsp"
        lines = ["(setq _flush_c 0)"]
        for form in self._forms:
            lines.append(f"(if {form} (setq _flush_c (1+ _flush_c)))")
        if regen:
            lines.append('(command "_.REGEN")')
        lines.append("_flush_c")
        flush_lsp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        res = server.run_lisp(
            '(setq _flush_c 0) (load (strcat (getenv "HOME") "/.acmcp/stages/_flush_all.lsp")) _flush_c',
            timeout=180,
        )
        self._forms.clear()
        return int(res.strip())

    def verify_extents(
        self,
        expected_max_x: float,
        expected_max_y: float,
        pad: float = 250.0,
    ) -> tuple[bool, str, tuple[float, float, float, float]]:
        """Live AutoCAD Gate 6: ZOOM _E and verify EXTMIN/EXTMAX stay strictly inside drawing sheets."""
        raw = server.run_lisp(
            '(command "_.ZOOM" "_E") '
            '(setq _mn (getvar "EXTMIN") _mx (getvar "EXTMAX")) '
            '(strcat (rtos (car _mn) 2 1) "," (rtos (cadr _mn) 2 1) "," '
            '(rtos (car _mx) 2 1) "," (rtos (cadr _mx) 2 1))',
            timeout=60,
        )
        vals = [float(x) for x in raw.strip().strip('"').split(",")]
        mnx, mny, mxx, mxy = vals[0], vals[1], vals[2], vals[3]
        ok = (
            mnx >= -pad
            and mny >= -pad
            and mxx <= expected_max_x + pad
            and mxy <= expected_max_y + pad
        )
        msg = (
            f"EXTMIN=({mnx:.1f}, {mny:.1f}) EXTMAX=({mxx:.1f}, {mxy:.1f}) "
            f"vs expected [0..{expected_max_x:.0f}, 0..{expected_max_y:.0f}]"
        )
        return ok, msg, (mnx, mny, mxx, mxy)

    def save_and_export_batch(
        self,
        final_dwg: Path,
        pdf_jobs: list[tuple[Path, tuple[float, float, float, float]]],
        ctb: str = "acad.ctb",
    ) -> None:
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
        server.run_lisp("\n".join(plot_cmds), timeout=300)
        for tmp_pdf, final_pdf in tmp_pairs:
            final_pdf.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(tmp_pdf, final_pdf)
            tmp_pdf.unlink(missing_ok=True)

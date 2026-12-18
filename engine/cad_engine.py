"""Reusable AutoCAD 2026 for Mac drawing engine for Rigvon IntelliCasa (v4 modular architecture)."""
from __future__ import annotations

import os
import re
import tempfile
import contextlib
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


def entity_kind(form):
    """Recognize SCX builder output. A successful command may legitimately return nil."""
    if form.startswith('(command "_.DIMLINEAR" '):
        return "DIMENSION"
    if form.startswith(("(entmake ", "(if (and (tblsearch \"BLOCK\" ")):
        match = re.search(r'\((?:cons 0 |0 \. )"([A-Z0-9]+)"\)', form)
        if not match:
            raise ValueError("A09: missing DXF entity type")
        return match[1]
    return None


def require_page(sno, forms, expected_base=None, dimensions=0, *, kind=None):
    kinds = [entity_kind(f) for f in forms]
    inserts = [f for f, k in zip(forms, kinds) if k == "INSERT"]
    def blocks(name):
        return sum(f'(cons 2 "{name}")' in f for f in inserts)
    page_kind = kind or ("cover" if sno == "P000" else ("cabinet" if sno == "P001" else ("system" if sno == "P002" else "floor")))
    if page_kind == "cover":
        frames = sum(k == "LWPOLYLINE" and '(cons 8 "SCX-图框")' in f for k, f in zip(kinds, forms))
        valid = frames == 2 and blocks("SCX_KNX_LOGO") == blocks("SCX_RIGVON_LOGO") == 1
    else:
        valid = blocks("SCX_FRAME_A3") == 1
    if expected_base:
        valid = valid and blocks(expected_base) == 1
    if page_kind == "cabinet":
        valid = valid and (blocks("SCX_CABINET_3ROW") + blocks("SCX_CABINET_4ROW")) == 1
    if page_kind == "system":
        valid = valid and "LWPOLYLINE" in kinds
    if not valid or "MTEXT" not in kinds or kinds.count("DIMENSION") != dimensions:
        raise RuntimeError(f"A10: {sno} missing frame, content or expected dimensions")
    return sum(k is not None for k in kinds)


def _creation_check(kind):
    return (f'(setq _scx_new (entlast)) '
            f'(if (not (and _scx_new (not (eq _scx_new _scx_before)) '
            f'(setq _scx_data (entget _scx_new)) (assoc 5 _scx_data) '
            f'(= (cdr (assoc 0 _scx_data)) "{kind}"))) (exit))')


def checked_forms(forms):
    lines = ["(setq _flush_c 0)"]
    previous = None
    for form in forms:
        kind = entity_kind(form)
        if kind:
            lines += ["(setq _scx_before (entlast))", form, _creation_check(kind),
                      "(setq _flush_c (1+ _flush_c))"]
        elif form.startswith('(command "_.DIMTEDIT"'):
            if previous != "DIMENSION":
                raise RuntimeError("A09: missing preceding dimension")
            lines.append(form.replace("(entlast)", "_scx_new"))
        else:
            lines.append(form)
        previous = kind
    return lines


class RigvonCadSession:
    """Manage a clean AutoCAD 2026 drawing session on the zero-defect Rigvon standard template."""

    def __init__(self, work_name: str | None = None, keep_focus: bool = True, work_dir: Path | None = None) -> None:
        _get_server()
        base_dir = Path(work_dir or (ROOT / "outputs")).resolve()
        if work_name and (Path(work_name).name != work_name or work_name in (".", "..")):
            raise ValueError("A05: work_name must be a filename")
        self.keep_focus = keep_focus
        self.work_dwg = base_dir / (work_name or f"work_{os.urandom(12).hex()}.dwg")
        self.work_dwg.parent.mkdir(parents=True, exist_ok=True)
        self._forms: list[str] = []
        self._splines: list[tuple[str, list[tuple[float, float]], int]] = []
        self.before_publish = None

    def open_blank_canvas(
        self,
        template: Path = DEFAULT_TEMPLATE,
        project_name: str = "",
        draw_date: str = "",
        zoom_window: tuple[float, float, float, float] = (-2000.0, -2000.0, 320000.0, 21000.0),
        ltscale: float = 10.0,
        celtscale: float = 0.3,
    ) -> str:
        """Copy clean master template to an owned isolated work file, clear modelspace, and set title metadata.

        A04/A05: Never blindly discards unsaved changes or closes an unrelated open drawing.
        """
        if server.is_doc_open(self.work_dwg):
            raise RuntimeError(f"A05: work drawing is already open in AutoCAD: {self.work_dwg}")
        with template.open("rb") as src, self.work_dwg.open("xb") as out:
            shutil.copyfileobj(src, out)
        os.chmod(self.work_dwg, 0o644)
        target_res = server.autocad_target(str(self.work_dwg))

        x1, y1, x2, y2 = zoom_window
        proj_sub = ""
        if project_name:
            proj_sub += (
                f'((wcmatch _s "*{{{{PROJECT_NAME}}}}*") '
                f'(entmod (subst (cons 1 (vl-string-subst {_lsp_str(project_name)} '
                f'"{{{{PROJECT_NAME}}}}" _s)) (assoc 1 _ed) _ed)))'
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
            (setvar "CMDECHO" 0)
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
            expected_path=self.work_dwg,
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
            (load {_lsp_str(lsp_s)})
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
            expected_path=self.work_dwg,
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
            cmds.append("(setq _scx_before (entlast))")
            cmds.append(
                f'(command "_.DIMLINEAR" (list {x1} {y1} 0.0) (list {x2} {y2} 0.0) "{orient}" (list {lx} {ly} 0.0))'
            )
            cmds.append(_creation_check("DIMENSION"))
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
        res = server.run_lisp("\n".join(cmds), timeout=180, expected_path=self.work_dwg)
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
            timeout=120, expected_path=self.work_dwg,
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
            cmds.append("(setq _scx_before (entlast))")
            cmds.append(
                f'(command "_.DIMLINEAR" (list {p1[0]} {p1[1]} 0.0) (list {p2[0]} {p2[1]} 0.0) "{orient}" (list {lpt[0]} {lpt[1]} 0.0))'
            )
            cmds.append(_creation_check("DIMENSION"))
            if tpt is not None:
                cmds.append(
                    f'(setq _le (entlast) _led (entget _le)) '
                    f'(if _led (entmod (subst (cons 11 (list {tpt[0]} {tpt[1]} 0.0)) (assoc 11 _led) '
                    f'(subst (cons 70 (logior (cdr (assoc 70 _led)) 128)) (assoc 70 _led) _led))))'
                )
            cmds.append('(if (entlast) (ssadd (entlast) _dim_ss))')
        cmds.append('(setvar "CLAYER" "0")')
        cmds.append('(sslength _dim_ss)')
        res = server.run_lisp("\n".join(cmds), timeout=180, expected_path=self.work_dwg)
        if int(res.strip()) != len(dims):
            raise RuntimeError("A09: incomplete dimensions")
        return len(dims)

    def flush(self, chunk_size: int = 180, regen: bool = True) -> int:
        """Write all queued AutoLISP (entmake ...) forms to a multi-line staged .lsp and load in ONE call.

        Replaces legacy single-line `(foreach _x (list ...))` concatenation that produced 44KB lines
        and caused AutoCAD for Mac to hang 120s on 1000+ entities. Multi-line staged `(load ...)`
        writes 1000+ entities reliably in ~3 seconds with 0 failures.
        """
        _ = chunk_size  # kept for backward signature compatibility
        if not self._forms:
            return 0
        from scx_template import temporary_lisp
        expected = sum(entity_kind(f) is not None for f in self._forms)
        lines = checked_forms(self._forms)
        if regen:
            lines.append('(command "_.REGEN")')
        lines.append("_flush_c")
        with temporary_lisp("flush") as flush_lsp:
            flush_lsp.write_text("\n".join(lines) + "\n", encoding="utf-8")
            res = server.run_lisp(
                f'(setq _flush_c 0) (load (strcat (getenv "HOME") "/.acmcp/{flush_lsp.name}")) _flush_c',
                timeout=180,
                expected_path=self.work_dwg,
            )
            if res.strip() != str(expected):
                raise RuntimeError(f"A09: incomplete entity receipt, expected {expected}")
            self._forms.clear()
            return expected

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
            expected_path=self.work_dwg,
        )
        vals = [float(x) for x in raw.strip().strip('"').split(",")]
        mnx, mny, mxx, mxy = vals[0], vals[1], vals[2], vals[3]
        ok = (
            mnx < mxx
            and mny < mxy
            and mnx >= -pad
            and mny >= -pad
            and mnx <= pad and mny <= pad
            and abs(mxx - expected_max_x) <= pad
            and abs(mxy - expected_max_y) <= pad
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
        **delivery,
    ) -> None:
        """Validate the complete staged generation before switching any destination."""
        from scx_delivery import export_batch

        with server.session_lease("export_batch"):
            export_batch(server, self.work_dwg, final_dwg, pdf_jobs, ctb,
                         before_publish=self.before_publish, **delivery)


@contextlib.contextmanager
def owned_copy(api, source: Path, parent: Path, kind: str):
    """Never infer ownership from a reused filename or unlink a possibly open tab."""
    parent.mkdir(parents=True, exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix=f"{kind}_", dir=parent)).resolve()
    work = folder / f"_{kind}.dwg"
    shutil.copyfile(source, work)
    work.chmod(0o600)
    closed = attempted = False
    previous = api.TARGET.read_bytes() if api.TARGET.exists() else None

    def close():
        nonlocal closed, attempted
        if attempted:
            return
        attempted = True
        if not api.is_doc_open(work):
            raise RuntimeError(f"A05: lost track of scratch drawing, inspect {folder}")
        api.ensure(str(work))
        try:
            api.autocad_file("close", str(work))
        except RuntimeError as exc:
            msg = str(exc)
            is_dialog = "A05: close of" in msg and "blocked by dialog" in msg
            is_dbmod = "A05: refusing to close modified drawing (DBMOD)" in msg
            if not (is_dialog or is_dbmod):
                raise
            # View-only redraws (e.g. viewport daemon/window activation) can set DBMOD=16
            # on the temporary scratch copy after verified_save already succeeded. Only
            # recover when strictly bit 16 (view modified, zero DB/object/sysvar changes)
            # is set; cancel the save prompt (never click Don't Save), re-save cleanly,
            # and retry close once.
            if is_dialog:
                dlg = api._dialog()
                buttons = (dlg or {}).get("buttons") or []
                cancel_btn = next((b for b in ("取消", "Cancel") if b in buttons), None)
                save_like = any(
                    b in buttons
                    for b in ("存储", "不存储", "保存", "不保存", "是", "否", "Save", "Don't Save", "Yes", "No")
                )
                if not (cancel_btn and save_like):
                    raise
                api.autocad_dialog(press=cancel_btn)
                if api._dialog():
                    raise
            dbmod_raw = api.run_lisp(
                '(getvar "DBMOD")', timeout=30, expected_path=work, allow_retry=True
            ).strip()
            try:
                dbmod = int(dbmod_raw)
            except ValueError:
                raise exc from None
            if dbmod != 16:
                raise
            api.verified_save(work, timeout=300)
            api.autocad_file("close", str(work))
        if api.is_doc_open(work):
            raise RuntimeError(f"A05: scratch still open, inspect {folder}")
        closed = True

    try:
        api.autocad_target(str(work))
        # On failure leave the owned tab intact. Closing a dirty tab can open a
        # modal save prompt and conceal the original exception.
        yield work, close
        if not attempted:
            close()
    finally:
        if previous is None:
            api.TARGET.unlink(missing_ok=True)
        else:
            api.TARGET.write_bytes(previous)
        if closed:
            for item in (work, work.with_suffix(".bak"), folder / "rigvon_scx.lin",
                         folder / "scx_custom_v3.lsp", folder / "_runner_plan.lsp", folder / "_runner_ceil.lsp"):
                if item.is_file() and not item.is_symlink():
                    item.unlink()
            if not any(folder.iterdir()):
                folder.rmdir()
        else:
            print(f"[A05] Retained scratch drawing for recovery: {folder}", file=sys.stderr)

"""A03/A11. Prepare a complete generation, then switch it under the caller's lease."""
from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unicodedata

import pymupdf

from scx_bases import file_hash
from scx_template import atomic_write


def validate_pdf(doc, count):
    if not doc.is_pdf or doc.needs_pass or doc.is_repaired or len(doc) != count:
        raise ValueError("A11: expected a readable PDF with every requested page")
    for page in doc:
        w, h = page.rect.width * 25.4 / 72, page.rect.height * 25.4 / 72
        if abs(w-420) > 2 or abs(h-297) > 2 or not page.get_contents() or page.get_pixmap(dpi=36).is_unicolor:
            raise ValueError("A11: missing content or wrong ISO A3 paper size")


def verify_and_merge(paths, output=None, titles=(), roles=None):
    if output is not None and (len(paths) != len(titles) or not titles):
        raise ValueError("A11: page and bookmark counts differ")
    with pymupdf.open() as merged:
        for path in paths:
            if not path.is_file() or path.is_symlink():
                raise ValueError("A11: missing plotted page")
            with pymupdf.open(path) as src:
                validate_pdf(src, 1)
                merged.insert_pdf(src)
        if output is None:
            return
        toc = [[1, title, i] for i, title in enumerate(titles, 1)]
        if roles is not None:
            keywords = "scx-pages:" + json.dumps(roles, sort_keys=True)
            merged.set_metadata({"keywords": keywords})
        merged.set_toc(toc)
        merged.save(output, deflate=True, garbage=3)
    with pymupdf.open(output) as saved:
        validate_pdf(saved, len(paths))
        if saved.get_toc() != toc:
            raise ValueError("A11: incorrect merged PDF bookmarks")
        if roles is not None and (saved.metadata or {}).get("keywords") != keywords:
            raise ValueError("A11: incorrect merged PDF role keywords")


def _target(root, path):
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError("B06: unsafe output type")
    rel = path.absolute().relative_to(root.absolute())
    if ".." in rel.parts or path.resolve() != root.resolve() / rel:
        raise ValueError("B06: output must be a regular path in this project")
    return file_hash(path) if path.exists() else None


def _key(value):
    return unicodedata.normalize("NFC", str(value)).casefold()


def _copy(src, dst):
    dst.parent.mkdir(parents=True, exist_ok=True)
    with src.open("rb") as stream, dst.open("xb") as out:
        shutil.copyfileobj(stream, out)
        out.flush()
        os.fsync(out.fileno())


def publish_set(root, pairs, check_closed, *, retire=()):
    """Journal the old set before the first replace. Never delete unrelated files."""
    journal = root / ".scx-pending.json"
    if journal.exists() or journal.is_symlink():
        raise RuntimeError("A11: previous switch interrupted, inspect .scx-pending.json and backups")
    # Obsolete machine-generated QA pages join the same backup and rollback
    # as the new PDFs. No other files in the output folder are switched.
    pairs = [(None, dst) for dst in retire] + list(pairs)
    if not pairs or len({_key(dst) for _, dst in pairs}) != len(pairs):
        raise ValueError("B06: duplicate output names")
    old = {dst: _target(root, dst) for _, dst in pairs}
    new = {dst: file_hash(src) if src is not None else None for src, dst in pairs}
    check_closed()
    history = root / ".scx-previous"
    if history.is_symlink():
        raise ValueError("B06: unexpected history symlink")
    history.mkdir(exist_ok=True, mode=0o700)
    backup = Path(tempfile.mkdtemp(dir=history))
    for dst, digest in old.items():
        if digest is not None:
            prev = backup / dst.relative_to(root)
            _copy(dst, prev)
            if file_hash(prev) != digest:
                raise RuntimeError("A11: old output changed during backup")
    receipt = {"previous": str(backup.relative_to(root)),
               "files": {str(d.relative_to(root)): [old[d], new[d]] for d in old}}
    atomic_write(journal, json.dumps(receipt).encode())
    switched = []
    try:
        for src, dst in pairs:
            dst.parent.mkdir(parents=True, exist_ok=True)
            if _target(root, dst) != old[dst] or (src is not None and file_hash(src) != new[dst]):
                raise RuntimeError("A11: generation changed during publication")
            if dst.suffix.lower() == ".dwg":
                check_closed()
            if src is None:
                if old[dst] is None:
                    raise RuntimeError("F08: missing old QA file")
                os.replace(dst, backup / dst.relative_to(root))
            else:
                os.replace(src, dst)
            switched.append(dst)
        if any(_target(root, p) != digest for p, digest in new.items()):
            raise RuntimeError("A11: published generation differs from staged set")
        journal.unlink()
    except BaseException:
        for dst in reversed(switched):
            if _target(root, dst) != new[dst]:
                raise RuntimeError("A11: conflicting edits during rollback, retain journal and backups")
            if old[dst] is None:
                dst.unlink()
            else:
                prev = backup / dst.relative_to(root)
                if file_hash(prev) != old[dst]:
                    raise RuntimeError("A11: backup changed, retain journal")
                os.replace(prev, dst)
        journal.unlink()
        raise


def _check_owner(root, dwg, owner, targets):
    key = hashlib.sha256(_key(dwg.name).encode()).hexdigest()[:24]
    index = root / f".scx-owner-{key}.json"
    if not owner:
        return None
    _target(root, index)
    if index.exists():
        previous = json.loads(index.read_text())
        if previous.get("owner") != owner:
            raise ValueError("B06: normalized output belongs to another project")
        recorded = previous.get("hashes", {})
        for path in targets:
            digest = _target(root, path)
            if digest is not None and recorded.get(str(path.relative_to(root))) != digest:
                raise ValueError("B06: delivery edited since last publication, choose a new folder")
    elif any(p.exists() for p in targets):
        raise ValueError("B06: existing delivery has no project identity, use a separate output directory")
    return index


def confirm_plot_target(server, work):
    """Re-establish the live drawing after -PLOT before issuing another QSAVE."""
    # AutoCAD 2026 async plot-completion UI briefly interrupts System Events keystrokes
    # around 1.5-2.0s after -PLOT returns; wait 3.5s so the command line is fully idle.
    time.sleep(3.5)
    # ensure() can open a closed DWG. Losing the scratch tab must abort the
    # generation, even if the first save left a valid file on disk.
    if not server.is_doc_open(work):
        raise RuntimeError("A05: lost the working drawing after plot")
    server.ensure(str(work))


@contextmanager
def _delivery_stage(root):
    stage = Path(tempfile.mkdtemp(dir=root, prefix=".scx-stage-"))
    try:
        yield stage
    except TimeoutError as exc:
        # AutoCAD can still write to the exact path sent to -PLOT.
        exc.add_note(f"A11: timeout, inspect retained staging directory after AutoCAD stops: {stage}")
        raise
    except BaseException:
        shutil.rmtree(stage)
        raise
    else:
        shutil.rmtree(stage)


def export_batch(server, work, dwg, jobs, ctb, *, merged_pdf=None, titles=(), owner=None,
                 before_publish=None, qa_dir=None, network_page=None, fingerprint=None, roles=None):
    from cad_engine import _lsp_str
    from qa_render import render_qa_from_pdf_dir, stale_qa, validate_roles

    def check_closed():
        if server.is_doc_open(dwg):
            raise RuntimeError("A05: refusing to overwrite deliverable currently open in AutoCAD")

    check_closed()
    root = dwg.parent
    root.mkdir(exist_ok=True, parents=True)
    if dwg.resolve() == work.resolve() or work.is_symlink():
        raise ValueError("A05: delivery cannot alias the work drawing")
    targets = [dwg, *(p for p, _ in jobs)] + ([merged_pdf] if merged_pdf else [])
    index = _check_owner(root, dwg, owner, targets)
    initial = {p: _target(root, p) for p in targets + ([index] if index else [])}
    manifest = jobs[0][0].parent / ".scx-pages.json" if jobs and owner else None
    if manifest:
        initial[manifest] = _target(root, manifest)
        if manifest.exists() and json.loads(manifest.read_text()).get("owner") != owner:
            raise ValueError("B06: plot folder belongs to another project")
    journal = root / ".scx-pending.json"
    if journal.is_symlink() or journal.exists():
        raise RuntimeError("A11: incomplete previous publication")
    with _delivery_stage(root) as stage:
        plots = stage / "pages"
        plots.mkdir()
        paths = [plots / p.name for p, _ in jobs]
        if len({_key(p) for p in paths}) != len(paths):
            raise ValueError("B06: repeated plot job")
        validate_roles([p.stem for p in paths], roles)
        server.verified_save(work, timeout=300)
        if jobs:
            commands = []
            for pdf, (_, (x1, y1, x2, y2)) in zip(paths, jobs):
                commands.append(
                    f'(command "_.-PLOT" "_Y" "Model" "DWG To PDF.pc3" "ISO A3 (420.00 x 297.00 MM)" '
                    f'"_M" "_L" "_N" "_W" "{x1},{y1}" "{x2},{y2}" '
                    f'"_F" "_C" "_Y" {_lsp_str(ctb)} "_Y" "_A" {_lsp_str(str(pdf))} "_N" "_Y")')
            plot_timeout = max(300, len(jobs) * 15)
            result = server.run_lisp("\n".join(commands + ['"pdf_batch_ok"']), timeout=plot_timeout, expected_path=work)
            if result.strip().strip('"') != "pdf_batch_ok":
                raise RuntimeError("A03: plot failed")
            confirm_plot_target(server, work)
            server.verified_save(work, timeout=300)
        merged = stage / "combined.pdf" if merged_pdf else None
        verify_and_merge(paths, merged, titles, roles)
        staged_dwg = stage / "work.dwg"
        _copy(work, staged_dwg)
        with staged_dwg.open("rb") as f:
            if f.read(4) != b"AC10" or staged_dwg.stat().st_size < 128 or file_hash(work) != file_hash(staged_dwg):
                raise RuntimeError("A03: invalid saved drawing copy")
        pairs = [(p, job[0]) for p, job in zip(paths, jobs)]
        if merged:
            pairs.append((merged, merged_pdf))
        retire = []
        if qa_dir and paths:
            images = render_qa_from_pdf_dir(plots, stage / "qa", pages=[p.stem for p in paths], network_page=network_page, roles=roles)
            pairs += [(p, qa_dir / p.name) for p in images]
            retire = stale_qa(qa_dir, images)
        if manifest:
            if any(dst.parent != manifest.parent for dst, _ in jobs):
                raise ValueError("B06: multiple plot directories")
            listing = stage / "pages.json"
            listing.write_text(json.dumps(dict(owner=owner, pages=[p.stem for p in paths],
                                                network=network_page, roles=roles, hashes=[file_hash(p) for p in paths])))
            pairs.append((listing, manifest))
        if index:
            record = stage / "manifest.json"
            hashes = {str(dst.relative_to(root)): file_hash(src) for src, dst in pairs if dst in targets}
            hashes[str(dwg.relative_to(root))] = file_hash(staged_dwg)
            record.write_text(json.dumps(dict(owner=owner, pages=[p.stem for p in paths],
                                               fingerprint=fingerprint, hashes=hashes)))
            pairs.append((record, index))
        if before_publish:
            before_publish()
        if any(_target(root, p) != val for p, val in initial.items()):
            raise RuntimeError("A11: delivery changed since batch started")
        # The DWG is the last switch, just after the final open-document check.
        publish_set(root, pairs + [(staged_dwg, dwg)], check_closed, retire=retire)

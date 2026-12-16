"""Shared template contract. Offline checks do not import the CAD server."""
from __future__ import annotations

import contextlib
import hashlib
import re
import json
import math
import os
from pathlib import Path
import shutil
import tempfile

ALL_49_BLOCKS = [
    # Brand & Frame (3)
    "SCX_FRAME_A3", "SCX_KNX_LOGO", "SCX_RIGVON_LOGO",
    # Floorplan Hubs & 1/2/3/4/6/8-Key Square Panels & Sensors & Curtains (19)
    "SCX_SMART_BOX", "SCX_POWER_BOX", "SCX_WEAK_BOX", "SCX_AC_HATCH",
    "SCX_KNX_PANEL_1", "SCX_KNX_PANEL_2", "SCX_KNX_PANEL_3",
    "SCX_KNX_PANEL_4", "SCX_KNX_PANEL_6", "SCX_KNX_PANEL_8", "SCX_KNX_PANEL",
    "SCX_PRESENCE_SENSOR",
    "SCX_OPEN_CURTAIN_MOTOR", "SCX_ROLLER_MOTOR", "SCX_CURTAIN_MOTOR",
    "SCX_IR_EMITTER", "SCX_SMOKE_SENSOR", "SCX_IPAD_WALL", "SCX_LED_START_DOT",
    # DIN-Rail Cabinet & Modules (19)
    "SCX_CABINET_3ROW", "SCX_MOD_2P_VIGI", "SCX_MOD_BREAKER_MAIN",
    "SCX_MOD_MEANWELL_24V", "SCX_MOD_AUX_24V",
    "SCX_MOD_HDL_KNX_PSU", "SCX_MOD_KNX_PSU",
    "SCX_MOD_HDL_DALI", "SCX_MOD_ABB_DALI", "SCX_MOD_DALI_2CH",
    "SCX_MOD_HDL_GWASC", "SCX_MOD_ZHONGHONG_VRF",
    "SCX_MOD_HUIFENG_K19", "SCX_MOD_THINKA",
    "SCX_MOD_YCZNWL_GW", "SCX_MOD_HOMEKIT",
    "SCX_MOD_DR_RELAY", "SCX_MOD_WAREMA", "SCX_MOD_ACTUATOR_12",
    # Luminaires & Sockets (8)
    "SCX_SPOT_75", "SCX_SPOT_55", "SCX_MAG_GRILLE", "SCX_CHANDELIER",
    "SCX_DOWNLIGHT_CROSS", "SCX_WALL_LIGHT_STRIP", "SCX_SOCKET_STD", "SCX_SOCKET_ALT",
]


DWG = "templates/rigvon_scx_standard.dwg"
META = "templates/scx_native_blocks.json"
PNG = "skill/rigvon-cad-drawing/references/scx_symbol_catalog.png"
LIN = "templates/rigvon_scx.lin"
JOURNAL = "templates/.scx-promotion.json"
TRUNK, BRANCH = "RVVSP2X1_5_LONG", "RVVP2X0_75_LONG"
LEGACY = ("CAT6_LINE", "BVR2X4_LINE", "BV2X1.5_LINE", "RVV2X1.5_LINE",
          "KNX_LINE", "LED_LINE", "EIB", TRUNK)
LINES = (*LEGACY, BRANCH)
LOGO = "SCX_KNX_LOGO"
LOGO_BOX = [-2112.69, -1004.82, 2112.69, 1004.82]
LEGACY_BOX = [1e9, 1e9, -1e9, -1e9]


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def dimensions(name, box):
    if (not isinstance(box, (tuple, list)) or len(box) != 4 or
            not all(type(v) in (int, float) and math.isfinite(v) for v in box)):
        raise ValueError(f"G02 invalid local_bbox for {name}")
    x, y, a, b = box
    w, h = round(a-x, 2), round(b-y, 2)
    if not (0 < w < 1e9 and 0 < h < 1e9):
        raise ValueError(f"G02 non-positive or invalid extent for {name}")
    if name == LOGO and any(abs(v-ref) > .011 for v, ref in zip(box, LOGO_BOX)):
        raise ValueError("G02 KNX logo differs from the isolated 6-HATCH measurement")
    return w, h


def validate_catalog(meta, *, allow_legacy=False):
    blocks = meta.get("blocks")
    if (not isinstance(blocks, dict) or set(blocks) != set(ALL_49_BLOCKS)
            or meta.get("block_count") != 49):
        raise ValueError("G03 invalid block count or names (expected 49)")
    lines = tuple(meta.get("linetypes", ()))
    if lines != LINES and not (allow_legacy and lines == LEGACY):
        raise ValueError("D01 unexpected master linetypes")
    for name, info in blocks.items():
        if not isinstance(info, dict) or info.get("anchor") != ("bl" if name == "SCX_FRAME_A3" else "center"):
            raise ValueError(f"G02 invalid anchor for {name}")
        box = info.get("local_bbox")
        if (lines == LEGACY and name == LOGO and box == LEGACY_BOX
                and info.get("width") == info.get("height") == -2e9):
            continue  # Only the specific Phase 1 legacy sentinel is tolerated.
        if (info.get("width"), info.get("height")) != dimensions(name, box):
            raise ValueError(f"G02 inconsistent dimensions for {name}")
        if "trim_body" in info:
            dimensions(name, info["trim_body"])
    return lines


def read_catalog(root):
    if (root / JOURNAL).exists():
        raise ValueError("G03 unfinished template promotion. Recover the previous generation first.")
    raw = (root / META).read_bytes()
    meta = json.loads(raw)
    lines = validate_catalog(meta, allow_legacy=True)
    if lines == LINES:
        if meta.get("sha256") != {p: digest(root / p) for p in (DWG, PNG, LIN)}:
            raise ValueError("G03 template, catalog or linetype digest mismatch")
    if (root / JOURNAL).exists() or (root / META).read_bytes() != raw:
        raise ValueError("G03 template generation changed during validation")
    return meta


def definitions(source):
    """Keep the two ASCII lines of each definition. No source comments or stray records."""
    rows = [s.strip() for s in source.splitlines() if s.strip() and not s.lstrip().startswith(";")]
    result = {}
    if len(rows) != 2 * len(LINES):
        raise ValueError("D01 missing or duplicate linetype definition")
    for head, data in zip(rows[::2], rows[1::2]):
        name = head[1:].split(",")[0]
        if not head.startswith("*") or name not in LINES or name in result or not data.startswith("A,"):
            raise ValueError("D01 malformed or duplicate linetype")
        result[name] = (head, data)
    for name, label in ((TRUNK, "RVVSP2*1.5"), (BRANCH, "RVVP2*0.75")):
        if f'["{label}",STANDARD,' not in result[name][1]:
            raise ValueError(f"D01 incorrect cable label for {name}")
    return result


def atomic_write(path, content):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = Path(f.name)
        try:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
            if path.exists():
                shutil.copymode(path, tmp)
            else:
                tmp.chmod(0o644)
            f.close()
            os.replace(tmp, path)
        finally:
            tmp.unlink(missing_ok=True)


class UnmanagedLinetypeConflict(ValueError):
    """An intact user definition needs manual migration before LIN sync."""


def _check_unmanaged(path, rows, markers, defs):
    # Keep original row indices even when the managed section is in the middle.
    conflicts = []
    for i, raw in enumerate(rows):
        if markers and markers[0] <= i <= markers[1]:
            continue
        header = (raw.removeprefix(b"\xef\xbb\xbf") if i == 0 else raw).strip()
        if not header.startswith(b"*"):
            continue
        name = header[1:].partition(b",")[0].strip().upper().decode("ascii", "replace")
        if name not in defs:
            continue
        pattern = b""
        for line in rows[i + 1:]:
            value = line.strip()
            if not value or value.startswith(b";"):
                continue
            if value.upper().startswith(b"A,"):
                pattern = value
            break
        old_head = header.decode("utf-8", "backslashreplace")
        old_data = pattern.decode("utf-8", "backslashreplace") if pattern else "(未找到图案行)"
        new_head, new_data = defs[name]
        conflicts.append(
            f"{path.resolve()}:{i + 1}  第 {i + 1} 行 {name}\n"
            f"  区外原定义  {old_head}\n              {old_data}\n"
            f"  安装包定义  {new_head}\n              {new_data}\n"
            f"  迁移示例    *{name}_LOCAL（须先确认名称未占用）"
        )
    if conflicts:
        raise UnmanagedLinetypeConflict(
            "[ACTION REQUIRED G07] D01 unmanaged linetype conflict，原文件未改动。\n"
            + "\n".join(conflicts)
            + "\n1. 先备份 acadiso.lin，核对旧图对区外线型的依赖。"
              "\n2. 确认后手动为区外定义改名并保留图案行，或仅在确认完全重复时移除该重复定义。"
              "保留托管区，随后重跑 bash setup.sh。"
        )


def sync_acadiso(root, path):
    """Only full setup calls this. Preserve user bytes outside the managed block."""
    if path.is_symlink() or not path.is_file():
        raise ValueError("D01 require a regular acadiso.lin")
    catalog = read_catalog(root)
    names = catalog["linetypes"]
    defs = definitions((root / LIN).read_text(encoding="utf-8"))
    original = path.read_bytes()
    if b"\0" in original:
        raise ValueError("G07 unsupported wide-character LIN encoding")
    start, end = (b";; === RIGVON SCX CUSTOM LINETYPES " + tag + b" ===" for tag in (b"START", b"END"))
    rows = original.splitlines(keepends=True)
    markers = [i for i, row in enumerate(rows) if row.rstrip(b"\r\n") in (start, end)]
    if markers:
        if (len(markers) != 2 or not rows[markers[0]].startswith(start)
                or not rows[markers[1]].startswith(end)):
            raise ValueError("D01 ambiguous managed linetype markers")
        prefix, suffix = b"".join(rows[:markers[0]]), b"".join(rows[markers[1]+1:])
    else:
        prefix, suffix = original, b""
    _check_unmanaged(path, rows, markers, defs)
    nl = b"\r\n" if b"\r\n" in original else b"\n"
    if prefix and not prefix.endswith((b"\r", b"\n")):
        prefix += nl
    managed = [line.encode("ascii") for name in names for line in defs[name]]
    updated = prefix + nl.join([start, *managed, end, b""]) + suffix
    if original != updated:
        bak = path.with_suffix(".lin.rigvon_bak")
        if bak.is_symlink():
            raise ValueError("G07 linked backup")
        if bak.exists() and bak.read_bytes() != original:
            bak = bak.with_name(bak.name + "." + hashlib.sha256(original).hexdigest())
        if bak.is_symlink() or (bak.exists() and bak.read_bytes() != original):
            raise ValueError("G07 invalid backup")
        if not bak.exists():
            atomic_write(bak, original)
        if catalog != read_catalog(root):
            raise ValueError("G03 template generation changed during installation")
        if path.read_bytes() != original:
            raise ValueError("D01 acadiso.lin changed during installation")
        atomic_write(path, updated)
    return len(names)


@contextlib.contextmanager
def temporary_lisp(label):
    """Use only for generated or validated programs, not raw project scripts."""
    direct = Path.home() / ".acmcp"
    direct.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=direct, prefix=f"_{label}_", suffix=".lsp", delete=False) as program:
        path = Path(program.name)
    try:
        yield path
    finally:
        path.unlink(missing_ok=True)


def _language(tag):
    name = tag.strip().strip("@").replace("-", "_").casefold()
    if name.startswith(("zh_hans", "zh_cn", "zh_sg")):
        return "zh_cn"
    if name.startswith(("zh_hant", "zh_tw", "zh_hk")):
        return "zh_tw"
    return name


def mac_languages(bundle):
    """App preference overrides the system list. Do not infer active language from mtime."""
    import subprocess
    for domain in (bundle, "NSGlobalDomain"):
        try:
            value = subprocess.run(["/usr/bin/defaults", "read", domain, "AppleLanguages"],
                                   text=True, capture_output=True, timeout=4)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if value.returncode == 0:
            yield from re.findall(r"[a-zA-Z]{2,3}(?:[-_][A-Za-z0-9]+)*", value.stdout)


def acadiso_target(base, bundle, locale="", *, preferred=()):
    year = bundle[len("com.autodesk.AutoCAD"):] if bundle.startswith("com.autodesk.AutoCAD") else ""
    if year not in ("2024", "2025", "2026"):
        return None
    paths = sorted((base / f"AutoCAD {year}").glob("R*/roaming/*/Support/acadiso.lin"))
    if locale or len(paths) > 1:
        for tag in ([locale] if locale else preferred):
            wanted = _language(tag)
            matches = [p for p in paths if _language(p.parents[1].name) == wanted]
            if not matches:
                matches = [p for p in paths if _language(p.parents[1].name) == wanted.split("_")[0]]
            if matches or locale:
                paths = matches
                break
    if len(paths) > 1:
        raise ValueError("G07 ambiguous acadiso.lin, specify RIGVON_CAD_LOCALE and check release directories")
    if paths and paths[0].resolve() != base.resolve() / paths[0].relative_to(base):
        raise ValueError("G07 unexpected link in AutoCAD support path")
    return paths[0] if paths else None


def sync_skill(repo, dest, *, check=False):
    """Manage only shipped files. Keep local additions and never overwrite a changed installation."""
    source = repo / "skill" / "rigvon-cad-drawing"
    names = ("SKILL.md", "references/drawing-rules.md", "references/scx_symbol_catalog.png")
    if (repo / JOURNAL).exists() or dest.is_symlink():
        raise ValueError("G09 unsafe destination or unfinished template promotion")
    if not check:
        dest.mkdir(parents=True, exist_ok=True)
    marker = dest / ".rigvon-files.json"
    if marker.is_symlink():
        raise ValueError("G09 linked file manifest")
    old = json.loads(marker.read_text()) if marker.exists() else {}
    if not isinstance(old, dict):
        raise ValueError("G09 invalid Skill manifest")
    payload = {}
    for rel in names:
        src = source / rel
        if not src.is_file() or src.resolve() != source.resolve() / rel:
            raise ValueError(f"G09 missing or linked Skill resource {rel}")
        data = src.read_bytes()
        if rel.endswith(".md"):
            data = data.replace(b"<REPO_DIR>", str(repo).encode())
        payload[rel] = data
    new = {k: hashlib.sha256(data).hexdigest() for k, data in payload.items()}
    changes = {}
    for key in sorted(set(old) | set(new)):
        path = dest / key
        if (not key or Path(key).is_absolute() or ".." in Path(key).parts or path.is_symlink()
                or path.resolve() != dest.resolve() / key or (path.exists() and not path.is_file())):
            raise ValueError("G09 unsafe installed path")
        current = digest(path) if path.exists() else None
        if current != new.get(key):
            if current and old and current != old.get(key):
                raise ValueError(f"G09 local edits in {key}, original preserved")
            changes[key] = current
    if check:
        return not changes and old == new
    for key, previous in changes.items():
        path = dest / key
        if (digest(path) if path.exists() else None) != previous:
            raise ValueError("G09 concurrent Skill edit")
        if previous:
            backup = dest / ".rigvon-backups" / previous
            if backup.parent.is_symlink() or backup.is_symlink():
                raise ValueError("G09 unexpected backup link")
            backup.parent.mkdir(exist_ok=True)
            if not backup.exists():
                atomic_write(backup, path.read_bytes())
            if digest(backup) != previous:
                raise ValueError("G09 unverified backup")
        if key in new:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write(path, payload[key])
        else:
            path.unlink()
    if old != new:
        atomic_write(marker, json.dumps(new, sort_keys=True).encode())
    if not sync_skill(repo, dest, check=True):
        raise ValueError("G09 post-sync verification failed")
    return True

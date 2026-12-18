"""Offline provenance, production checks and wall evidence for SCX base drawings.

Checksums detect accidental changes to local artifacts. They are not signatures
and do not establish the safety of third-party LISP.
"""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
import re


# Bump for changes in the DWG dump format, parser or automatic clustering.
DUMP_VERSION = 3
DUMP_NAME = "_dwg_dump.tsv"
DUMP_META = "_dwg_dump.meta.json"
CLUSTERS = "clusters.json"


def file_hash(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def record_hash(record: dict) -> str:
    raw = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def dwg_source(dwg: Path) -> dict:
    if not dwg.is_file() or not dwg.stat().st_size:
        raise ValueError(f"C01: source DWG missing or empty ({dwg.name})")
    return {"version": DUMP_VERSION, "dwg": str(dwg.resolve()), "dwg_sha256": file_hash(dwg)}


def verified_dump(folder: Path, dwg: Path) -> dict:
    """Never regenerate a missing/mismatched part of an existing cache here."""
    try:
        info = json.loads((folder / DUMP_META).read_text(encoding="utf-8"))
        expected = dwg_source(dwg)
        expected["tsv_sha256"] = file_hash(folder / DUMP_NAME)
        expected["clusters_sha256"] = file_hash(folder / CLUSTERS)
        if (isinstance(info, dict) and all(info.get(k) == v for k, v in expected.items())
                and type(info.get("rows")) is int and info["rows"] > 0):
            return info
    except (OSError, ValueError) as exc:
        raise ValueError("C01: incomplete dump cache or missing DWG. Inspect into a new directory.") from exc
    raise ValueError("C01: source, version or cache has changed. Inspect into a new directory.")


def structural_layer(layer: str) -> bool:
    """Conservative structural candidates. A generic plan layer is not evidence."""
    if re.search(r"拆除|拆墙|待拆|已拆|拆改|demoli|(?:^|[-_ |.$])demo(?:$|[-_ |.$])|背景|家具|柜|墙饰|墙纸|装饰|灯|吊顶|填充|标注|尺寸|文字|踢脚|"
                 r"hatch|hach|furn|decor|light|anno|text|dim|background|cabinet", layer, re.I):
        return False
    # Bound XREF layers use $0$, $1$, ... instead of the original pipe separator.
    return bool(re.search(r"墙体|结构墙|隔墙|承重墙|结构柱|柱子|墙柱|原墙|新建墙|新砌墙|"
                          r"(?:^|[-_ |.$])(?:walls?|columns?|colu|墙|柱)(?:$|[-_ |.$])",
                          layer, re.I))


def wall_evidence(meta: dict, confirmed: bool = False) -> tuple[str | None, list[tuple]]:
    """Return only wall segments explicitly confirmed or traced to structural layers."""
    if not isinstance(meta, dict):
        raise ValueError("C08: expected wall metadata object")
    segments = meta.get("wall_segments", [])
    layers = meta.get("wall_segment_layers", [])
    if not isinstance(segments, list) or not isinstance(layers, list):
        raise ValueError("C08: expected wall segment and layer lists")
    if not confirmed and len(segments) != len(layers):
        return None, []
    walls = []
    for i, seg in enumerate(segments):
        if not confirmed and (not isinstance(layers[i], str) or not structural_layer(layers[i])):
            continue
        if not isinstance(seg, (list, tuple)) or len(seg) != 4 or not all(
                type(n) in (int, float) and math.isfinite(n) for n in seg):
            raise ValueError("C08: invalid wall segment")
        coords = tuple(map(float, seg))
        if coords[:2] != coords[2:]:
            walls.append(coords)
    if not walls:
        return None, []
    return ("manual" if confirmed else "wall_layer"), walls


def fitted_scale(width: float, height: float, available_w: float, available_h: float) -> float:
    """Cap at 1:1 and preserve small scales that would round to zero."""
    fit = min(available_w / max(1.0, width), available_h / max(1.0, height), 1.0)
    return round(fit, 3) if fit >= .001 else fit


def required_bases(ctx) -> tuple[str, ...]:
    pages = {sno for sno, _ in ctx.sheets}
    result = []
    if pages & {"P003", "P004", "P007", ctx.net_sheet_no, ctx.sock_sheet_no}:
        result.append("plan")
    bases_cfg = ctx.raw.get("bases") if isinstance(ctx.raw.get("bases"), dict) else {}
    has_ceil_led = isinstance(bases_cfg.get("ceil_led"), dict) and bool(bases_cfg["ceil_led"].get("grey_lsp"))
    if pages & {"P005", "P008"} or ("P006" in pages and not has_ceil_led):
        result.append("ceil")
    if "P006" in pages and has_ceil_led:
        result.append("ceil_led")
    return tuple(result)


def read_base_metadata(path, role, *, verify_role=False):
    try:
        meta = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ValueError(f"C02: unreadable {role} metadata") from exc
    if not isinstance(meta, dict) or not isinstance(meta.get("selection", {}), dict):
        raise ValueError(f"C02: invalid {role} metadata")
    if verify_role:
        name = str(meta.get("name", "")).strip().casefold()
        if name != role and not name.endswith(f"_{role}"):
            raise ValueError(f"C02: wrong base for {role}")
        if role == "plan" and meta.get("selection", {}).get("keep_orig_lights", False) is not False:
            raise ValueError("C02: plan keep_orig_lights 须关闭，请重新提取")
        center = meta.get("orig_center")
        if not isinstance(center, list) or len(center) != 2 or not all(
                type(n) in (int, float) and math.isfinite(n) for n in center):
            raise ValueError(f"C02: invalid {role} orig_center")
    return meta


def validate_bases(ctx) -> None:
    """Production preflight only. Demo/TSV previews can run without live inputs."""
    checked, records = {}, {}
    for role in required_bases(ctx):
        bases = ctx.raw.get("bases")
        cfg = bases.get(role) if isinstance(bases, dict) else None
        if not isinstance(cfg, dict) or not all(
                isinstance(cfg.get(k), str) and cfg[k].strip() for k in ("grey_lsp", "meta_json")):
            raise ValueError(f"C02: {role} requires grey_lsp and meta_json")
        lsp, path = ctx._res_path(cfg["grey_lsp"]), ctx._res_path(cfg["meta_json"])
        if not lsp.is_file() or not path.is_file():
            raise ValueError(f"C02: missing {role} grey base or metadata")
        meta = read_base_metadata(path, role, verify_role=True)
        retained = meta.get("selection", {}).get("keep_orig_lights", False)
        if (type(retained) is not bool or role == "ceil" and retained != getattr(ctx, "keep_orig_lights", False)
                or role == "ceil_led" and retained):
            raise ValueError(f"C02: {role} keep_orig_lights 与工程不符，请重新提取")
        count = meta.get("geometry_count")
        if type(count) is not int or count <= 0:
            raise ValueError(f"C02: no verified writable geometry in {role}. Re-extract the base.")
        try:
            lsp_digest = file_hash(lsp)
        except OSError as exc:
            raise ValueError(f"C02: unreadable {role} grey base") from exc
        if lsp_digest != meta.get("grey_sha256"):
            raise ValueError(f"C02: {role} grey base does not match metadata")
        _check_metadata(meta, role, path, checked)
        records[role] = meta
        verify_base_program(lsp, count)

    # Even a ceiling-only P008 can use plan wall anchors and plane differences.
    # Verify the evidence without demanding a grey plan it won't insert.
    if "plan" not in records and records:
        cfg = ctx.raw["bases"].get("plan", {})
        if not isinstance(cfg, dict):
            raise ValueError("C02: invalid plan configuration")
        plan = cfg.get("meta_json")
        if plan is not None and not isinstance(plan, str):
            raise ValueError("C02: invalid plan metadata path")
        if plan and (path := ctx._res_path(plan)).is_file():
            meta = read_base_metadata(path, "plan", verify_role=True)
            _check_metadata(meta, "plan", path, checked)
            records["plan"] = meta
        elif getattr(ctx, "floor_id", None) or "ceil_led" in records:
            raise ValueError("C03: ceiling registration requires plan metadata")

    if getattr(ctx, "unverified_icons", []):
        raise ValueError("C07: unverified original symbols: " + ", ".join(ctx.unverified_icons))
    if getattr(ctx, "pending_wall_panels", []) and any(s == "P003" for s, _ in ctx.sheets):
        raise ValueError(f"C08: P003 unverified panel wall placement: {', '.join(ctx.pending_wall_panels)}")
    validate_registration(ctx, records)


def validate_registration(ctx, records):
    """Match the roles actually consumed by this page plan in local coordinates."""
    if not records:
        return
    floor = getattr(ctx, "floor_id", None)
    prefixes, rotations = set(), set()
    for role, meta in records.items():
        name = meta["name"].strip().casefold()
        prefixes.add(name[:-len(role)].removesuffix("_"))
        rot = meta.get("selection", {}).get("rotate_deg", 0)
        if type(rot) not in (int, float) or rot not in (0, 90, 180, 270):
            raise ValueError(f"C03: {role} invalid rotation")
        rotations.add(rot)
        override = ctx.raw["bases"][role].get("orig_center")
        if override and any(abs(x) > .001 for x in override) and math.dist(override, meta["orig_center"]) > .001:
            raise ValueError(f"C03: {role} orig_center disagrees with extraction")
    if len(prefixes) != 1:
        raise ValueError(f"C03: inconsistent floor prefixes {sorted(prefixes)}")
    if floor:
        key = floor.casefold()
        match = re.fullmatch(r"(-?)(\d+)f", key)
        alias = ("b" if match[1] else "f") + match[2] if match else {"阁楼": "attic"}.get(key, key)
        expected = str(ctx.raw.get("base_prefix") or alias).casefold()
        if not prefixes <= {expected, key}:
            raise ValueError(f"C03: {floor} wrong floor prefix {sorted(prefixes)} (expected {expected})")
    if len(rotations) > 1:
        raise ValueError("C03: inconsistent rotation between base roles")
    if "plan" not in records:
        return
    plan = records["plan"]
    for role, data in records.items():
        if role == "plan":
            continue
        vote = registration(plan, data)
        if vote and vote[0] != (0., 0.):
            raise ValueError(f"C03: {floor or ''} {role} relative offset {vote}")
        if not vote or vote[1] != vote[2]:
            key = record_hash([floor, role, plan["record_sha256"], data["record_sha256"]])
            if ctx.raw["bases"][role].get("registration_review") != key:
                raise ValueError(f"C03: {role} ambiguous alignment {vote}. "
                                 f"Verify both bases before setting registration_review={key}")


def _check_metadata(meta, role, path, checked):
    digest = meta.get("record_sha256")
    if digest != record_hash({k: v for k, v in meta.items() if k != "record_sha256"}):
        raise ValueError(f"C01: {role} metadata changed after extraction")
    source = meta.get("source")
    if not isinstance(source, dict) or not isinstance(source.get("dwg"), str) or not source["dwg"]:
        raise ValueError(f"C01: {role} is offline-only. Re-extract from the verified DWG.")
    if path.parent not in checked:
        checked[path.parent] = verified_dump(path.parent, Path(source["dwg"]))
    if checked[path.parent] != source:
        raise ValueError(f"C01: {role} and cached DWG do not match")


# Accept only the fixed, quoted DXF data emitted by the grey-base exporter.
# Matching the SHA-256 recorded beside the drawing alone cannot establish its origin.
_BASE_INIT = "(if (not _base_ss) (setq _base_ss (ssadd)))"
_NUM = r"-?[0-9]{1,16}(?:\.[0-9]{1,12})?"
_POINT = rf"\(10 {_NUM} {_NUM} 0\.0\)"
_CIRCLE = rf'\(100 \. "AcDbCircle"\) {_POINT} \(40 \. {_NUM}\)'
_DXF = {
    "LINE": rf'\(100 \. "AcDbLine"\) {_POINT} \(11 {_NUM} {_NUM} 0\.0\)',
    "CIRCLE": _CIRCLE,
    "ARC": _CIRCLE + rf' \(100 \. "AcDbArc"\) \(50 \. {_NUM}\) \(51 \. {_NUM}\)',
    "LWPOLYLINE": (r'\(100 \. "AcDbPolyline"\) \(90 \. ([0-9]+)\) \(70 \. [01]\) \(43 \. 0\.0\)'
                   rf'(?: \(10 {_NUM} {_NUM}\)(?: \(42 \. {_NUM}\))?){{2,}}'),
}
_BASE_DATA = {
    kind: re.compile(re.escape(f"""(if (entmake '((0 . "{kind}") (100 . "AcDbEntity") (8 . "SCX-底图-灰阶") """)
                     + r"\(62 \. (?:1|8|252)\) \(370 \. (?:5|18)\) " + data + re.escape(")) (ssadd (entlast) _base_ss))"))
    for kind, data in _DXF.items()
}


def verify_base_program(path, expected):
    lines = path.read_text(encoding="utf-8").splitlines()
    if not lines or lines[0] != _BASE_INIT or len(lines) != expected + 1:
        raise ValueError("C11: unexpected base header or entity count")
    for number, row in enumerate(lines[1:], 2):
        for name, pattern in _BASE_DATA.items():
            match = pattern.fullmatch(row)
            if match:
                if name == "LWPOLYLINE" and int(match[1]) != row.count("(10 "):
                    raise ValueError(f"C11: vertex count mismatch at row {number}")
                break
        else:
            raise ValueError(f"C11: unexpected base instruction at row {number}")


def unique_icons(items):
    """A block and its concentric circles represent one visible symbol.
    Distinct INSERTs at one location stay ambiguous. Retain the largest drawn ring.
    """
    grouped = {}
    for icon in items:
        grouped.setdefault(tuple(icon["pt"]), []).append(icon)
    out = []
    for group in grouped.values():
        out.extend(i for i in group if i.get("kind") != "CIRCLE")
        if not any(i.get("kind") == "INSERT" and i.get("drawn") for i in group):
            rings = [i for i in group if i.get("kind") == "CIRCLE"]
            if rings:
                out.append(max(rings, key=lambda i: (bool(i.get("drawn")), max(i["box"]))))
    return out


def registration(plan, ceil):
    """Compare translations at unique, parallel building segments, in local coordinates."""
    from collections import defaultdict, Counter

    def anchors(meta):
        result = defaultdict(list)
        for x1, y1, x2, y2 in meta.get("wall_segments", []):
            dx, dy = round(x2-x1, 1), round(y2-y1, 1)
            delta = max((dx, dy), (-dx, -dy))
            if delta != (0., 0.):
                result[delta].append(((x1+x2)/2, (y1+y2)/2))
        return result

    a, b = anchors(plan), anchors(ceil)
    votes = Counter()
    for k in a.keys() & b.keys():
        if len(a[k]) == len(b[k]) == 1:
            votes[tuple(round(u-v, 1) for u, v in zip(a[k][0], b[k][0]))] += 1
    if not votes:
        # Repeated identical wall geometry has no unique lengths. Match each
        # distinct complete segment directly when the entire local sets agree.
        if a and a.keys() == b.keys() and all(sorted(a[k]) == sorted(b[k]) for k in a):
            count = sum(len(set(ps)) for ps in a.values())
            return (0., 0.), count, count
        return None
    offset = max(votes, key=votes.get)
    if sum(n == votes[offset] for n in votes.values()) > 1:
        return None
    return offset, votes[offset], sum(votes.values())

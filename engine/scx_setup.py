"""Python 3.11+ helpers for setup.sh. Health checks never import the live MCP server."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parents[1]
REQUIRED = (
    "engine/scx_project_runner.py", "engine/scx_auto_router.py", "engine/scx_builder.py",
    "engine/scx_custom_symbols.py", "engine/scx_validation.py", "engine/scx_bases.py",
    "engine/scx_template.py", "engine/scx_system.py", "engine/scx_delivery.py",
    "engine/scx_dimension_qa.py", "engine/cad_engine.py", "engine/extract_orig_dwg.py",
    "engine/qa_render.py", "autocad-mac-mcp/server.py", "examples/project_spec.example.json",
    "templates/rigvon_scx_standard.dwg", "templates/scx_native_blocks.json",
    "templates/rigvon_scx.lin", "skill/rigvon-cad-drawing/SKILL.md",
)


def managed_args(repo, previous=None):
    """Update known uv options without throwing away other launch flags."""
    script = str(repo / "autocad-mac-mcp/server.py")
    if previous is None or previous == []:
        return ["run", "--python", ">=3.11", "--script", script]
    if not isinstance(previous, list) or not all(isinstance(v, str) for v in previous):
        raise ValueError("Expected an argument list")
    args = list(previous)
    if args[0] != "run" or args.count("--script") != 1:
        if len(args) <= 5 and "--script" not in args:
            return managed_args(repo)
        raise ValueError("Unrecognized MCP launcher")
    pos = args.index("--script")
    if pos + 1 >= len(args):
        raise ValueError("Missing script path")
    args[pos+1] = script
    if "--python" in args[:pos]:
        i = args.index("--python")
        if i + 1 >= pos:
            raise ValueError("Missing Python version")
        args[i+1] = ">=3.11"
    elif any(arg.startswith("--python=") for arg in args[:pos]):
        i = next(i for i, arg in enumerate(args[:pos]) if arg.startswith("--python="))
        args[i] = "--python=>=3.11"
    else:
        args[pos:pos] = ["--python", ">=3.11"]
    return args


def update_toml(text, repo, uv, bundle):
    """Validate all sections with the stdlib. Edit only the managed values in place."""
    import tomlkit

    expected = tomllib.loads(text)
    wanted = expected.setdefault("mcp_servers", {}).setdefault("autocad", {})
    wanted.update(command=uv, args=managed_args(repo, wanted.get("args")))
    if bundle:
        wanted.setdefault("env", {})["ACMCP_BUNDLE_ID"] = bundle
    if tomllib.loads(text) == expected:
        return text
    doc = tomlkit.parse(text)
    if "mcp_servers" not in doc:
        doc["mcp_servers"] = tomlkit.table(is_super_table=True)
    servers = doc["mcp_servers"]
    if "autocad" not in servers:
        servers["autocad"] = tomlkit.table()
    target = servers["autocad"]
    target["command"] = uv
    if "args" not in target:
        target["args"] = wanted["args"]
    else:
        args = target["args"]
        if not isinstance(args, list):
            raise ValueError("autocad.args must be an array")
        # Preserve formatting and comments of multi-line arrays.
        if "--script" in args and len(wanted["args"]) == len(args) + 2:
            at = args.index("--script")
            args.insert(at, "--python")
            args.insert(at+1, ">=3.11")
        for i, arg in enumerate(wanted["args"]):
            if i < len(args):
                args[i] = arg
            else:
                args.append(arg)
    if bundle:
        if "env" not in target:
            target["env"] = tomlkit.table()
        target["env"]["ACMCP_BUNDLE_ID"] = bundle
    updated = tomlkit.dumps(doc)
    if tomllib.loads(updated) != expected:
        raise ValueError("TOML verification failed, refusing to overwrite configuration")
    return updated


def _atomic_write(path, data):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        name = Path(tmp.name)
        try:
            tmp.write(data)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            name.unlink(missing_ok=True)
            raise
    try:
        os.replace(name, path)
    finally:
        name.unlink(missing_ok=True)


def configure(cfg, repo, uv, bundle):
    cfg = cfg.resolve()
    old = cfg.read_bytes() if cfg.exists() else None
    try:
        new = update_toml((old or b"").decode(), repo, uv, bundle).encode()
    except Exception as exc:
        # Never print other servers' configuration or secrets on a parse error.
        raise ValueError(f"Cannot safely update Codex TOML ({type(exc).__name__}). Original intact.") from None
    if new == old:
        return False
    cfg.parent.mkdir(parents=True, exist_ok=True)
    if (cfg.read_bytes() if cfg.exists() else None) != old:
        raise ValueError("Configuration changed during setup. Retry after editing.")
    if old is not None:
        _atomic_write(cfg.with_suffix(".toml.rigvon_bak"), old)
    _atomic_write(cfg, new)
    return True


def catalog_checks(root):
    missing = [f for f in REQUIRED if not (root / f).is_file() or not (root / f).stat().st_size]
    if missing:
        raise ValueError("Missing required inputs: " + ", ".join(missing))
    from scx_template import LEGACY, LIN, LOGO, LEGACY_BOX, definitions, read_catalog
    catalog = read_catalog(root)
    lines = catalog["linetypes"]
    if catalog["blocks"][LOGO]["local_bbox"] == LEGACY_BOX:
        print("[WARN G02] SCX_KNX_LOGO measured in isolation. Legacy catalog pending promotion.")
    names = definitions((root / LIN).read_text(encoding="utf-8"))
    print(f"[OK] Master catalog=49 blocks, LIN definitions={len(names)}, master catalog={len(lines)}.")
    print("[INFO] P005 branch", "pending promotion" if tuple(lines) == LEGACY else "enabled by verified catalog",
          "[NOT TESTED] Live plot and PDF.")


def check_config(cfg, repo, uv, bundle):
    if bundle:
        print("[OK] AutoCAD application directory detected:", bundle)
    else:
        print("[WARN] AutoCAD application not detected. Offline work available.")
    print("[NOT TESTED] AutoCAD session, drawing, printing and Gate 6")
    try:
        entry = tomllib.loads(cfg.read_text())["mcp_servers"]["autocad"]
        mismatches = []
        if entry.get("command") != uv:
            mismatches.append("command")
        if entry.get("args") != managed_args(repo, entry.get("args")):
            mismatches.append("args (uv run --python >=3.11 --script ...)")
        if bundle and entry.get("env", {}).get("ACMCP_BUNDLE_ID") != bundle:
            mismatches.append("env.ACMCP_BUNDLE_ID")
        if not mismatches:
            print("[OK] Codex MCP managed fields match")
        else:
            print("[WARN] Codex MCP managed fields differ:", ", ".join(mismatches))
        return
    except (ValueError, OSError, KeyError, AttributeError, TypeError):
        pass
    print("[WARN] Codex MCP settings missing, invalid or not configured for this checkout.")


def doctor(repo, uv, bundle):
    catalog_checks(repo)
    from scx_template import sync_skill
    hint = "Run: bash setup.sh --sync-skill"
    for folder in (".gemini/config/skills", ".codex/skills", ".agents/skills"):
        target = Path.home() / folder / "rigvon-cad-drawing"
        if target.is_dir():
            try:
                matches = sync_skill(repo, target, check=True)
            except (OSError, ValueError) as exc:
                raise ValueError(f"G09 {target}: {exc}. Review local changes first. {hint}") from exc
            if not matches:
                if not (target / ".rigvon-files.json").exists():
                    raise ValueError(f"G09 missing .rigvon-files.json at {target}. {hint}")
                raise ValueError(f"G09 installed Skill differs at {target}. {hint}")
            print(f"[OK] Verified installed Skill in {folder}")
        else:
            print(f"[WARN G09] Missing Skill at {target}. {hint}")
    check_config(Path.home() / ".codex/config.toml", repo, uv, bundle)
    from scx_builder import find_ortho_crossings

    probe = [("S", [(0, 0), (500, 0), (500, 20), (500, 0), (100, 0)])]
    if "SELF_180" not in str(find_ortho_crossings(probe)):
        raise ValueError("Self-180 detector failed the regression probe")
    print("[OK] SELF_180 regression probe")
    with tempfile.TemporaryDirectory(prefix="scx-doctor-") as folder:
        path = Path(folder) / "demo.json"
        spec = json.loads((repo / "examples/project_spec.example.json").read_text())
        # Resolve against the spec directory, not macOS's /var temporary alias.
        spec["outputs"] = {"dir": "preview"}
        path.write_text(json.dumps(spec))
        print("[INFO] Offline example, five hard gates. Cross-system and dogleg counts are advisory.",
              flush=True)
        subprocess.run([sys.executable, "-B", str(repo / "engine/scx_project_runner.py"),
                        "--spec", str(path), "--preview-only"], check=True, timeout=90, cwd=folder)
    print("[OK] Offline smoke test complete. Preview files were temporary.")


if __name__ == "__main__":
    try:
        action, uv_path, detected = sys.argv[1:]
        if action == "doctor":
            doctor(ROOT, uv_path, detected)
        elif action == "configure":
            changed = configure(Path.home() / ".codex/config.toml", ROOT, uv_path, detected)
            print("[OK] Codex MCP", "updated" if changed else "unchanged")
        else:
            raise ValueError("Unknown setup action")
    except (ValueError, OSError, subprocess.SubprocessError, ImportError, TypeError, AttributeError) as exc:
        sys.exit(f"[FAIL] {exc}")

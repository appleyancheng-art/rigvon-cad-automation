#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
SYNC_ONLY=0
if [[ "${1:-}" == "--sync-skill" ]]; then
  SYNC_ONLY=1
fi

sync_skill_to() {
  local target_dir="$1"
  mkdir -p "$target_dir"
  cp -R "$REPO_DIR/skill/rigvon-cad-drawing/." "$target_dir/"
  # Expand portable <REPO_DIR> placeholder to this machine's real absolute path
  python3 - "$target_dir/SKILL.md" "$REPO_DIR" <<'PY'
import sys
from pathlib import Path
p = Path(sys.argv[1])
repo = sys.argv[2]
p.write_text(p.read_text(encoding="utf-8").replace("<REPO_DIR>", repo), encoding="utf-8")
PY
  echo "   Synced Skill -> $target_dir"
}

echo "=== Syncing rigvon-cad-drawing Skill (Antigravity / Codex / Claude Code) ==="
sync_skill_to "$HOME/.gemini/config/skills/rigvon-cad-drawing"
if [[ -d "$HOME/.codex" ]]; then
  sync_skill_to "$HOME/.codex/skills/rigvon-cad-drawing"
fi
if [[ -d "$HOME/.claude" ]]; then
  sync_skill_to "$HOME/.claude/skills/rigvon-cad-drawing"
fi

if [[ "$SYNC_ONLY" == "1" ]]; then
  echo "=== Skill sync complete ==="
  exit 0
fi

echo "=== 1. Checking uv & Python runtime dependencies ==="
if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found. Install via: curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi
uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow --with ezdxf python3 -c "import mcp, pyproj, pymupdf, PIL, ezdxf; print('Deps OK')"

echo "=== 2. Syncing 8 Rigvon custom linetypes into local AutoCAD acadiso.lin (with backup) ==="
python3 - "$REPO_DIR" <<'PY'
import sys, shutil
from pathlib import Path
repo = Path(sys.argv[1])
lin_src = repo / "templates" / "rigvon_scx.lin"
base = Path.home() / "Library" / "Application Support" / "Autodesk"
hits = sorted(base.glob("AutoCAD */R*/roaming/*/Support/acadiso.lin"), reverse=True) if base.exists() else []
if not hits:
    print("   AutoCAD acadiso.lin not found (skipped; install AutoCAD for Mac 2024+ first).")
    sys.exit(0)
acad_lin = hits[0]
bak = acad_lin.with_suffix(".lin.rigvon_bak")
if not bak.exists():
    shutil.copy2(acad_lin, bak)
txt = acad_lin.read_bytes().decode("gb18030", errors="replace")
ms, me = ";; === RIGVON SCX CUSTOM LINETYPES START ===", ";; === RIGVON SCX CUSTOM LINETYPES END ==="
if ms in txt and me in txt:
    txt = txt.split(ms)[0].rstrip() + "\n" + txt.split(me)[1]
block = "\n" + ms + "\n" + lin_src.read_text(encoding="utf-8").strip() + "\n" + me + "\n"
safe = [";; Rigvon IntelliCasa (SCX Standard v2.0) Custom Cable Linetypes" if (ln.startswith(";;") and "Rigvon" in ln) else ln for ln in (txt.rstrip() + "\n" + block).splitlines()]
acad_lin.write_bytes(("\r\n".join(safe) + "\r\n").encode("gb18030", errors="replace"))
print(f"   Synced 8 custom linetypes -> {acad_lin} (backup: {bak.name})")
PY

echo "=== 3. Running AutoCAD TRUSTEDPATHS setup (optional if AutoCAD is currently open) ==="
echo "   Tip: Open any DWG in AutoCAD for Mac and grant Accessibility permission in System Settings."
uv run --script "$REPO_DIR/autocad-mac-mcp/server.py" --setup || true

echo ""
echo "=== Done! Add this MCP config to your AI client ==="
echo ""
echo "[Antigravity / Claude (~/.gemini/config/mcp_config.json)]:"
cat <<JSON
{
  "mcpServers": {
    "autocad": {
      "command": "$(command -v uv)",
      "args": ["run", "--script", "$REPO_DIR/autocad-mac-mcp/server.py"],
      "env": { "ACMCP_BUNDLE_ID": "com.autodesk.AutoCAD2026" }
    }
  }
}
JSON
echo ""
echo "[Codex (~/.codex/config.toml)]:"
cat <<TOML
[mcp_servers.autocad]
command = "$(command -v uv)"
args = ["run", "--script", "$REPO_DIR/autocad-mac-mcp/server.py"]

[mcp_servers.autocad.env]
ACMCP_BUNDLE_ID = "com.autodesk.AutoCAD2026"
TOML

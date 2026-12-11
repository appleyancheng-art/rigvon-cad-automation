#!/usr/bin/env bash
set -euo pipefail

REPO_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "=== 1. Checking uv & Python runtime dependencies ==="
if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found. Install via: curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi
uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with ezdxf python3 -c "import mcp, pyproj, pymupdf, ezdxf; print('Deps OK')"

echo "=== 2. Syncing Skill to ~/.gemini/config/skills/rigvon-cad-drawing ==="
mkdir -p "$HOME/.gemini/config/skills/rigvon-cad-drawing"
cp -R "$REPO_DIR/skill/rigvon-cad-drawing/." "$HOME/.gemini/config/skills/rigvon-cad-drawing/"

echo "=== 3. Running AutoCAD TRUSTEDPATHS setup ==="
echo "Make sure AutoCAD 2026 is open with a drawing, and Accessibility permission is granted."
uv run --script "$REPO_DIR/autocad-mac-mcp/server.py" --setup || true

echo "=== Done ==="
echo "Next: add the 'autocad' block from mcp_config.example.json to your MCP config."

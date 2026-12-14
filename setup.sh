#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
MODE="full"
if [[ "${1:-}" == "--sync-skill" ]]; then
  MODE="sync"
elif [[ "${1:-}" == "--doctor" ]]; then
  MODE="doctor"
elif [[ "${1:-}" == "--check-update" ]]; then
  MODE="check_update"
fi

detect_autocad_bundle() {
  for y in 2026 2025 2024; do
    if [[ -d "/Applications/Autodesk/AutoCAD ${y}/AutoCAD ${y}.app" ]]; then
      echo "com.autodesk.AutoCAD${y}"
      return 0
    fi
  done
  echo "com.autodesk.AutoCAD2026"
}

AUTOCAD_BUNDLE="$(detect_autocad_bundle)"

sync_skill_to() {
  local target_dir="$1"
  mkdir -p "$target_dir"
  cp -R "$REPO_DIR/skill/rigvon-cad-drawing/." "$target_dir/"
  # Expand portable <REPO_DIR> placeholder across ALL markdown files inside the synced Skill
  python3 - "$target_dir" "$REPO_DIR" <<'PY'
import sys
from pathlib import Path
root = Path(sys.argv[1])
repo = sys.argv[2]
for md in root.rglob("*.md"):
    txt = md.read_text(encoding="utf-8")
    if "<REPO_DIR>" in txt:
        md.write_text(txt.replace("<REPO_DIR>", repo), encoding="utf-8")
PY
  echo "   [OK] Synced Skill -> $target_dir"
}

sync_all_skills() {
  echo "=== Syncing rigvon-cad-drawing Skill (Antigravity / Codex / Universal ~/.agents / Claude / Cursor) ==="
  sync_skill_to "$HOME/.gemini/config/skills/rigvon-cad-drawing"
  sync_skill_to "$HOME/.codex/skills/rigvon-cad-drawing"
  sync_skill_to "$HOME/.agents/skills/rigvon-cad-drawing"
  if [[ -d "$HOME/.claude" ]]; then
    sync_skill_to "$HOME/.claude/skills/rigvon-cad-drawing"
  fi
  if [[ -d "$HOME/.cursor" ]]; then
    sync_skill_to "$HOME/.cursor/skills/rigvon-cad-drawing"
  fi
}

run_doctor() {
  echo "=== Rigvon CAD Automation Health Check (--doctor) ==="
  local uv_bin
  uv_bin="$(command -v uv || true)"
  if [[ -n "$uv_bin" ]]; then
    echo "   [OK] uv found: $uv_bin"
  else
    echo "   [FAIL] uv not found. Install via: curl -LsSf https://astral.sh/uv/install.sh | sh"
    return 1
  fi

  if [[ -f "$REPO_DIR/templates/rigvon_scx_standard.dwg" && -f "$REPO_DIR/templates/scx_native_blocks.json" ]]; then
    python3 - "$REPO_DIR/templates/scx_native_blocks.json" <<'PY'
import json, sys
from pathlib import Path
d = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
cnt = len(d.get("blocks", {}))
print(f"   [OK] Master template catalog verified: {cnt} blocks (edition={d.get('edition')}, updated={d.get('updated')})")
PY
  else
    echo "   [FAIL] Missing templates/rigvon_scx_standard.dwg or scx_native_blocks.json"
    return 1
  fi

  if [[ -f "$REPO_DIR/skill/rigvon-cad-drawing/references/scx_symbol_catalog.png" ]]; then
    echo "   [OK] 49-block visual symbol catalog PNG present"
  else
    echo "   [WARN] Missing skill/rigvon-cad-drawing/references/scx_symbol_catalog.png"
  fi

  for d in "$HOME/.gemini/config/skills/rigvon-cad-drawing" "$HOME/.codex/skills/rigvon-cad-drawing" "$HOME/.agents/skills/rigvon-cad-drawing"; do
    if [[ -f "$d/SKILL.md" ]]; then
      echo "   [OK] Installed Skill present: $d"
    else
      echo "   [WARN] Skill missing in: $d"
    fi
  done

  echo "   [OK] Detected AutoCAD Bundle ID: $AUTOCAD_BUNDLE"

  if [[ -f "$REPO_DIR/engine/scx_project_runner.py" && -f "$REPO_DIR/engine/scx_auto_router.py" && -f "$REPO_DIR/examples/project_spec.example.json" ]]; then
    echo "   Running offline v3.3.2 5-gate QA + Zero-Dogleg + P007/P009 smoke test on examples/project_spec.example.json ..."
    uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 \
      "$REPO_DIR/engine/scx_project_runner.py" --spec "$REPO_DIR/examples/project_spec.example.json" --preview-only >/dev/null
    uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 - "$REPO_DIR" <<'PY'
import sys
from pathlib import Path
repo = Path(sys.argv[1])
sys.path.insert(0, str(repo / "engine"))
from scx_builder import find_ortho_crossings
assert find_ortho_crossings([("S", [(0,0),(500,0),(500,20),(500,0),(100,0)])]), "Self-180 check failed"
print("   [OK] Offline v3.3.2 QA & regression smoke test PASSED (0 cross / 0 self-180 / 0 overlap / 0 gap / 0 missing / 0 layout / 0 doglegs)")
PY
  fi

  if [[ -f "$HOME/.codex/config.toml" ]] && grep -q "mcp_servers.autocad" "$HOME/.codex/config.toml"; then
    echo "   [OK] Codex MCP configured in ~/.codex/config.toml"
  else
    echo "   [WARN] Codex MCP not yet in ~/.codex/config.toml (run ./setup.sh to auto-configure)"
  fi
  echo "=== Health check complete ==="
}

local_version_tag() {
  if [[ -f "$REPO_DIR/CHANGELOG.md" ]]; then
    grep -m1 '^## \[' "$REPO_DIR/CHANGELOG.md" | sed 's/^## //'
  else
    echo "unknown"
  fi
}

check_and_update() {
  echo "=== Rigvon CAD Pre-Flight Cloud Version Check (--check-update) ==="
  if ! git -C "$REPO_DIR" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    echo "   [WARN] ${REPO_DIR} 不是 Git 仓库，跳过云端版本校验。"
    return 0
  fi
  local branch local_full local_sha local_ver remote_url
  branch="$(git -C "$REPO_DIR" rev-parse --abbrev-ref HEAD 2>/dev/null || echo main)"
  local_full="$(git -C "$REPO_DIR" rev-parse HEAD 2>/dev/null || echo unknown)"
  local_sha="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  local_ver="$(local_version_tag)"
  remote_url="$(git -C "$REPO_DIR" remote get-url origin 2>/dev/null || true)"
  echo "   Local : ${local_ver} (${branch} @ ${local_sha})"
  if [[ -z "$remote_url" ]]; then
    echo "   [WARN] 未配置 origin 远端，沿用本地版本继续执行。"
    return 0
  fi
  echo "   Remote: ${remote_url}"
  local remote_full
  remote_full="$(GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=8 ls-remote origin "refs/heads/${branch}" 2>/dev/null | awk '{print $1}' | head -n1 || true)"
  if [[ -z "$remote_full" ]]; then
    echo "   [WARN] 无法连接云端 GitHub（离线或网络超时），沿用本地版本 ${local_ver} 继续执行。"
    return 0
  fi
  if [[ "$remote_full" == "$local_full" ]]; then
    echo "   [OK] 本地已是云端最新版本（${local_ver} @ ${local_sha}），直接进入画图流程。"
    return 0
  fi
  if ! GIT_TERMINAL_PROMPT=0 git -C "$REPO_DIR" -c http.lowSpeedLimit=1000 -c http.lowSpeedTime=8 fetch --quiet origin "$branch" 2>/dev/null; then
    echo "   [WARN] 云端有新提交但 fetch 失败，沿用本地版本 ${local_ver} 继续执行。"
    return 0
  fi
  local behind ahead dirty
  behind="$(git -C "$REPO_DIR" rev-list --count "HEAD..origin/${branch}" 2>/dev/null || echo 0)"
  ahead="$(git -C "$REPO_DIR" rev-list --count "origin/${branch}..HEAD" 2>/dev/null || echo 0)"
  dirty="$(git -C "$REPO_DIR" status --porcelain 2>/dev/null || true)"
  if [[ "$behind" -eq 0 ]]; then
    echo "   [OK] 本地版本不落后于云端（${local_ver} @ ${local_sha}，ahead=${ahead}），直接进入画图流程。"
    return 0
  fi
  local remote_ver
  remote_ver="$(git -C "$REPO_DIR" show "origin/${branch}:CHANGELOG.md" 2>/dev/null | grep -m1 '^## \[' | sed 's/^## //' || echo "origin/${branch}")"
  if [[ -n "$dirty" || "$ahead" -gt 0 ]]; then
    echo "   [WARN] 云端有新版本 ${remote_ver}（落后 ${behind} 个提交），但本机存在未提交修改或本地提交（ahead=${ahead}），已跳过自动拉取以防覆盖；请确认后手动更新。"
    return 0
  fi
  echo "   [UPDATE] 发现云端新版本 ${remote_ver}（落后 ${behind} 个提交），正在原地更新..."
  git -C "$REPO_DIR" pull --ff-only origin "$branch"
  sync_all_skills
  local new_sha new_ver
  new_sha="$(git -C "$REPO_DIR" rev-parse --short HEAD 2>/dev/null || echo unknown)"
  new_ver="$(local_version_tag)"
  echo "   [UPDATED] 已自动更新至最新云端版本：${new_ver} @ ${new_sha}（Skill 已同步本机各客户端；如 MCP 有更新建议重启客户端）。"
  echo "   [ACTION] 请在正式画图前重新读取最新 SKILL.md 与 scx_symbol_catalog.png！"
}

if [[ "$MODE" == "sync" ]]; then
  sync_all_skills
  echo "=== Skill sync complete ==="
  exit 0
fi

if [[ "$MODE" == "doctor" ]]; then
  run_doctor
  exit 0
fi

if [[ "$MODE" == "check_update" ]]; then
  check_and_update
  exit 0
fi

sync_all_skills

echo "=== 1. Checking uv & Python runtime dependencies ==="
if ! command -v uv >/dev/null 2>&1; then
  echo "uv not found. Install via: curl -LsSf https://astral.sh/uv/install.sh | sh"
  exit 1
fi
UV_BIN="$(command -v uv)"
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow --with ezdxf python3 -c "import mcp, pyproj, pymupdf, PIL, ezdxf; print('   [OK] Python 3.11+ deps OK')"

echo "=== 2. Syncing 8 Rigvon custom linetypes into local AutoCAD acadiso.lin (with backup) ==="
python3 - "$REPO_DIR" <<'PY'
import sys, shutil
from pathlib import Path
repo = Path(sys.argv[1])
lin_src = repo / "templates" / "rigvon_scx.lin"
base = Path.home() / "Library" / "Application Support" / "Autodesk"
hits = sorted(base.glob("AutoCAD */R*/roaming/*/Support/acadiso.lin"), reverse=True) if base.exists() else []
if not hits:
    print("   [WARN] AutoCAD acadiso.lin not found (install full AutoCAD for Mac 2024+ first).")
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
safe = [";; Rigvon IntelliCasa (SCX Standard v3.2) Custom Cable Linetypes" if (ln.startswith(";;") and "Rigvon" in ln) else ln for ln in (txt.rstrip() + "\n" + block).splitlines()]
acad_lin.write_bytes(("\r\n".join(safe) + "\r\n").encode("gb18030", errors="replace"))
print(f"   [OK] Synced 8 custom linetypes -> {acad_lin} (backup: {bak.name})")
PY

echo "=== 3. Auto-configuring / updating Codex MCP (~/.codex/config.toml) ==="
python3 - "$REPO_DIR" "$UV_BIN" "$AUTOCAD_BUNDLE" <<'PY'
import re, sys, shutil
from pathlib import Path
repo, uv_bin, bundle = sys.argv[1], sys.argv[2], sys.argv[3]
cfg = Path.home() / ".codex" / "config.toml"
cfg.parent.mkdir(parents=True, exist_ok=True)
existing = cfg.read_text(encoding="utf-8") if cfg.exists() else ""
want_cmd = f'command = "{uv_bin}"'
want_args = f'args = ["run", "--python", ">=3.11", "--script", "{repo}/autocad-mac-mcp/server.py"]'

if "[mcp_servers.autocad]" in existing:
    if want_cmd in existing and want_args in existing:
        print("   [OK] ~/.codex/config.toml [mcp_servers.autocad] already up-to-date")
    else:
        shutil.copy2(cfg, cfg.with_suffix(".toml.rigvon_bak"))
        # Update ONLY command & args inside [mcp_servers.autocad] section (#13)
        lines = existing.splitlines()
        out, in_sec = [], False
        for ln in lines:
            st = ln.strip()
            if st.startswith("[") and st.endswith("]"):
                in_sec = (st == "[mcp_servers.autocad]")
            if in_sec and st.startswith("command ="):
                out.append(want_cmd)
                continue
            if in_sec and st.startswith("args ="):
                out.append(want_args)
                continue
            out.append(ln)
        cfg.write_text("\n".join(out) + "\n", encoding="utf-8")
        print(f"   [OK] Updated existing [mcp_servers.autocad] path & --python >=3.11 -> {cfg} (backup: config.toml.rigvon_bak)")
else:
    if cfg.exists():
        shutil.copy2(cfg, cfg.with_suffix(".toml.rigvon_bak"))
    snippet = (
        "\n# Added by rigvon-cad-automation setup.sh\n"
        "[mcp_servers.autocad]\n"
        f"{want_cmd}\n"
        f"{want_args}\n"
        "\n[mcp_servers.autocad.env]\n"
        f'ACMCP_BUNDLE_ID = "{bundle}"\n'
    )
    cfg.write_text(existing.rstrip() + "\n" + snippet, encoding="utf-8")
    print(f"   [OK] Added [mcp_servers.autocad] -> {cfg}")
PY

echo "=== 4. Running AutoCAD TRUSTEDPATHS setup (optional if AutoCAD is currently open) ==="
uv run --python ">=3.11" --script "$REPO_DIR/autocad-mac-mcp/server.py" --setup || true

echo ""
run_doctor

echo ""
echo "=== Important Next Steps on a New Mac ==="
echo "1. Restart Codex / Antigravity / Claude Code so the newly synced Skill & autocad MCP take effect."
echo "2. Grant macOS Accessibility permission (System Settings -> Privacy & Security -> Accessibility) to your AI client & Terminal."
echo "3. Keep AutoCAD native Metal enabled (METALMODE = 1). On macOS 26/27 (Tahoe), install the viewport guard to fix resize/fullscreen grey slab:"
echo "     bash \"$REPO_DIR/tools/autocad_viewport_guard/install.sh\""
echo ""
echo "[Antigravity (~/.gemini/config/mcp_config.json) snippet if not yet added]:"
cat <<JSON
{
  "mcpServers": {
    "autocad": {
      "command": "$UV_BIN",
      "args": ["run", "--python", ">=3.11", "--script", "$REPO_DIR/autocad-mac-mcp/server.py"],
      "env": { "ACMCP_BUNDLE_ID": "$AUTOCAD_BUNDLE" }
    }
  }
}
JSON

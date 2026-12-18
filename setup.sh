#!/usr/bin/env bash
set -euo pipefail

export PATH="/opt/homebrew/bin:/usr/local/bin:$HOME/.local/bin:$PATH"
REPO_DIR="$(cd "$(dirname "$0")" && pwd)"
usage() {
  echo "Usage: bash setup.sh [--sync-skill | --doctor | --check-update]" >&2
  exit 2
}
if (( $# == 0 )); then
  MODE=full
elif (( $# == 1 )); then
  case "$1" in
    --sync-skill) MODE=sync ;;
    --doctor) MODE=doctor ;;
    --check-update) MODE=check_update ;;
    *) usage ;;
  esac
else
  usage
fi

detect_autocad_bundle() {
  for y in 2026 2025 2024; do
    if [[ -d "/Applications/Autodesk/AutoCAD ${y}/AutoCAD ${y}.app" ]]; then
      echo "com.autodesk.AutoCAD${y}"
      return 0
    fi
  done
  return 0
}

AUTOCAD_BUNDLE="$(detect_autocad_bundle)"

sync_skill_to() {
  if [[ -e "$REPO_DIR/templates/.scx-promotion.json" ]]; then
    echo "[FAIL G03] Template promotion incomplete. Restore the verified set first." >&2
    return 1
  fi
  local target_dir="$1"
  python3 -B - "$target_dir" "$REPO_DIR" <<'PY'
import sys
from pathlib import Path
target, repo = map(Path, sys.argv[1:])
sys.path.insert(0, str(repo / "engine"))
from scx_template import sync_skill
sync_skill(repo, target)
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

  if [[ ! -s "$REPO_DIR/engine/scx_setup.py" ]]; then
    echo "[FAIL] Missing engine/scx_setup.py"
    return 1
  fi
  local uv_args=(run)
  if [[ "${UV_OFFLINE:-}" == "1" ]]; then
    uv_args+=(--offline)
  fi
  "$uv_bin" "${uv_args[@]}" --no-project --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow \
    python3 -B "$REPO_DIR/engine/scx_setup.py" doctor "$uv_bin" "$AUTOCAD_BUNDLE"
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
  if [[ "$branch" != "main" ]]; then
    echo "   [WARN G10] 非生产分支，保留当前检出，跳过自动更新。"
    return 0
  fi
  if [[ "${UV_OFFLINE:-0}" == 1 ]]; then
    echo "   [WARN G10] 已指定离线模式，云端版本未核对。"
    return 0
  fi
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
  behind="$(git -C "$REPO_DIR" rev-list --count "HEAD..FETCH_HEAD" 2>/dev/null || echo unknown)"
  ahead="$(git -C "$REPO_DIR" rev-list --count "FETCH_HEAD..HEAD" 2>/dev/null || echo unknown)"
  dirty="$(git -C "$REPO_DIR" status --porcelain 2>/dev/null || echo unknown)"
  if [[ "$ahead" == unknown || "$behind" == unknown || "$(git -C "$REPO_DIR" rev-parse FETCH_HEAD)" != "$remote_full" ]]; then
    echo "   [WARN G10] 远端状态发生变化或无法比较，本轮未更新。"
    return 0
  elif [[ "$ahead" -gt 0 && "$behind" -gt 0 ]]; then
    echo "   [WARN G10] 本机和云端已分叉，禁止自动合并。"
    return 0
  elif [[ "$ahead" -gt 0 ]]; then
    echo "   [WARN G10] 本机领先云端，含尚未发布的提交。"
    return 0
  fi
  if [[ "$behind" -eq 0 ]]; then
    echo "   [OK] 本地版本不落后于云端（${local_ver} @ ${local_sha}，ahead=${ahead}），直接进入画图流程。"
    return 0
  fi
  local remote_ver
  remote_ver="$(git -C "$REPO_DIR" show "FETCH_HEAD:CHANGELOG.md" 2>/dev/null | grep -m1 '^## \[' | sed 's/^## //' || echo "origin/${branch}")"
  if [[ -n "$dirty" || "$ahead" -gt 0 ]]; then
    echo "   [WARN] 云端有新版本 ${remote_ver}（落后 ${behind} 个提交），但本机存在未提交修改或本地提交（ahead=${ahead}），已跳过自动拉取以防覆盖；请确认后手动更新。"
    return 0
  fi
  echo "   [UPDATE] 发现云端新版本 ${remote_ver}（落后 ${behind} 个提交），正在原地更新..."
  git -C "$REPO_DIR" merge --ff-only "$remote_full"
  bash "$REPO_DIR/setup.sh" --sync-skill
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

echo "=== 2. Syncing verified Rigvon custom linetypes into local AutoCAD acadiso.lin (with backup) ==="
lin_status=0
python3 -B - "$REPO_DIR" "$AUTOCAD_BUNDLE" <<'PY' || lin_status=$?
import os
import sys
from pathlib import Path
repo = Path(sys.argv[1])
base = Path.home() / "Library" / "Application Support" / "Autodesk"
sys.path.insert(0, str(repo / "engine"))
from scx_template import UnmanagedLinetypeConflict, acadiso_target, mac_languages, sync_acadiso
path = acadiso_target(base, sys.argv[2], os.environ.get("RIGVON_CAD_LOCALE", ""), preferred=mac_languages(sys.argv[2]))
if not path:
    print("   [WARN G07] No matching AutoCAD support file, skipped local LIN sync.")
else:
    print(f"   [G07] Selected locale {path.parents[1].name}")
    try:
        count = sync_acadiso(repo, path)
    except UnmanagedLinetypeConflict as conflict:
        print(conflict, file=sys.stderr)
        sys.exit(78)
    print(f"   [OK] Synced {count} catalogued linetypes")
PY
# Only a preserved user definition may defer step 2. Corrupt assets, ambiguous
# locales, backup failures and all other errors still stop the installer.
if [[ "$lin_status" == 78 ]]; then
  trap 'echo "[ACTION REQUIRED G07] 安装未完成。原 acadiso.lin 未改动，请按第 2 步提示人工确认冲突后重跑 bash setup.sh。" >&2' EXIT
elif [[ "$lin_status" != 0 ]]; then
  exit "$lin_status"
fi

echo "=== 3. Auto-configuring / updating Codex MCP (~/.codex/config.toml) ==="
uv run --no-project --python ">=3.11" --with "tomlkit==0.12.0" \
  python3 -B "$REPO_DIR/engine/scx_setup.py" configure "$UV_BIN" "$AUTOCAD_BUNDLE"

echo "=== 4. Offline health check (--doctor) ==="
run_doctor

echo ""
echo "=== Important Next Steps on a New Mac ==="
echo "1. Restart Codex / Antigravity / Claude Code so the newly synced Skill & autocad MCP take effect."
echo "2. Grant macOS Accessibility permission to your AI client & Terminal:"
echo "   - macOS <=26: System Settings -> Privacy & Security -> Accessibility (系统设置 -> 隐私与安全性 -> 辅助功能)"
echo "   - macOS 27+:  System Settings -> Privacy & Security -> 系统与App保护覆盖 -> 控制整台Mac和所有App"
echo "3. Keep AutoCAD native Metal enabled (METALMODE = 1). On macOS 26/27 (Tahoe), install the viewport guard to fix resize/fullscreen grey slab:"
echo "     bash \"$REPO_DIR/tools/autocad_viewport_guard/install.sh\""
echo "4. [NOT TESTED] 新机须单独配置 AutoCAD 受信任路径 TRUSTEDPATHS，保持 SECURELOAD>=1。"
echo "   确认另一端空闲并获准独占后，新建或打开一张测试图，停在绘图区，关闭弹窗。"
echo "   在本仓库根目录执行以下命令，只信任当前用户的 ~/.acmcp 直属目录（0700，不能是符号链接）。"
echo '     uv run --python ">=3.11" --script autocad-mac-mcp/server.py --setup'
echo "   看到 [OK] Verified 后，在 AutoCAD 命令行输入 TRUSTEDPATHS，核对 $HOME/.acmcp 后按 Esc。"
echo "   若自动设置受限，在 AutoCAD 偏好设置的受信任位置中手动添加该目录并复验。不要信任整个项目或降低 SECURELOAD。"
echo ""
echo "[Antigravity (~/.gemini/config/mcp_config.json) snippet if not yet added]:"
python3 - "$REPO_DIR" "$UV_BIN" "$AUTOCAD_BUNDLE" <<'PYCFG'
import json, sys
repo, command, bundle = sys.argv[1:]
entry = {"command": command, "args": ["run", "--python", ">=3.11", "--script", repo + "/autocad-mac-mcp/server.py"]}
if bundle:
    entry["env"] = {"ACMCP_BUNDLE_ID": bundle}
print(json.dumps({"mcpServers": {"autocad": entry}}, ensure_ascii=False, indent=2))
PYCFG

exit "$lin_status"

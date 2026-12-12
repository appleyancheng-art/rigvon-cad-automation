# 睿光智能 CAD 自动化 — Antigravity × Codex 协同规范

> **仓库地址**：`https://github.com/appleyancheng-art/rigvon-cad-automation`（Public）
> **现行绘图主标准**：**沈晨笑标准版 v2.3**（最近更新日期：`2026-12-12`；基准母版：`templates/rigvon_scx_standard.dwg` + 8 种线型 `templates/rigvon_scx.lin` + 15 个扩展图块 `scripts/scx_custom_symbols.py`）。旧版「徐月华版 v5.1」已归档至 `archive/xuyuehua/`，新项目默认不再使用。

## 1. 启动必读顺序（每次切换 Agent 接力时）

1. 本文件 `AGENTS.md`（底线与同步规矩）
2. `HANDOFF_STATE.md`（当前最新进展、已验证产物、未完成 Backlog 与最近 commit）
3. `COLLABORATION.md`（Antigravity × Codex 分工矩阵、AutoCAD 独占锁协议、10 条 Mac AutoCAD 避坑铁律）
4. `skill/rigvon-cad-drawing/SKILL.md` & `docs/rigvon-cad-spec-scx-v2.md`（完整绘图规范）

## 2. AutoCAD 2026 独占串行铁律

- Mac 版 AutoCAD 自动化依赖 `System Events` 窗口激活与键盘事件，**严禁 Antigravity 与 Codex 并发操作 AutoCAD**。
- 任意 Agent 调用 AutoCAD 前必须检查 `~/.acmcp/agent.lock`；空闲时写入自身标识与 PID，结束后务必关闭临时工作图 `_*.dwg` 并删除锁文件。
- 纯 Python 离线任务（PDF 解析、正交布线预演 `--preview-only`、LISP 代码生成、代码审查、单元测试、文档更新）无需加锁，可随时推进。

## 3. 隐私与公开仓库安全红线

- **严禁提交**客户原始图纸、方案 PDF、生成成品图纸与本地质检缓存：`.gitignore` 已屏蔽 `samples/`、`outputs/`、`analysis/`、`workspace_data/`。每次 `git add` 前必须核对 `git status`，确保零隐私文件进入暂存区。
- 代码与 Skill 文档中**严禁写死个人绝对路径**（如 `/Users/xxx/...`）；统一使用 `Path(__file__).resolve().parent.parent`（`ROOT`）、`Path.home()` 或 `<REPO_DIR>` 占位符（由 `./setup.sh` 安装时自动展开）。

## 4. 三端同步规矩（GitHub + Antigravity Skill + Codex Skill）

1. 修改 `skill/rigvon-cad-drawing/` 后，执行 `./setup.sh --sync-skill`（或手动同步）确保仓库内 Skill、`~/.gemini/config/skills/rigvon-cad-drawing/` 与 `~/.codex/skills/rigvon-cad-drawing/` 三处一致。
2. **GitHub 每次更新必须写明明确更新日期（`YYYY-MM-DD`）**：完成代码、模板、线型或规范更新并验证通过后，推送 `origin main` 前必须同步更新：
   - `README.md` 顶部「最近更新日期」与「最近更新记录」表；
   - `CHANGELOG.md` 顶部新增带明确日期（`## [vX.Y] - YYYY-MM-DD`）的变更记录；
   - `HANDOFF_STATE.md` 顶部最后更新时间与里程碑；
   - `git commit` 提交信息开头或正文显式写明更新日期 `[YYYY-MM-DD]`（并遵守本地提交与联网推送分条执行原则）。
3. 严禁修改系统文件、严禁执行 `sudo` 或 `rm -rf`。

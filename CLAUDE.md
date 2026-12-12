# 睿光智能 CAD 施工对接图自动化（内部分发生产版 v3.0.1）

> **更新日期**：`2026-12-12` ｜ **分发仓库**：`https://github.com/appleyancheng-art/rigvon-cad-automation`

本仓库是给同事电脑及所有 AI 编程助手（**Codex / Antigravity / Claude Code / Cursor / 豆包 / Trae**）直接安装的**纯净生产分发版**。

## 零、安装、复用与更新铁律（AI 助手必读，防重复乱克隆）

1. **先检查是否已安装，已有就直接用**：
   - 检查本机是否已有 `~/rigvon-cad-automation` 或已安装的 Skill（`~/.agents/skills/rigvon-cad-drawing/SKILL.md`、`~/.codex/skills/rigvon-cad-drawing/SKILL.md`、`~/.gemini/config/skills/rigvon-cad-drawing/SKILL.md`）。
   - **如果本机已安装**：日常画图直接调用已安装路径，**严禁重复 `git clone`**！
   - **如果本机已指向开发源仓（`rigvon-cad-automation-Source`）**：严禁在本机重复克隆公开仓运行 `./setup.sh` 覆盖开发环境！
2. **首次安装必须固定目录 `~/rigvon-cad-automation`**：
   - 严禁克隆进单次对话临时目录（例如 `~/Doubao/chats/...`、`/tmp/...`），否则删对话后 Skill 与 MCP 路径立即失效！
   - 标准首次安装命令：`git clone https://github.com/appleyancheng-art/rigvon-cad-automation.git ~/rigvon-cad-automation && cd ~/rigvon-cad-automation && chmod +x setup.sh && ./setup.sh`。
3. **版本更新必须原地 `git pull` + `./setup.sh`**：
   - 进入已有仓库目录（默认 `~/rigvon-cad-automation`，或读取已装 `SKILL.md` 第 8 行的仓库路径）执行：
     `git pull --ff-only && ./setup.sh`
   - 对照 `README.md` / `CHANGELOG.md` 顶部最新更新日期确认升级成功；若 MCP 脚本有更新，提醒用户重启 AI 客户端。
4. **豆包 / 终端类 Agent 无需卡在“原生 MCP 未配置”**：
   - 核心 5 步出图工具（`engine/extract_orig_dwg.py`、`engine/scx_project_runner.py`、`engine/qa_render.py`）通过命令行直接调用 `autocad-mac-mcp/server.py` 驱动 AutoCAD；即使客户端界面尚未手动添加原生 MCP 工具，只要终端可执行命令并具备 macOS 辅助功能权限，即可直接画图。

## 一、最高优先级出图红线（严禁违背）

1. **必须先读 Skill 与图鉴**：画任何图纸前，先读取 `skill/rigvon-cad-drawing/SKILL.md`、`skill/rigvon-cad-drawing/references/drawing-rules.md` 与 `skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`（39 个内置标准图块 + 8 种线型图鉴）。
2. **严禁手搓画图**：严禁在空白图或客户原图里手画图框、图例、标题栏、电箱、面板、灯具！必须走内置 39 块母版 `templates/rigvon_scx_standard.dwg` 与统一引擎 `engine/scx_project_runner.py`。
3. **强制 5 步流水线**：
   - 第 1 步：`engine/extract_orig_dwg.py --inspect` 勘察客户原始 `.dwg` 的平面/天花区域；
   - 第 2 步：`engine/extract_orig_dwg.py --extract` 提取 `0.05mm` 极细灰阶底图与带 500/1000mm 坐标标尺的 `plan_grid.png` / `ceil_grid.png`，结合方案 PDF 读出真实坐标；
   - 第 3 步：参照 `examples/project_spec.example.json` 填写 `project_spec.json`；
   - 第 4 步：运行 `engine/scx_project_runner.py --spec <json> --preview-only`，**三门禁 QA（交叉/压设备/端点缝隙）必须全为 `0 / 0 / 0`** 并读图复核 `preview_P003..P006.png`；
   - 第 5 步：运行 `engine/scx_project_runner.py --spec <json>` 实机成图，读图验收自动生成的 180/450 DPI `*_qa/*.png` 后再交付。
4. **Mac AutoCAD 铁律**：保持 `METALMODE = 1`（严禁设 `0` 造成缩放汉字乱码）；严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA`；不要用命令行 `_.-INSERT`。

# 睿光智能 CAD 施工对接图自动化（内部分发生产版 v3.3.3）

> **更新日期**：`2026-12-14` ｜ **分发仓库**：`https://github.com/appleyancheng-art/rigvon-cad-automation`

本仓库是给同事电脑及所有 AI 编程助手（**Codex / Antigravity / Claude Code / Cursor / 豆包 / Trae**）直接安装的**纯净生产分发版**。

## 零、安装、复用与更新铁律（AI 助手必读，防重复乱克隆）

1. **每次画图前先自动核对云端版本（有新版先原地更新）**：
   - 每次开始画图/改图任务时，先执行 `bash "<REPO_DIR>/setup.sh" --check-update` 核对本地与云端 GitHub 最新版本；若云端有更新且工作区干净，自动完成 `git pull --ff-only` 与本机 Skill 同步，**更新后重新读取最新 `SKILL.md` 与图鉴再开始画图**；若已是最新或离线则直接继续。
2. **先检查是否已安装，已有就直接用**：
   - 检查本机是否已有 `~/rigvon-cad-automation` 或已安装的 Skill（`~/.agents/skills/rigvon-cad-drawing/SKILL.md`、`~/.codex/skills/rigvon-cad-drawing/SKILL.md`、`~/.gemini/config/skills/rigvon-cad-drawing/SKILL.md`）。
   - **如果本机已安装**：日常画图直接调用已安装路径，**严禁重复 `git clone`**！
   - **如果本机已指向开发源仓（`rigvon-cad-automation-Source`）**：严禁在本机重复克隆公开仓运行 `./setup.sh` 覆盖开发环境！
3. **首次安装必须固定目录 `~/rigvon-cad-automation`**：
   - 严禁克隆进单次对话临时目录（例如 `~/Doubao/chats/...`、`/tmp/...`），否则删对话后 Skill 与 MCP 路径立即失效！
   - 标准首次安装命令：`git clone https://github.com/appleyancheng-art/rigvon-cad-automation.git ~/rigvon-cad-automation && cd ~/rigvon-cad-automation && chmod +x setup.sh && ./setup.sh`。
4. **手工全量版本更新必须原地 `git pull` + `./setup.sh`**：
   - 进入已有仓库目录（默认 `~/rigvon-cad-automation`，或读取已装 `SKILL.md` 第 8 行的仓库路径）执行：
     `git pull --ff-only && ./setup.sh`
   - 对照 `README.md` / `CHANGELOG.md` 顶部最新更新日期确认升级成功；若 MCP 脚本有更新，提醒用户重启 AI 客户端。
5. **豆包 / 终端类 Agent 无需卡在“原生 MCP 未配置” + `uv run` 必带 `--python ">=3.11"`**：
   - 核心 5 步出图工具（`engine/extract_orig_dwg.py`、`engine/scx_project_runner.py`、`engine/qa_render.py`）通过命令行直接调用 `autocad-mac-mcp/server.py` 驱动 AutoCAD；
   - 所有 `uv run` 命令必须显式带 `--python ">=3.11"`，防止在新 Mac 默认 Python 3.9.6 上解析 `mcp>=1.2` 失败。

## 一、最高优先级出图红线（严禁违背）

1. **必须先核对云端版本再读 Skill 与图鉴**：画任何图纸前，先执行 `./setup.sh --check-update` 确保为最新版本，再读取 `skill/rigvon-cad-drawing/SKILL.md`、`skill/rigvon-cad-drawing/references/drawing-rules.md` 与 `skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`（49 个内置标准图块含 1/2/3/4/6/8 键正方形面板与 ABB/HDL/中虹/惠风K19/Thinka 导轨模块 + 8 种线型图鉴）。
2. **严禁手搓画图、严禁绕过引擎用 `ezdxf` / `AcCoreConsole` 重绘母版块；缺省图标先询问后自绘并同步云端**：严禁在空白图或客户原图里手画图框、图例、标题栏或已内置母版块！必须走内置 49 块母版 `templates/rigvon_scx_standard.dwg` 与统一引擎 `engine/scx_project_runner.py`。若方案出现图块库暂未收录的新产品/新模块图标，须先询问用户是否需要按沈晨笑标准版矢量风格现场自绘；经确认后写入 `engine/scx_custom_symbols.py` 并运行 `scripts/bake_scx_template_v3.py` 永久烘焙入母版与图鉴，**项目收尾时将新增通用图块（严禁含客户文件）同步回云端 GitHub 仓库**，方便全团队下次自动拉取复用。
3. **强制流水线（云端查新 + 面板 0mm 贴墙 + 窗帘贴墙角 + 直线灯带端点硬吸附 + 内置 `<1s` 零交叉自动布线 + 六门禁硬质检）**：
   - 第 0 步：`bash ./setup.sh --check-update` 自动核对云端版本，有新版先原地同步再重读规范；
   - 第 1 步：`engine/extract_orig_dwg.py --inspect` 勘察客户原始 `.dwg` 的平面/天花区域；
   - 第 2 步：`engine/extract_orig_dwg.py --extract` 提取 `0.05mm` 极细灰阶底图（导出 `wall_segments`，支持 `--crop-walls`、`--exclude-layers`、`--keep-orig-icons`）、带标尺网格图及含 `other_objects`（`IMAGE/OLE2FRAME`）的 `<name>_candidates.json`；
   - 第 3 步：参照 `examples/project_spec.example.json` 填写 `project_spec.json`（所有壁装智能面板须标明 `wall_x`/`wall_y` + `wall_side` 或 `snap_to_wall: true` 实现 **0.0 mm 紧贴墙面**；窗帘电机必须紧凑贴窗帘盒左/右端墙角；直线灯带自动强制端头接线且防共线压红线；**`routes` 留空 `{}`** 直接交给 `engine/scx_auto_router.py` 非均匀精确网格自动求解零交叉零波折布线，支持 P007 木作回路与 P009 网络监控专页）；
   - 第 4 步：运行 `engine/scx_project_runner.py --spec <json> --preview-only`，**五门禁硬质检（交叉含单线 180° 自重叠 / 压设备 / 端点缝隙 / 100% 覆盖 / 电箱不重叠不超框）全为 `0 / 0 / 0 / 0 / 0` 且末端波折为 `0`**；
   - 第 5 步：运行 `engine/scx_project_runner.py --spec <json>`（可按需加 `--no-pdf` 或 `--keep-orig-icons`）多行 staged `.lsp` 极速写盘并通过实机 **Gate 6（`EXTMIN/EXTMAX`）** 后视觉验收交付，成品统一保存为 `<项目名称>KNX智能施工图.dwg`（及按需 `.pdf`）。
4. **Mac AutoCAD 铁律**：保持 `METALMODE = 1`（严禁设 `0` 造成缩放汉字乱码）；**严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA = 0`**；不要用命令行 `_.-INSERT`。

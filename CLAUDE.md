# 睿光智能 CAD 施工对接图自动化（内部分发生产版 v4.0）

> **更新日期**：`2026-12-18` ｜ **分发仓库**：`https://github.com/appleyancheng-art/rigvon-cad-automation`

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

1. **必须先核对云端版本再读 Skill 与图鉴**：画任何图纸前，先执行 `./setup.sh --check-update` 确保为最新版本，再读取 `skill/rigvon-cad-drawing/SKILL.md`、`skill/rigvon-cad-drawing/references/drawing-rules.md` 与 `skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`（49 个内置标准图块含 1/2/3/4/6/8 键正方形面板与 ABB/HDL/中虹/惠风K19/Thinka 导轨模块及线型图鉴）。
2. **严禁手搓画图、严禁绕过引擎用 `ezdxf` / `AcCoreConsole` 重绘母版块；缺省图标须先征得同意再自绘**：严禁在空白图或客户原图里手画图框、图例、标题栏或已内置母版块！必须走内置 49 块母版 `templates/rigvon_scx_standard.dwg` 与统一引擎 `engine/scx_project_runner.py`。若方案出现图块库暂未收录的新产品/新模块图标，须先询问用户是否需要按沈晨笑标准版矢量风格现场自绘；经确认后写入 `engine/scx_custom_symbols.py` 并更新图块清单。`scripts/bake_scx_template_v3.py --dry-run` 仅离线检查。须确认单写者空闲并持锁，用 `--stage` 在隔离副本生成候选，单独审核并获准后方可用 `--promote` 更新母版与图鉴。项目收尾先用 `git status` 核对文件范围，排除客户图纸、项目配置和输出。**只读克隆请生成仅含通用图块变更的脱敏补丁或 PR，交管理员审核合入研发源仓，再由管理员统一发布。禁止直接推送公开仓。**
3. **强制流水线（云端查新 + 面板 0mm 贴墙 + 窗帘贴墙角 + 直线灯带端点硬吸附 + 自动布线 + 五项离线检查 + 实机 Gate 6）**：
   - 调用 AutoCAD 前，向用户确认另一端没有 CAD 任务，并核对独占锁 `~/.acmcp/agent.lock`。不得在他人任务或未保存的工作图中试运行。
   - 第 0 步：`bash ./setup.sh --check-update` 自动核对云端版本，有新版先原地同步再重读规范；
   - 第 1 步：`engine/extract_orig_dwg.py --inspect` 勘察客户原始 `.dwg` 的平面/天花区域；
   - 第 2 步：`engine/extract_orig_dwg.py --extract` 提取 `0.05mm` 极细灰阶底图（导出 `wall_segments`，支持 `--crop-walls`、`--exclude-layers`、`--keep-orig-icons`）、带标尺网格图及含 `other_objects`（`IMAGE/OLE2FRAME`）的 `<name>_candidates.json`；
   - 多楼层别墅按 `examples/villa_spec.example.json` 配置 `floors[]`，引擎逐层核验并跳过无设备的空页。母版有 49 块和 9 种线型，另有 8 款运行时扩展块，平层按需加载。先按层核对窗口、前缀和旋转，再运行 `engine/extract_orig_dwg.py --extract "<原图.dwg>" --extract-batch "<windows.json>" --out-dir "<工作目录>"`。只有 `ceil` 能保留原灯，`keep_orig_lights` 须与工程一致，`plan` 和 `ceil_led` 均不保留原灯。
   - 第 3 步：参照 `examples/project_spec.example.json` 填写 `project_spec.json`（壁装面板默认吸附墙面，手填 `wall_x`/`wall_y` + `wall_side` 仍须核实支撑，柜面提示须复核；窗帘电机必须紧凑贴窗帘盒左/右端墙角；直线灯带自动强制端头接线且防共线压红线；**`routes` 留空 `{}`** 直接交给 `engine/scx_auto_router.py` 非均匀精确网格自动求解布线路径，支持 P007 木作回路与 P009 网络监控专页）；
   - 第 4 步：运行 `engine/scx_project_runner.py --spec <json> --preview-only`，逐项核对离线五门禁结果。核实 `previews.json` 中 `certificate_status` 为 `signed` 且根质检目录的 `preview.sha256` 有效。出现 `F04 DIAGNOSTIC ONLY` 或凭据缺失时只可排查。末端波折及 P003 跨系统交叉属于告警，须另行复核。P008 显示 `NOT_EVALUATED` 表示未评估，补齐底图资料并复核后才能进入实机出图；
   - 第 5 步：运行 `engine/scx_project_runner.py --spec <json>`，`--keep-orig-icons` 须与预演一致。局部选页、`--force` 或 `--no-pdf` 只写入独立草稿目录，不覆盖正式成品。完整出图通过实机 **Gate 6（`EXTMIN/EXTMAX`）** 后逐页目检，交付 `<项目名称>KNX智能施工图.dwg` 和配套 PDF。
4. **Mac AutoCAD 铁律**：保持 `METALMODE = 1`（严禁设 `0` 造成缩放汉字乱码）；**严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA = 0`**；不要用命令行 `_.-INSERT`。

---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范（沈晨笑标准版 v3.0）在 Mac 版 AutoCAD 2024/2025/2026 中自动生成可编辑 CAD 施工对接图（DWG + ISO A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/插座/施工对接图、使用睿光 CAD 模板出图、批量生成模块排布图、设备系统图或平面布线图时必须使用本技能，并严格走配置驱动通用引擎与三门禁自动质检。
---

# 睿光智能 CAD 施工对接图 Skill（沈晨笑标准版 v3.0.1 — 通用分发生产版）

> **更新日期**：`2026-12-12` ｜ **仓库根目录**：`<REPO_DIR>`（由 `./setup.sh` 自动绑定本机路径）

---

## ⚠️ 最高优先级红线（任何 AI Agent 严禁违反）

无论你是 **Codex、Antigravity、Claude Code、Cursor 还是豆包/Trae 等助手**，接到安装、更新或画图任务时，以下规则为绝对红线：

0. **先查后装、严禁重复克隆、终端直跑不卡原生 MCP**：
   - **日常画图直接用本机已装好的 `<REPO_DIR>`**：只要你已经读到本 `SKILL.md`，说明本机已经安装完毕！**严禁**再次 `git clone` 新副本，**严禁**克隆进 `~/Doubao/chats/...` 或 `/tmp/...` 等临时对话目录（新电脑首次安装必须固定克隆到 `~/rigvon-cad-automation`）。
   - **版本更新必须原地升级**：收到“更新到最新版”指令时，直接进入已存在的 `<REPO_DIR>` 执行 `git pull --ff-only && ./setup.sh` 并核对 `CHANGELOG.md` 最新日期，严禁再克隆一份覆盖。
   - **豆包等无原生 MCP 配置文件的客户端可直接终端出图**：核心 5 步脚本（`engine/extract_orig_dwg.py`、`engine/scx_project_runner.py`、`engine/qa_render.py`）通过命令行直接驱动 AutoCAD，**无需**等待客户端手动配好对话内原生 MCP 工具即可立即按 5 步流程画图。
1. **严禁手搓画图**：**绝对禁止**在空白图或客户原始 `.dwg` 里直接用 `LINE`/`CIRCLE`/`RECTANGLE` 或 `autocad_draw` 手画图框、标题栏、图例、机柜模块或设备图标！必须基于内置 39 块的母版 `<REPO_DIR>/templates/rigvon_scx_standard.dwg`，通过统一引擎 `<REPO_DIR>/engine/scx_project_runner.py`（或 `engine/scx_builder.py` 的 `ScxDrawingBuilder`）生成全套图纸。
2. **严禁盲猜坐标**：拿到客户原始装修 `.dwg` 后，**必须先运行 `engine/extract_orig_dwg.py`** 导出带 500/1000mm 坐标标尺的 `plan_grid.png` / `ceil_grid.png`，用读图工具看清真实坐标后再填 `project_spec.json`。
3. **严禁跳过三门禁离线预演**：向 AutoCAD 写入前，**必须先运行 `scx_project_runner.py --spec <spec.json> --preview-only`**，确保三项自动化几何质检门禁全部为 **`0 / 0 / 0`**（零交叉、线段与非终点设备零重叠、全图端点实测边框偏差 `<=4mm`），并目视检查 `preview_P003..P006.png`。
4. **严禁未做视觉复检即交付**：AutoCAD 生成结束后，必须读取 `engine/qa_render.py` 自动生成的 180 DPI 全页图与 450 DPI 关键接点放大图，确认无误后再交付。
5. **Mac AutoCAD 铁律**：保持 **`METALMODE = 1`**（禁止设 `0` 导致 Apple Silicon 缩放汉字乱码）；严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA`；不要用命令行 `_.-INSERT` 插块。

---

## 核心资产位置（全自包含、零外部缓存依赖）

- **39 块合一零缺陷空白母版**（已永久烘焙全部 24 原生块 + 15 自定义块、13 个 `SCX-*` 图层、8 种线型）：`<REPO_DIR>/templates/rigvon_scx_standard.dwg`
- **39 图块实测精确尺寸与缩放元数据**（引擎自动查表计算 0.00mm 精确贴边盒）：`<REPO_DIR>/templates/scx_native_blocks.json`
- **39 图块 + 8 线型可视化图鉴（开始画图前必看）**：`<REPO_DIR>/skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`
- **8 种自定义带文字线型定义**：`<REPO_DIR>/templates/rigvon_scx.lin`
- **4 个通用核心生产脚本**：
  - 原图勘察与 0.05mm 细底图提取器：`<REPO_DIR>/engine/extract_orig_dwg.py`
  - 配置驱动一键成图引擎（含三门禁 QA）：`<REPO_DIR>/engine/scx_project_runner.py`
  - 底层沈晨笑画图与几何避障库：`<REPO_DIR>/engine/scx_builder.py`、`engine/cad_engine.py`
  - 180/450 DPI 视觉质检渲染器：`<REPO_DIR>/engine/qa_render.py`
- **标准配置模板**：`<REPO_DIR>/examples/project_spec.example.json`
- **完整绘图规则细则**：`<REPO_DIR>/skill/rigvon-cad-drawing/references/drawing-rules.md`
- **Mac AutoCAD 2026 右侧灰块守护程序**：`<REPO_DIR>/tools/autocad_viewport_guard/install.sh`

---

## 强制 5 步标准执行流程（任意新客户项目）

当用户提供「**装修公司原始 `.dwg` + 智能方案 PDF/Keynote**」时，严格按以下 5 步执行：

### 第 1 步：看标准图鉴 + 勘察客户原始 `.dwg`
先读图查看 `<REPO_DIR>/skill/rigvon-cad-drawing/references/scx_symbol_catalog.png` 与 `<REPO_DIR>/examples/project_spec.example.json`，再运行原图勘察：
```bash
uv run --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --inspect "<客户原始.dwg>" --out-dir "<项目工作目录>/extracted"
```
查看生成的 `dwg_overview_clusters.png` 与 `clusters.json`，确定**平面家具图**与**天花吊顶图**对应的 Cluster 编号（或手动窗口坐标）。

### 第 2 步：提取 0.05mm 极细灰阶底图 + 生成坐标网格图
分别提取平面图（`plan`）与天花图（`ceil`）：
```bash
uv run --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --extract "<客户原始.dwg>" --cluster <平面ClusterID> --name plan --out-dir "<项目工作目录>/extracted"

uv run --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --extract "<客户原始.dwg>" --cluster <天花ClusterID> --name ceil --out-dir "<项目工作目录>/extracted"
```
打开生成的 **`plan_grid.png`** 和 **`ceil_grid.png`**（自带 500/1000mm 毫米坐标标尺，原点 `(0,0)` 为户型中心）以及客户方案 PDF，精确核对并记下：
- BOM 清单（机柜型号、模块排布、4/8 键面板数、人在传感器数、开合帘/卷帘电机数、75/55 射灯数、格栅灯数、普通开关吊灯数、吊顶/木作灯带与驱动数）；
- 按需决定的图页范围（有插座图出 `P000–P009`，无插座图出 `P000–P008`，严禁虚构不存在的系统）；
- 每个设备的 plan-relative `(rx, ry)` 毫米坐标与朝向（强电箱 `power_box` 按原图嵌墙旋转；`recommended_plan_scale` 直接取自 `plan_meta.json`）。

### 第 3 步：填写 `project_spec.json` 并运行离线预演 + 三门禁质检
复制 `<REPO_DIR>/examples/project_spec.example.json` 为 `<项目工作目录>/project_spec.json` 填入真实数据，先跑离线预演：
```bash
uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 "<REPO_DIR>/engine/scx_project_runner.py" \
  --spec "<项目工作目录>/project_spec.json" --preview-only
```
- 检查终端三门禁输出：**交叉 = 0、设备重叠 = 0、端点缝隙 = 0**；若非全零，按终端打印的坐标调整 `routes` 节点直至全零！
- 用读图工具查看 `preview_P003.png` ~ `preview_P006.png` 确认布线清晰美观、无绕远或误接。

### 第 4 步：AutoCAD 实机批量成图 + 导出带书签合并 A3 PDF
三门禁全零后，执行正式成图（约 60–90 秒，脚本自动锁定 ABC 英文键盘，避免豆包/搜狗等中文输入法吞字符）：
```bash
uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 -u "<REPO_DIR>/engine/scx_project_runner.py" \
  --spec "<项目工作目录>/project_spec.json"
```
脚本会自动：复制 39 块合一母版 → 构建 0.05mm 极细底图块 → 写入全部图纸 → 保存可编辑 `.dwg` → 批量导出 ISO A3 PDF → 合并带中文书签的 `_全N页.pdf` → 自动调用 `qa_render.py` 生成 180 DPI 全页 + 450 DPI 关键接点放大图。

### 第 5 步：双门禁视觉验收后交付
逐张读图核对 `*_qa/P000_full.png` ~ `P008_full.png` 及 `zoom_P002..P006*.png`：
- 标题栏项目名/图名/图号/日期准确无乱码；
- P002 系统图 DALI 单根纯黑且主干/支线等宽（`cw=18.0`），窗帘电机四线齐全，全部接点 0mm 贴合；
- P003–P006 灰阶底图纤细（`0.05mm`），DALI/照明电源一对一放射不叠线，KNX 点对点手拉手无字密虚线 `KNX_LINE` 不穿图块，P005 双线真 Offset 不打叉、普通吊灯不在 DALI 内，P006 天蓝色独立回路+`SCX_LED_START_DOT` 实心圆点清晰、检修口全套前后统一。

---

## 标准 10 页图纸体系一览（沈晨笑标准版 v3.0）

| 图号 | 图纸名称 | 底图 | 核心标准要点（详见 `references/drawing-rules.md`） |
| :--- | :--- | :--- | :--- |
| **P000** | 封面 | 无 | `SCX_KNX_LOGO` + `SCX_RIGVON_LOGO` + `睿光 全宅智能` + 粗黑条 + 项目名 + 制图/审核/日期/电话 |
| **P001** | KNX模块排布图 | `SCX_CABINET_3ROW` (`21.0839x`) | 真实 DIN 模数排布全部模块 + 正下方居中红字型号（`Arial Unicode MS`） |
| **P002** | KNX设备系统图 | 无（原理框图） | **DALI 单根纯黑线且主干/支线等宽 `cw=18.0`**；无无关弱电箱/iPad；右侧合并单绿框；开合帘与卷帘各接 4 线；全部圆弦/边框 0mm 齐边 |
| **P003** | KNX设备布线图 | 0.05mm 灰阶平面 | DALI 一对一星型放射到 `K1..Kn` 外框；KNX 点对点手拉手 `KNX_LINE`（`lts=1.0`）止于边框；CAT6 错开入机箱；iPad 不入总线 |
| **P004** | 照明电源布线图 | 0.05mm 灰阶平面 | 强电箱按真实嵌墙旋转；`BVR 2*4` 主进线 + 各路 `BV 2*2.5` 一对一平行放射到 `K1..Kn`，与所有非目标设备保持 `>=50mm` 净距 |
| **P005** | 灯具布线图 | 0.05mm 灰阶天花 | 仅接 DALI 调光灯具（排除普通开关吊灯）；橙 `BV2X1.5_LINE`（`lts=1.0`）+ 蓝 `RVVSP2X1_5_LONG`（`lts=0.10`）真 Offset 75mm 双线，零交叉 |
| **P006** | 吊顶灯带布线图 | 0.05mm 灰阶天花 | 仅吊顶灯带 + 独立开关吊灯；每条独立天蓝色（ACI `140`）回路线错开入 `K` 外框 + 起端 `SCX_LED_START_DOT`（`r=40mm`）实心圆点 |
| **P007** | 木作灯带布线图 | 0.05mm 灰阶平面 | 红虚线 `LED_LINE` 标出全屋柜体/台盆/踢脚线木作灯带与留线说明 |
| **P008** | 灯具定位图 | 0.09mm 彩色天花 | 展示全屋灯具点位（含吊灯）与毫米定位尺寸 |
| **P009** | 插座布置图（按需） | 0.05mm 灰阶平面 | 仅原项目含插座布置需求时生成（`SCX_SOCKET_STD` / `SCX_SOCKET_ALT`） |

---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范（沈晨笑标准版 v3.1）在 Mac 版 AutoCAD 2024/2025/2026 中自动生成可编辑 CAD 施工对接图（DWG + ISO A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/插座/施工对接图、使用睿光 CAD 模板出图、批量生成模块排布图、设备系统图或平面布线图时必须使用本技能，并严格走配置驱动通用引擎、全自动零交叉布线器与五门禁硬质检。
---

# 睿光智能 CAD 施工对接图 Skill（沈晨笑标准版 v3.1 — 通用分发生产版）

> **更新日期**：`2026-12-13` ｜ **仓库根目录**：`<REPO_DIR>`（由 `./setup.sh` 自动绑定本机路径）

---

## ⚠️ 最高优先级红线（任何 AI Agent 严禁违反）

无论你是 **Codex、Antigravity、Claude Code、Cursor 还是豆包/Trae 等助手**，接到安装、更新或画图任务时，以下规则为绝对红线：

0. **先查后装、严禁重复克隆、终端直跑不卡原生 MCP**：
   - **日常画图直接用本机已装好的 `<REPO_DIR>`**：只要你已经读到本 `SKILL.md`，说明本机已经安装完毕！**严禁**再次 `git clone` 新副本，**严禁**克隆进 `~/Doubao/chats/...` 或 `/tmp/...` 等临时对话目录（新电脑首次安装必须固定克隆到 `~/rigvon-cad-automation`）。
   - **版本更新必须原地升级**：收到“更新到最新版”指令时，直接进入已存在的 `<REPO_DIR>` 执行 `git pull --ff-only && ./setup.sh` 并核对 `CHANGELOG.md` 最新日期，严禁再克隆一份覆盖。
   - **豆包等无原生 MCP 配置文件的客户端可直接终端出图**：核心 5 步脚本（`engine/extract_orig_dwg.py`、`engine/scx_project_runner.py`、`engine/qa_render.py`）通过命令行直接驱动 AutoCAD，**无需**等待客户端手动配好对话内原生 MCP 工具即可立即按 5 步流程画图。
   - **所有 `uv run` 必须显式带 `--python ">=3.11"`**：防止在默认 Python 3.9.6 的新 Mac 上解析 `mcp>=1.2` 失败。
1. **严禁手搓画图、严禁绕过引擎自写 `ezdxf` / `AcCoreConsole` 重绘母版块**：
   - **绝对禁止**在空白图或客户原始 `.dwg` 里直接用 `LINE`/`CIRCLE`/`RECTANGLE`、`autocad_draw` 或自写 `ezdxf` 脚本手画图框、标题栏、图例、机柜模块或假 `SCX_*` / `XH_*` 图标！
   - 必须基于内置 39 块的母版 `<REPO_DIR>/templates/rigvon_scx_standard.dwg`，通过统一引擎 `<REPO_DIR>/engine/scx_project_runner.py`（或 `engine/scx_builder.py` 的 `ScxDrawingBuilder`）生成全套图纸。
2. **严禁盲猜坐标**：拿到客户原始装修 `.dwg` 后，**必须先运行 `engine/extract_orig_dwg.py`** 导出带 500/1000mm 坐标标尺的 `plan_grid.png` / `ceil_grid.png` 及精确矢量候选点 `<name>_candidates.json`，结合方案 PDF 核实真实坐标后再填 `project_spec.json`。
3. **布线默认留空 `"routes": {}` 交给内置自动布线器**：v3.1 内置 `<REPO_DIR>/engine/scx_auto_router.py`（正交 A* + Prim MST KNX + 多候选防折返双线蛇形 P005 + 网格错开扇出 P003/P004/P006），50 射灯全套图纸可在 `<1s` 内自动算出零交叉路径；**禁止**浪费时间手写多轮 `refine_routes*.py` 猜坐标！
4. **严禁跳过五门禁离线预演**：向 AutoCAD 写入前，**必须先运行 `scx_project_runner.py --spec <spec.json> --preview-only`**，确保五项自动化硬质检门禁全部为 **`0 / 0 / 0 / 0 / 0`**（零交叉 / 线段与非目标设备零重叠 / 端点贴边偏差 `<=4mm` / **100% 工程覆盖率无漏接灯具或设备** / **布局完整性无电箱重叠、无底图压标题栏**），并目视检查 `preview_P003..P006.png`。
5. **严禁未做视觉复检即交付**：AutoCAD 生成结束后，必须读取 `engine/qa_render.py` 自动生成的 180 DPI 全页图与 450 DPI 关键接点放大图，确认无误后再交付。
6. **Mac AutoCAD 铁律**：保持 **`METALMODE = 1`**（禁止设 `0` 导致 Apple Silicon 缩放汉字乱码）；**严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA = 0`**；不要用命令行 `_.-INSERT` 插块。

---

## 核心资产位置（全自包含、零外部缓存依赖）

- **39 块合一零缺陷空白母版**（已永久烘焙全部 24 原生块 + 15 自定义块、13 个 `SCX-*` 图层、8 种线型）：`<REPO_DIR>/templates/rigvon_scx_standard.dwg`
- **39 图块实测精确尺寸与缩放元数据**（引擎自动查表计算 0.00mm 精确贴边盒 + P001 真实宽度自动换行）：`<REPO_DIR>/templates/scx_native_blocks.json`
- **39 图块 + 8 线型可视化图鉴（开始画图前必看）**：`<REPO_DIR>/skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`
- **8 种自定义带文字线型定义**：`<REPO_DIR>/templates/rigvon_scx.lin`
- **5 个通用核心生产模块**：
  - 原图勘察与 0.05mm 细底图提取器（含嵌套块展开 + 矢量候选点表）：`<REPO_DIR>/engine/extract_orig_dwg.py`
  - 全自动零交叉避障正交布线器：`<REPO_DIR>/engine/scx_auto_router.py`
  - 配置驱动一键成图引擎（含自动居中缩放 + P001 真实宽度自动换行 + P008 自动定位标注 + 五门禁 QA）：`<REPO_DIR>/engine/scx_project_runner.py`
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
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --inspect "<客户原始.dwg>" --out-dir "<项目工作目录>/extracted"
```
查看生成的 `dwg_overview_clusters.png` 与 `clusters.json`，确定**平面家具图**与**天花吊顶图**对应的 Cluster 编号（或手动窗口坐标）。

### 第 2 步：提取 0.05mm 极细灰阶底图 + 生成坐标网格图与候选点表
分别提取平面图（`plan`）与天花图（`ceil`）：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --extract "<客户原始.dwg>" --cluster <平面ClusterID> --name plan --out-dir "<项目工作目录>/extracted"

uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --extract "<客户原始.dwg>" --cluster <天花ClusterID> --name ceil --out-dir "<项目工作目录>/extracted"
```
> v3.1 起 `extract_orig_dwg.py` 已原生将每个底图实体绑定至 `_base_ss` 选择集（同时 `cad_engine.py` 具备 `entnext` 双保险，彻底杜绝空底图），并展开 1 层嵌套图块，同时输出 **`plan_candidates.json` / `ceil_candidates.json`**（原图块插入点与圆形灯孔精确毫米坐标）与 **`plan_grid.png` / `ceil_grid.png`**（自带 500/1000mm 标尺，原点 `(0,0)` 为户型中心）。

结合网格图、候选点 JSON 与客户方案 PDF，精确核对并记下：
- BOM 清单（机柜型号、模块排布、4/6/8 键面板数、人在传感器数、开合帘/卷帘电机数、75/55 射灯数、格栅灯数、普通开关吊灯数、吊顶/木作灯带与驱动数）；
- 按需决定的图页范围（有插座图出 `P000–P009`，无插座图出 `P000–P008`，严禁虚构不存在的系统）；
- 每个设备的 plan-relative `(rx, ry)` 毫米坐标与朝向（强电箱/弱电箱/智能机箱**严禁坐标重叠**，墙面并排至少间隔 `>=900mm`；`plan_scale` / `plan_cx` / `plan_cy` 保持 `"auto"` 让引擎自动居中缩放，绝不撞标题栏）。

### 第 3 步：填写 `project_spec.json` 并运行离线自动布线预演 + 五门禁质检
复制 `<REPO_DIR>/examples/project_spec.example.json` 为 `<项目工作目录>/project_spec.json` 填入真实设备坐标，**`routes` 先留空 `{}`**，立即跑离线预演：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 "<REPO_DIR>/engine/scx_project_runner.py" \
  --spec "<项目工作目录>/project_spec.json" --preview-only
```
- 检查终端五门禁输出：**交叉 = 0、线与非目标设备重叠 = 0、端点缝隙 = 0、漏接覆盖缺失 = 0、布局/堆叠/越框问题 = 0**；
- 若出现 Gate 5 报错（如两个电箱重叠或设备贴太近），先修正设备坐标再重试；
- 用读图工具查看 `preview_P003.png` ~ `preview_P006.png` 确认全屋布线清晰美观、无遗漏。

### 第 4 步：AutoCAD 实机批量成图 + 导出带书签合并 A3 PDF
五门禁全零后，执行正式成图（约 60–90 秒，脚本自动锁定原生 `ABC` 英文键盘，免疫豆包/搜狗等中文输入法，自动批准天正不支持对象/外部参照缺失弹窗并忽略 macOS 屏幕共享浮标）：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 -u "<REPO_DIR>/engine/scx_project_runner.py" \
  --spec "<项目工作目录>/project_spec.json"
```
脚本会自动：复制 39 块合一母版 → 构建 0.05mm 极细底图块 → 自动按实测宽度排版 P001 导轨模块 → 写入全部图纸（含 P008 自动定位尺寸） → 保存可编辑 `.dwg` → 批量导出 ISO A3 PDF → 合并带中文书签的 `_全N页.pdf` → 自动调用 `qa_render.py` 生成 180 DPI 全页 + 450 DPI 关键接点放大图。

### 第 5 步：双门禁视觉验收后交付
逐张读图核对 `*_qa/P000_full.png` ~ `P008_full.png` 及 `zoom_P002..P006*.png`：
- 标题栏项目名/图名/图号/日期准确无乱码，户型居中不撞右侧标题栏、不压左侧图例；
- P001 宽模块（如 12 路执行器）自动换行排布在导轨内不重叠不冲出机箱外框；
- P002 系统图无 `(0只)` 空负载圆圈、4/6/8 键面板计数准确、DALI 单根纯黑且主干/支线等宽（`cw=18.0`）、窗帘电机四线齐全；
- P003–P006 灰阶底图纤细（`0.05mm`），DALI/照明电源一对一放射不叠线，KNX 点对点手拉手 `KNX_LINE` 不穿图块，P005 双线真 Offset 不打叉且 **100% 射灯/格栅灯已接入**，P006 天蓝色独立回路+`SCX_LED_START_DOT` 实心圆点清晰，P008 含毫米定位尺寸。

---

## 标准 10 页图纸体系一览（沈晨笑标准版 v3.1）

| 图号 | 图纸名称 | 底图 | 核心标准要点（详见 `references/drawing-rules.md`） |
| :--- | :--- | :--- | :--- |
| **P000** | 封面 | 无 | `SCX_KNX_LOGO` + `SCX_RIGVON_LOGO` + `睿光 全宅智能` + 粗黑条 + 项目名 + 制图/审核/日期/电话 |
| **P001** | KNX模块排布图 | `SCX_CABINET_3ROW` (`21.0839x`) | **按实测物理宽度自动计算 DIN 间距与 1–3 排自动换行**，宽模块绝不重叠或冲出机箱 + 正下方居中红字型号 |
| **P002** | KNX设备系统图 | 无（原理框图） | **自动省略 0 数量负载圆圈，原生支持 4/6/8 键面板统计**；DALI 单根纯黑等宽 `cw=18.0`；右侧合并单绿框；窗帘各接 4 线 |
| **P003** | KNX设备布线图 | 0.05mm 灰阶平面 | 自动居中缩放；DALI 一对一星型放射到 `K1..Kn` 外框；KNX 手拉手 `KNX_LINE`（`lts=1.0`）100% 连通不穿图块；CAT6 错开入机箱 |
| **P004** | 照明电源布线图 | 0.05mm 灰阶平面 | 强电箱按真实嵌墙旋转；`BVR 2*4` 与各路 `BV 2*2.5` 协同避障一对一平行放射到 `K1..Kn`，与非目标设备净距 `>=50mm` |
| **P005** | 灯具布线图 | 0.05mm 灰阶天花 | 仅接 DALI 调光灯具（排除普通吊灯）；橙 `BV2X1.5_LINE`（`lts=1.0`）+ 蓝 `RVVSP2X1_5_LONG`（`lts=0.10`）真 Offset 75mm 双线，零交叉且 **100% 覆盖** |
| **P006** | 吊顶灯带布线图 | 0.05mm 灰阶天花 | 仅吊顶灯带 + 独立开关吊灯；每条独立天蓝色（ACI `140`）回路网格错开入 `K` 外框 + 起端 `SCX_LED_START_DOT`（`r=40mm`）实心圆点 |
| **P007** | 木作灯带布线图 | 0.05mm 灰阶平面 | 红虚线 `LED_LINE` 标出全屋柜体/台盆/踢脚线木作灯带与留线说明 |
| **P008** | 灯具定位图 | 0.09mm 彩色天花 | 展示全屋灯具点位（含吊灯）+ **自动生成灯距/靠墙毫米定位尺寸（ACI `44`）** |
| **P009** | 插座布置图（按需） | 0.05mm 灰阶平面 | 仅原项目含插座布置需求时生成（`SCX_SOCKET_STD` / `SCX_SOCKET_ALT`） |

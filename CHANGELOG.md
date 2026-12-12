# 更新日志（Changelog）

> 本项目遵循 **每次 GitHub 更新必须写明明确更新日期（`YYYY-MM-DD`）** 规范，方便同事与双 Agent（Antigravity / Codex）快速核对当前版本是否为最新。

---

## [v3.0.1] - 2026-12-12

- **补全跨 Agent 防迷路安装、复用与原地更新 SOP（基于豆包桌面端实测反馈）**：
  - 在 `SKILL.md`、分发仓 `README.md`、`AGENTS.md` / `CLAUDE.md` 明确写入：
    1. **先查后装、严禁重复克隆**：检测本机是否已有 `~/rigvon-cad-automation` 或已安装 Skill，已有就直接用，不再乱克隆第二份；
    2. **强制固定永久安装目录 `~/rigvon-cad-automation`**：严禁克隆进 `~/Doubao/chats/...` 或 `/tmp/...` 临时对话目录导致删对话失效；
    3. **明确原地版本更新流程**：给出可一键复制发给 AI 的原地更新提示词与 `cd ~/rigvon-cad-automation && git pull --ff-only && ./setup.sh` 命令；
    4. **终端直跑免卡原生 MCP**：明确告知豆包等无自动 MCP 配置文件的客户端可直接跑 5 步命令行脚本驱动 AutoCAD。

## [v3.0] - 2026-12-12

- **研发库与同事分发库彻底分离**：
  - 私有研发库：`rigvon-cad-automation-Source`（保留完整开发史、调试脚本、单项目脚本、`archive/xuyuehua/` 与一键发布器 `scripts/publish_dist.py`）；
  - 公开分发库：`rigvon-cad-automation`（极简纯净生产包，彻底剥离旧版归档与研发杂项脚本，杜绝新电脑上的 Codex / 豆包 / 其他 Agent 读岔路）。
- **39 块合一零缺陷母版 + 可视化图鉴**：
  - 将全部 15 个自定义沈晨笑风格图块永久烘焙进 `templates/rigvon_scx_standard.dwg`（24 → **39 块开箱即用**）；
  - `templates/scx_native_blocks.json` 补全 39 块 AutoCAD 实测精确局部边界；
  - 新增匿名化 39 图块 + 8 线型高清图鉴 `skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`。
- **通用无硬编码生产引擎（`engine/`）**：
  - `engine/extract_orig_dwg.py`：任意客户装修 `.dwg` 自动视图聚类勘察 + 0.05mm 极细底图提取 + 带 500/1000mm 毫米标尺的 `plan_grid.png` / `ceil_grid.png`；
  - `engine/scx_project_runner.py` + `examples/project_spec.example.json`：配置驱动一键成图引擎，自动按 `compute_block_plan_box()` 精确贴边，强制过三门禁 QA（`0 交叉 / 0 压设备 / 0 端点缝隙`）；
  - `engine/qa_render.py`：180 DPI 全页 + 450 DPI 关键接点自动视觉验收渲染器。
- **跨电脑 & 跨 Agent / 输入法深度加固**：
  - `autocad-mac-mcp/server.py` 根治豆包/搜狗/微信输入法假称 ASCII 导致吞 `(` 的问题（显式切换原生 `com.apple.keylayout.ABC`），改用纯 ASCII `(getenv "HOME")` 触发支持中文用户名，新增 `STARTED` 标记防丢键单次自愈，自动检测 AutoCAD 2024/2025/2026，截图自动压缩至 `<=1920px` 防 5K/6K 屏超限；
  - `setup.sh` 同步 Skill 至 Antigravity / Codex / Universal `~/.agents` / Claude / Cursor，自动写入 `~/.codex/config.toml` 并内置 `--doctor` 体检；
  - `SKILL.md` v3.0 升级为强约束 5 步执行剧本与最高优先级红线。

## [v2.3] - 2026-12-12

- **三门禁自动化几何质检（`scripts/scx_builder.py`）**：
  - 新增 `find_wire_device_overlaps()`：校验全部走线与非终点设备符号外框保持 `45–60mm` 净距，严禁擦边或压过设备；
  - 新增 `find_endpoint_gaps()`：全图 104 处端点偏差 `<= 4mm` 自动核查；
  - 升级 `trim_polyline_endpoints()` 支持非对称四向实测边界 `(left, bottom, right, top)`。
- **实测图块边界 0.00mm 精确贴边（`scripts/build_longxiwan_scx.py`）**：
  - 直接从 AutoCAD 实测全部 16 个设备图块真实局部边界，按 `local_edge × sx / PLAN_S - 1.5mm` 换算裁切框，彻底消除放大 1000x 时的 7–36mm 断点（含 `K` 检修口、8 键面板、强电箱、窗帘电机及 P002 强电箱/漏保/`K`/人在传感器）；
  - 修复 P004 中路橙线压 `K3` 检修口顶边问题（上移至 `Y=+95.0`，净距 `+117mm`）；
  - 优化 P003 智能机箱周边排线，消除 `CAT6` / `DALI` / `KNX` 跨系统交叉。
- **规范与 Skill 同步**：升级 `rigvon-cad-drawing` Skill 与协作规范至 **v2.3**，并新增 GitHub 强制标注更新日期规则（`README.md`、`CHANGELOG.md`、`AGENTS.md`、`COLLABORATION.md`）。

## [v2.2] - 2026-12-12

- **全图零交叉平面扇出**：新增 `find_ortho_crossings()` 自动门禁，重构 P003/P004 机箱出线排序、P005 `K3` 四向分区出线与 P006 14 路独立平行扇出，五项交叉 QA 全部清零。
- **PDF 底图极细线宽（`0.05mm`）**：灰阶平面/天花底图全部实体注入 `(370 . 5)`、`SCX-底图-灰阶` 图层线宽设 `0.05mm`、`LWDEFAULT = 9`，导出 PDF 时底图轻盈锐利、彩色布线层次分明。
- **根治缩放汉字乱码**：恢复 AutoCAD 2026 原生 Apple Metal 渲染（强制 `METALMODE = 1`），禁用易导致中文字形缓存错位的 OpenGL 模式。
- **P002 / P006 断点修复**：P002 全图接点按圆弦公式及真实外框对齐，P006 全部支路传入显式 `end_center=k_center`，根除半空截断。

## [v2.1] - 2026-12-12

- **沉淀人工审核全套红线**：
  - P002：DALI 统一单根纯黑线且主干/下引线等宽（`cw=18.0`），移除无关弱电箱与 iPad，合并右侧绿框，开合帘/卷帘电机均补齐 4 线；
  - P003：4 个 `K1–K4` 一对一平行放射 DALI 干线，26 段点对点手拉手无字密虚线 `KNX_LINE`（`lts=1.0`），不穿图块中心；
  - P004：强电箱按真实嵌墙旋转 90°，4 路 `BV 2*2.5` 独立错开平行放射；
  - P005：排除普通开关吊灯，引入真·几何等距平行偏移 `offset_ortho_polyline()`（75mm 90° 齐平转角无打叉）；
  - P006：新增天蓝色 `ACI 140` 独立回路与起点实心圆点图块 `SCX_LED_START_DOT`（`r=40mm`），纳入餐厅吊灯独立开关回路。
- **AutoCAD 2026 视口守护程序**：新增原生 Apple Silicon 菜单栏守护 `tools/autocad_viewport_guard/`（`AutoCAD视口守护.app` + LaunchAgent），自动修复 macOS 26/27 (Tahoe) 下 AutoCAD 放大/全屏右侧大灰块。

## [v2.0] - 2026-12-11

- **确立「沈晨笑标准版 v2.0」为主标准**，归档早期「徐月华版 v5.1」至 `archive/xuyuehua/`。
- 建成零缺陷空白主母版 `templates/rigvon_scx_standard.dwg`（24 个 1:1 归心图块 + 13 个语义图层）、8 种自定义带文字线型 `templates/rigvon_scx.lin` 及 14 个扩展自定义图块 `scripts/scx_custom_symbols.py`。
- 上线跨机器一键安装脚本 `setup.sh` 及 Antigravity × Codex 双 Agent 协作文档（`AGENTS.md`、`COLLABORATION.md`、`HANDOFF_STATE.md`）。

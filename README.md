# 睿光智能 · CAD 施工对接图自动化

**Mac 版 AutoCAD 2024–2026** · 沈晨笑标准版 v4.0 · 版本日期 2026-12-18 · [文档更新 2026-12-18](CHANGELOG.md)

把装修 DWG 底图和智能家居方案整理成施工对接图。用统一图块标出面板、灯具、窗帘和设备，绘制 KNX、DALI 等线路，检查图面后输出可编辑的 DWG 和带书签的 A3 PDF。

[首次安装](#install) · [日常画图](#draw) · [原地更新](#upgrade) · [图块图鉴](skill/rigvon-cad-drawing/references/scx_symbol_catalog.png) · [更新日志](CHANGELOG.md)

## 开始前准备什么

- **运行环境**　装有完整版 AutoCAD 的 Mac、Python 3.11+、`uv`，以及能在这台 Mac 上操作文件和终端的 AI 助手。
- **项目资料**　准备原始装修 DWG 和已确认的方案 PDF。平层用[平层示例](examples/project_spec.example.json)，别墅和复式按[多楼层示例](examples/villa_spec.example.json)填写 `floors[]`。图纸和客户资料留在授权的工作环境中。
- **出图检查**　按[绘图技能](skill/rigvon-cad-drawing/SKILL.md)提取底图、核对点位和预览布线。先检查线路交叉、压设备、端点、覆盖和版面，再到 AutoCAD 中核对图幅与输出效果，交付前逐页复核。

已有成图，只需按图框拆成 PDF 时，可使用 [CAD 批量转 PDF](https://github.com/appleyancheng-art/cad-to-pdf)（Mac 版 AutoCAD 2026）。

<a id="install"></a>

## 一、首次安装（新电脑只做一次，固定目录防丢失）

> ⚠️ **先确认本机是否已装过**：如果本机已经装过 `rigvon-cad-drawing` Skill（或已存在 `~/rigvon-cad-automation`），**不要重新克隆！** 直接看下方「二、日常画图」或「三、版本更新」。

### 方式 A：直接让 AI 助手（Codex / Antigravity / Claude / 豆包等）首次安装
将下面这段话发给 AI。固定目录可以避免清理临时对话时丢失安装文件。
> 先检查本机是否已有 `~/rigvon-cad-automation` 或已安装的 `rigvon-cad-drawing` Skill；若尚未安装，请将 `https://github.com/appleyancheng-art/rigvon-cad-automation` 克隆到固定永久目录 `~/rigvon-cad-automation`（严禁克隆到 chats 或 /tmp 临时目录），然后进入该目录执行 `./setup.sh` 完成 Skill、自定义线型、`autocad` MCP 配置与 `--doctor` 体检。

### 方式 B：终端 2 行首次安装
```bash
git clone https://github.com/appleyancheng-art/rigvon-cad-automation.git ~/rigvon-cad-automation
cd ~/rigvon-cad-automation && chmod +x setup.sh && ./setup.sh
```

`./setup.sh` 会自动完成：
1. 将 `rigvon-cad-drawing` Skill（含强约束执行剧本、启动自动查新 + 49 块可视化图鉴）同步至本机 Antigravity（`~/.gemini/config/skills/`）、Codex（`~/.codex/skills/`）、通用 Agent / 豆包（`~/.agents/skills/`）、Claude Code 与 Cursor；
2. 校验 `uv` 与 Python 依赖，自动检测本机 AutoCAD 2024/2025/2026 版本；
3. 按母版目录安装 9 种线型，含 P005 的 `RVVP2X0_75_LONG` 支线。安装不会主动激活 AutoCAD。
4. 自动向 `~/.codex/config.toml` 追加 `[mcp_servers.autocad]`（保留 `.rigvon_bak` 备份）并输出 Antigravity MCP 配置片段；
5. 运行 `--doctor` 检查环境和离线示例。项目出图前须单独检查五门禁，复核末端波折和跨系统交叉告警。P008 未评估时不能判定可出图。

若出现 `[ACTION REQUIRED G07]`，安装程序会保留 `acadiso.lin`，继续配置 MCP 并做离线体检，最终返回非零状态。请按第 2 步列出的行号和新旧定义检查旧图依赖，备份后手动迁移冲突项，再执行 `bash setup.sh`。

### 新机首次出图前配置受信任路径

1. 保持 `SECURELOAD>=1`。取得用户确认，确保另一端空闲。在 AutoCAD 新建或打开一张隔离测试图，切到绘图区，关闭对话框。停在开始页时无法设置。
2. 在安装目录执行以下命令。它会取得独占锁，仅添加当前用户的 `~/.acmcp` 直属目录（权限 `0700`，不能是符号链接），按分号去重并读回 `TRUSTEDPATHS`。

```bash
uv run --python ">=3.11" --script autocad-mac-mcp/server.py --setup
```

3. 看到 `[OK] Verified` 后，在 AutoCAD 命令行输入 `TRUSTEDPATHS`，核对当前用户主目录下的 `.acmcp` 仅列一次，按 Esc 退出。若未通过，可在偏好设置的受信任位置手动添加这个目录后复验。遇安全提示先停下检查，勿信任整个项目目录或降低 `SECURELOAD`。

> **安装后的其他注意事项**
> 1. **重启 Codex / Antigravity / Claude Code** 让新安装的 Skill 与 MCP 生效；
> 2. 在 macOS 27+ 的「系统设置 → 隐私与安全性 → 系统与App保护覆盖 → 控制整台Mac和所有App」（macOS 26 及更早版本为「辅助功能」）中勾选你的 AI 客户端与终端；若在 macOS 26/27 下遇到 AutoCAD 拉大/全屏右侧出现灰块，运行 `bash ~/rigvon-cad-automation/tools/autocad_viewport_guard/install.sh` 启用原生视口守护（保持 `METALMODE = 1`）；
> 3. **关于豆包等没有自动配置文件的客户端**：核心 5 步出图脚本（`engine/extract_orig_dwg.py`、`engine/scx_project_runner.py`、`engine/qa_render.py`）通过命令行直接驱动 AutoCAD，**即使没有在豆包界面里手动加原生 MCP，也已经可以直接按 Skill 5 步出图**；如需对话内原生工具，再在客户端「设置 → MCP」里添加即可。

---

<a id="draw"></a>

## 二、日常画图（装过一次就一直直接用，不要重装）

电脑上装过一次后，以后每次画新项目只需把「客户原始装修 `.dwg` + 方案 PDF」发给 AI，并说：
> 请直接使用本机已安装的 `rigvon-cad-drawing` Skill（不要重新克隆仓库），严格按 5 步命令行流程、自动布线与五门禁质检帮我生成沈晨笑标准版施工图和合并 A3 PDF。

---

### 多楼层与交付核对

- 生产母版提供 49 个图块、9 种线型。另有 8 款运行时扩展块。别墅支持 4 排与多机柜分页，全宅系统图汇总各层负载，按层核对省略的空页。
- 先确认 AutoCAD 空闲并持有独占锁。按层核对窗口和底图前缀，用 `--extract "<原图.dwg>" --extract-batch "<windows.json>" --out-dir "<工作目录>"` 批量提取。仅 `ceil` 可按工程设置启用 `keep_orig_lights`，平面 `plan` 和灯带天花 `ceil_led` 均使用无灯底图。
- 正式出图前执行 `--preview-only`，确认五门禁、P008 严格复算和底图校验通过。核对 `previews.json` 中 `certificate_status` 为 `signed`，且根质检目录有匹配的 `preview.sha256`。诊断图仅供排查。
- 局部选页、`--force` 或 `--no-pdf` 仅生成独立草稿。正式交付须整套通过实机 Gate 6，逐页核验 DWG 和 A3 PDF。

<a id="upgrade"></a>

## 三、版本更新（在已安装的目录操作）

先核对[更新日志](CHANGELOG.md)中的版本与变更范围。仅文档更新无需重装。需要同步绘图技能、母版与脚本时，在原目录选择一种方式更新。

### 方式 A：直接让 AI 助手帮你在原地更新
> 请不要重新克隆仓库。先查找本机已安装的 `rigvon-cad-automation` 目录（默认 `~/rigvon-cad-automation`，或查看已装 `rigvon-cad-drawing/SKILL.md` 中的仓库路径），进入该目录执行 `git pull --ff-only && ./setup.sh`，跑完 `--doctor` 体检后向我汇报当前最新的版本号与更新日期。

### 方式 B：终端 1 行原地更新
```bash
cd ~/rigvon-cad-automation && git pull --ff-only && ./setup.sh
```
> 注：更新后如果 `CHANGELOG.md` 提示 `autocad-mac-mcp` 或 Skill 有变更，重启一次 AI 客户端即可生效。已使用研发环境的电脑，请在原研发目录内同步，避免覆盖现有配置。

---

## 目录与工具

- `skill/rigvon-cad-drawing/`：强约束绘图 Skill（[SKILL.md](skill/rigvon-cad-drawing/SKILL.md)、[drawing-rules.md](skill/rigvon-cad-drawing/references/drawing-rules.md) 与 [49 块图鉴](skill/rigvon-cad-drawing/references/scx_symbol_catalog.png)）
- `templates/`：**49 块合一空白母版** `rigvon_scx_standard.dwg`、自定义线型 `rigvon_scx.lin`、49 块实测精确尺寸目录 `scx_native_blocks.json`
- `engine/`：通用生产模块：
  - `extract_orig_dwg.py`：任意客户装修 `.dwg` 自动视图聚类勘察 + 0.05mm 极细底图提取（含 `--extract-batch` 别墅多楼层批量提取、`_base_ss` 绑定与嵌套块展开）+ 500/1000mm 坐标网格图 + 矢量候选点表 `<name>_candidates.json`
  - `scx_auto_router.py`：正交布线器（50 射灯 0.12s 自动求解 P003 KNX/DALI、P004 电源、P005 双线蛇形、P006 独立回路）
  - `scx_project_runner.py` & `scx_villa.py`：平层与多楼层别墅一键成图引擎（自动分流 `floors[]`、2D 矩阵排布、4 排 Q-96 机柜与多机柜分页、全宅汇总系统图、每层独立五门禁与原生 P008 标注）
  - `scx_builder.py` & `cad_engine.py`：沈晨笑标准版画图与几何避障核心库（含 `entnext` 空底图双保险）
  - `qa_render.py`：180 DPI 全页 + 450 DPI 关键接点视觉验收渲染器
- `examples/`：[project_spec.example.json](examples/project_spec.example.json)（平层标准配置模板）与 [villa_spec.example.json](examples/villa_spec.example.json)（多楼层别墅配置模板，详见 [v4.0 别墅架构说明](docs/villa-v4-architecture.md)）
- `autocad-mac-mcp/`：深度加固的 Mac AutoCAD MCP 服务（强制原生 `ABC` 键盘免疫豆包/搜狗输入法、中文用户名支持、忽略 macOS 屏幕共享浮标防误超时、自动批准天正/外部参照缺失弹窗、自动检测 AutoCAD 2024–2026、5K/6K 屏幕截图防超限）
- `tools/autocad_viewport_guard/`：macOS 26/27 原生菜单栏视口守护程序（`AutoCAD视口守护.app`）

## 最近更新记录（按更新日期）

<details>
<summary>展开版本、日期与技术变更</summary>

| 更新日期 | 版本 | 主要更新内容 |
| :--- | :---: | :--- |
| **`2026-12-18`** | **`v4.0`** | 多楼层独栋别墅与平层统一引擎正式版：新增多楼层 2D 矩阵引擎、8 款运行时别墅扩展图块（49 块/9 线型生产母版零变动）、批量多楼层原图提取、DT6/DT8/RGBW 协议自动定芯、面板 0mm 默认贴墙与三档支撑校验、局部草稿隔离、Mac AutoCAD 2026 实机打印稳态与 DBMOD=16 关图加固，999 项离线回归与平层 10 页/六层 43 页实机端到端全通过 |
| **2026-12-16** | **v3.4** | 49 块 9 线型生产母版切换、100+ 项整改与 723 项全量回归测试正式发布（平层主线基线）。 |
| **2026-12-15** | **v3.3.4** | **P008 原生可编辑 `睿光标注`（洋红 ACI `220` + `DIMFXLON=1` 短延伸线 + 闭合全墙到墙/吊顶内框双轴链）+ 1:1 防放大比例守护 + MCP 进程误判修复**：吸收人工校正版 P008 标准，全面改用原生 `_.DIMLINEAR`/`_.DIMTEDIT`（样式 `睿光标注`、ACI `220`、固定 `120mm` 短延伸线、`_ArchTick`、`165mm` 大号清晰字高）替代散装 `LINE+MTEXT`；每间房横纵主链双向闭合「墙→灯→灯→对墙」，回字形吊顶居中灯自动对齐吊顶内框，`<450mm` 自动错开防粘连；`_compute_auto_fit` 锁死 `plan_scale<=1.0` 且写入 `DIMLFAC=1/plan_scale` 根治原生 `DLI` 数值偏大；修复 `server.py` 将 `AutoCAD视口守护.app` 误判为 AutoCAD 本体的 Bug |
| **2026-12-14** | **v3.3.3** | **P008 全灯具 100% X/Y 完整定位标尺 + 成品统一命名 `（项目名称）KNX智能施工图` + 动态块隐藏图元过滤（根治底图家具重影）+ P003 跨系统交叉检测**：`scx_project_runner.py` 全面升级 `compute_p008_complete_dims()`（真实结构墙 + `plan∩ceil` 双线隔墙、门洞桥接、2D 避障零压字，确保 100% 全部灯具具备墙到灯与灯间距 X/Y 双轴定位）；成品文件统一命名 `<项目名称>KNX智能施工图.dwg/.pdf`；`extract_orig_dwg.py` 自动过滤动态块 `DXF 60=1` 隐藏图元消除床具重影；门禁 1 新增 `P003_CROSS_SYS` 跨系统交叉检测 |
| **2026-12-14** | **v3.3.2** | **AI 自绘新图块自动入库回传云端 + 49 块母版（新增惠风 K19 & Thinka）+ RGBW 五芯线 + 独立 220V 预留强电 + 高亮 CAT6 与平行间距加固**：新增 `SCX_MOD_HUIFENG_K19`（惠风 K19 空调模块）与 `SCX_MOD_THINKA`（Thinka HomeKit 网关）升级至 49 块母版与 5×10 图鉴，并确立「AI 自绘新图块自动烘焙并同步云端」团队共享闭环；P006 新增 RGBW 彩光洋红五芯线（`RVV 5*1.0`）；新增 `aux_220v_devices` 支持 iPad/HomePod 独立 220V 强电预留（P003 不挂 KNX、P004 强电箱直供）；P002 支持动态 5–7 模块系统图；P003 CAT6 改高亮青色 `ACI 4` 并加大平行干线间距防重合 |
| **2026-12-13** | **v3.3.1** | **启动自动核对云端版本更新 + 47 块母版升级 + 窗帘贴墙角 & 直线灯带端点硬吸附 + 外来 DWG 弹窗放行**：`setup.sh --check-update` 每次画图前自动对比云端 GitHub 版本，有新版自动原地拉取并同步 Skill；新增 `ABB DG/S 2.64.1.1`、`HDL M/GWASC.1`、`中虹 KNX VRF` 三款导轨模块升级至 47 块母版与 5×9 图鉴；确立窗帘电机贴窗帘盒左/右端墙角规范；直线灯带自动强制物理端头（`p1`/`p2`）接线且三芯线防共线压红线；MCP 补全 Mac AutoCAD 顶层「打开 - 外来 DWG 文件」弹窗自动审批，优化 P002 双通道 DALI 与 P009 网线标注 |
| **2026-12-13** | **v3.3** | **全套 1/2/3/4/6/8 键正方形 KNX 面板重绘 + 面板 0.0 mm 贴墙吸附 + 缺省图标先询问后自绘协议**：按 86 型金属边框产品风格统一重绘 `SCX_KNX_PANEL_1/2/3/4/6/8`（全系 `120×120` 正方形）并升级 44 块母版与图鉴；P002/P003 图例与布点全系支持 1–8 键；`extract_orig_dwg.py` 导出 `wall_segments` + `scx_project_runner.py` 新增 `_snap_panels_to_walls()` 实现面板 0.0 mm 紧贴室内墙面防浮空防骑墙；Skill 写入高阶模型缺省图标「先询问、后按风格矢量自绘」规范 |
| **2026-12-13** | **v3.2** | **全量落地 60 射灯外测 15 项升级（#01–#15）**：`cad_engine.py` 多行 staged `.lsp` 写盘（1000+ 图元 3s 告别 120s 超时）；`orig_center` 自动从 `meta_json` 回退 + 实机 **Gate 6（`EXTMIN/EXTMAX`）** 杜绝底图漂移；非均匀精确端口网格 + 末端波折拉直（优化目标）+ 方位角单调星型扇出 + 短回路优先多侧溢出 + 拦截单线 180° 自重叠；P007 补齐 `K` 检修口与天蓝回路；P008 改灰阶底图防撞黄并支持防跨墙标注；P002 省略 `4键面板×0`；`extract_orig_dwg.py` 新增 `--crop-walls`/`--exclude-layers` 与 `IMAGE/OLE2FRAME` 捕获；新增 **`--keep-orig-icons` 保留原图图标模式**、**P009 全屋网络与监控弱电布线专页**、`--no-pdf` 与 `setup.sh` 自动刷新旧 MCP 路径 |
| **2026-12-13** | **v3.1** | **全面吸收外部两台 Mac（Codex + 豆包）实战复盘**：新增正交布线器 `engine/scx_auto_router.py`（50 射灯 0.12s 自动出图）；升级为五门禁硬质检；修复 `extract_orig_dwg.py` 空底图；P001 真实宽度自动 1–3 排换行；P003–P008 自动居中缩放；MCP 忽略屏幕共享浮标并自动批准天正/外部参照弹窗；全命令强制 `--python ">=3.11"` |
| **2026-12-12** | **v3.0.1** | 补全跨 Agent 防重复克隆、强制永久目录 `~/rigvon-cad-automation`、一键原地更新（`git pull --ff-only && ./setup.sh`）及豆包终端直跑免卡原生 MCP 指引 |
| **2026-12-12** | **v3.0** | **分发版与研发环境分开维护**；39 块合一零缺陷母版开箱即用 + 39 块可视化图鉴；新增通用客户原图提取器 `extract_orig_dwg.py`（带 500/1000mm 坐标网格图）与配置驱动出图器 `scx_project_runner.py`；MCP 根治豆包/搜狗等中文输入法吞字符与中文用户名兼容问题；`setup.sh` 支持跨 Agent 一键安装、自动写入 Codex MCP 与 `--doctor` 体检 |
| **2026-12-12** | **v2.3** | 新增线与非目标设备避障门禁（`find_wire_device_overlaps`）与端点贴合门禁（`find_endpoint_gaps`）；实测全部图块真实边界实现 0.00mm 贴边；修复 P004 橙线压 `K3` 顶边并消除 P003 机箱周边跨系统交叉 |
| **2026-12-12** | **v2.2** | 新增零交叉门禁（`find_ortho_crossings`）；灰阶底图注入 `0.05mm` 极细 PDF 线宽；强制 `METALMODE = 1` 根治缩放汉字乱码 |
| **2026-12-12** | **v2.1** | 沉淀多轮人工审核红线（P002 DALI 单黑等宽 `cw=18.0`、P003 独立星型+无字密虚线、P005 真 Offset 平行双线、P006 天蓝独立回路+`SCX_LED_START_DOT`）；新增 `AutoCAD视口守护.app` |

</details>

# 睿光智能 CAD 施工对接图自动化使用说明（沈晨笑标准版 v4.0）

> **工作区与协作**：支持 **Antigravity + Codex** 双 Agent 协同开发与出图，先读 [使用约定](../AGENTS.md) 和 [当前绘图流程](../skill/rigvon-cad-drawing/SKILL.md)。已有安装请在原目录运行 `bash setup.sh --check-update`，无需重新克隆。

## 一、环境与双端 MCP 配置

- **运行环境**：macOS（Apple Silicon / Intel）、完整版 AutoCAD for Mac 2024+（实测 AutoCAD 2026 简体中文）、Python 3.11+、`uv`、`pymupdf`、`pillow`
- **一键安装**：克隆仓库后执行 `./setup.sh`，同步双端 Skill 与母版现用的 9 种线型，校验并更新 MCP 受管字段。安装不会自动激活 AutoCAD。`TRUSTEDPATHS` 须在单独确认空闲、取得独占锁后配置。
- **Antigravity MCP 配置**（`~/.gemini/config/mcp_config.json`）：指向 `<REPO_DIR>/autocad-mac-mcp/server.py`，环境变量 `ACMCP_BUNDLE_ID=com.autodesk.AutoCAD2026`。
- **Codex MCP 配置**（`~/.codex/config.toml`）：按 [MCP 示例](../mcp_config.example.json) 将同一命令和参数写入 TOML，`<REPO_DIR>` 替换为实际安装目录，`uv run` 指定 `--python ">=3.11"`（或由 Codex 负责代码/算法/脚本生成、Antigravity 负责 AutoCAD 实机出图与视觉验收）。
- **系统权限要求**：需在系统隐私设置中授予 AI 客户端及终端权限——macOS 26 及以下为「系统设置 → 隐私与安全性 → 辅助功能」；macOS 27+ 中文系统为「系统设置 → 隐私与安全性 → 系统与App保护覆盖 → 控制整台Mac和所有App」。

## 二、日常使用方式

### 1. 新项目一键成图流程
将新客户的 **Keynote 方案 PDF + 装修公司原始 CAD（`.dwg`）** 放入 `samples/`，然后告诉 Antigravity 或 Codex：
> 「按沈晨笑标准版，根据 `samples/XX方案.pdf` 和 `samples/XX原始图.dwg` 生成全套 KNX 施工对接图与合并 A3 PDF。」

正式操作 AutoCAD 前需确认另一端空闲并取得独占锁。新机须核对 `~/.acmcp` 直属目录已受信任，临时脚本只从该目录加载，不降低 `SECURELOAD`。旧缓存若缺少完整校验记录，先在新目录从原 DWG 重提。旧 TSV 可配合 `--tsv` 在单独目录离线复核。要出图的页必须有相应灰阶底图，不能用平面补天花。

首次使用新版先备份已有交付，选择独立输出目录。正式交付前用同一份配置和日期完成 `--preview-only`，按 `previews.json` 核对本次生成的各页。重新提取原图或改动设备和连线后需再次预演。试画单页、强制调试和仅存 DWG 均输出到草稿目录。同名文件归属不明或上次切换中断时，请保留现状并核对历史备份。第 1、2 版缓存须在授权后按第 3 版重新提取。

预演会分别报告硬检查、跨系统交叉、末端波折及 P008 状态。缺墙演示的 `NOT_EVALUATED` 和局部页的 `SKIP` 都不能用作整套施工图验收依据。出现 `F04 DIAGNOSTIC ONLY` 或没有 `preview.sha256` 时，即使五门禁清零也无法正式出图。正式出图前要核对所有提示，实机成图后再验范围与 PDF。

标准流程如下。
1. **方案 BOM 与点位解析**：提取电箱模块、面板（1 / 2 / 3 / 4 / 6 / 8 键）、人在传感器、电动窗帘（开合帘 / 卷帘）、iPad、射灯（75 / 55）、格栅灯、高/中/低/木作灯带及线材规格。
2. **原始底图提取与灰阶降噪**：从装修原始 DWG 提取平面图与天花图（保留真实空调风口与土建外尺寸），压为沈晨笑灰阶（ACI 8 / 252）；按需保留精装天花层次用于 `P008 灯具定位图`。
3. **按配置分页**　平层为 P000–P002 封面/模块排布/系统图 + P003–P008（设备/电源/调光照明/吊顶灯带/木作灯带/灯具定位）+ 按需 P009/P010 网络与插座；**多楼层别墅（v4.0）**在配置中提供 `floors: [...]` 后自动启用多层引擎，支持 4 排 96 位大箱（Matech Q-96）或多机柜、全宅多层汇总系统图（P002）、二维矩阵或单排排布、按层自动跳过空系统页、全楼层统一五门禁与原生 `睿光标注` P008，详见 [多楼层别墅架构设计](villa-v4-architecture.md) 与 [脱敏示例](../examples/villa_spec.example.json)。P003 主线为 RVVSP 2*1.5，P005 支线按 RVVP 2*0.75 复核，实体与图例使用 `RVVP2X0_75_LONG`。
4. **交付与质检**　导出带目录书签的 ISO A3 合订本，按本次清单检查全页图与 360–450 DPI 关键节点特写。旧质检页移至 `.scx-previous`，与当前页分开核对。需要回溯时保留该目录。

### 2. 如何修改已生成的图纸
- 所有生成的 `.dwg` 均为**全矢量原生 AutoCAD 文件**（1:1 归心图块、`LWPOLYLINE`、`LINE`、`DIMENSION`、`MTEXT`、9 种可编辑线型），可直接在 AutoCAD 2026 中编辑。
- 缺失设备符号时，按 [自定义图块模块](../engine/scx_custom_symbols.py) 扩展新矢量图块，避免手绘散线。

### 3. 打印样式与自定义线型
- 默认调用 `DWG To PDF.pc3` + `ISO A3 (420.00 x 297.00 MM)` + `acad.ctb` 横向满幅居中导出。
- 母版预装 9 种线型。P003 主线使用 `RVVSP2X1_5_LONG`，P005 支线使用 `RVVP2X0_75_LONG`。若提示托管区外有同名线型，先备份并按提示核对旧定义，迁移后重跑 `bash setup.sh`。

## 三、关键防错与注意事项

1. **单 Agent 串行操作 AutoCAD**：Antigravity 与 Codex 严禁同时驱动 AutoCAD 2026，操作前确认 `~/.acmcp/agent.lock` 空闲，由当前任务持锁。仅关本次创建且确认已保存的工作副本。
2. **唯一工作文件名**：不要同时在 AutoCAD 中打开两个同名 `.dwg` 标签页。
3. **字体与线型铁律**：`Standard` 与 `cable_text` 必须映射为 `Arial Unicode MS` 并清空大字体，线型名禁用通配符 `*`（统一用 `X` 代替，线上显示文字保留 `*`）。

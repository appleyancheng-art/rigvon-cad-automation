# 睿光智能 CAD 施工对接图自动化使用说明（沈晨笑标准版 v2.0）

> **工作区与协作**：支持 **Antigravity + Codex** 双 Agent 协同开发与出图，协作协议见根目录 `AGENTS.md`、`COLLABORATION.md`、`HANDOFF_STATE.md`。

## 一、环境与双端 MCP 配置

- **运行环境**：macOS（Apple Silicon / Intel）、完整版 AutoCAD for Mac 2024+（实测 AutoCAD 2026 简体中文）、Python 3.11+、`uv`、`pymupdf`、`pillow`
- **一键安装**：克隆仓库后执行 `./setup.sh`，自动同步双端 Skill、8 种自定义线型并输出适配本机路径的 MCP 配置片段。
- **Antigravity MCP 配置**（`~/.gemini/config/mcp_config.json`）：指向 `<REPO_DIR>/autocad-mac-mcp/server.py`，环境变量 `ACMCP_BUNDLE_ID=com.autodesk.AutoCAD2026`。
- **Codex MCP 配置**（`~/.codex/config.toml`）：可按 `COLLABORATION.md` 中的 TOML 片段挂载同一 `server.py`（或由 Codex 负责代码/算法/脚本生成、Antigravity 负责 AutoCAD 实机出图与视觉验收）。
- **系统权限要求**：需在「系统设置 → 隐私与安全性 → 辅助功能」中授予 AI 客户端及终端权限。

## 二、日常使用方式

### 1. 新项目一键成图流程
将新客户的 **Keynote 方案 PDF + 装修公司原始 CAD（`.dwg`）** 放入 `samples/`，然后告诉 Antigravity 或 Codex：
> 「按沈晨笑标准版，根据 `samples/XX方案.pdf` 和 `samples/XX原始图.dwg` 生成全套 KNX 施工对接图与合并 A3 PDF。」

标准流水线自动完成：
1. **方案 BOM 与点位解析**：提取电箱模块、面板（4 键 / 8 键）、人在传感器、电动窗帘（开合帘 / 卷帘）、iPad、射灯（75 / 55）、格栅灯、高/中/低/木作灯带及线材规格。
2. **原始底图提取与灰阶降噪**：从装修原始 DWG 提取平面图与天花图（保留真实空调风口与土建外尺寸），压为沈晨笑灰阶（ACI 8 / 252）；按需保留精装天花层次用于 `P008 灯具定位图`。
3. **沈晨笑标准版分页自动出图**：`P000 封面` + `P001 KNX模块排布图（1:1 DIN 实尺）` + `P002 KNX设备系统图` + `P003 KNX设备布线图（EIB / RVVSP2*1.5 / CAT6）` + `P004 照明电源布线图（BVR2*4 / BV2*2.5）` + `P005 灯具布线图（BV2*1.5 + RVVSP2*1.5 平行正交双线）` + `P006 吊顶灯带布线图（LED + 回路线）` + `P007 木作灯带布线图（LED）` + `P008 灯具定位图（毫米尺寸标注）` +（若原图有插座图）`P009 插座布置图`。
4. **双门禁视觉质检**：导出带中文目录书签的合并 ISO A3 PDF，并渲染全页图 + 400 DPI 关键节点特写逐项核验。

### 2. 如何修改已生成的图纸
- 所有生成的 `.dwg` 均为**全矢量原生 AutoCAD 文件**（1:1 归心图块、`LWPOLYLINE`、`LINE`、`DIMENSION`、`MTEXT`、8 种可编辑带文字线型），可直接在 AutoCAD 2026 中编辑。
- 缺失设备符号时，按 `scripts/scx_custom_symbols.py` 扩展新矢量图块，避免手绘散线。

### 3. 打印样式与自定义线型
- 默认调用 `DWG To PDF.pc3` + `ISO A3 (420.00 x 297.00 MM)` + `acad.ctb` 横向满幅居中导出。
- 8 种自定义带文字线型维护在 `templates/rigvon_scx.lin`，执行 `uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf python3 scripts/load_scx_linetypes.py` 即可一键重载至母版与本机 `acadiso.lin`（自动备份至 `acadiso.lin.rigvon_bak`）。

## 三、关键防错与注意事项

1. **单 Agent 串行操作 AutoCAD**：Antigravity 与 Codex 严禁同时驱动 AutoCAD 2026，操作前必须遵守 `COLLABORATION.md` 中的独占锁与关图约定。
2. **唯一工作文件名**：不要同时在 AutoCAD 中打开两个同名 `.dwg` 标签页。
3. **字体与线型铁律**：`Standard` 与 `cable_text` 必须映射为 `Arial Unicode MS` 并清空大字体，线型名禁用通配符 `*`（统一用 `X` 代替，线上显示文字保留 `*`）。

# 睿光智能 CAD 施工对接图自动化使用说明

## 一、环境与 MCP 配置

- **运行环境**：macOS（Apple Silicon `arm64`）、完整版 AutoCAD 2026 for Mac（简体中文）、Python 3.13、`uv`、`ezdxf 1.4.3`
- **Antigravity MCP 配置**：已配置于 `~/.gemini/config/mcp_config.json`（保留原有 `rigvon-crm`、`cua-driver`、`libtv`），新增 `autocad` 服务：
  - 启动脚本：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/autocad-mac-mcp/server.py`
  - 环境变量：`ACMCP_BUNDLE_ID=com.autodesk.AutoCAD2026`
- **系统权限要求**：需在「系统设置 → 隐私与安全性 → 辅助功能」中允许 `Antigravity`（已完成授权）。

## 二、日常使用方式

### 1. 如何向 Antigravity 提新需求
由于已安装全局 Skill `rigvon-cad-drawing`，您在任意新对话中只需直接发来 **Keynote 方案 PDF + 原始建筑 CAD（`.dwg`）**，例如：
> 「按睿光智能 CAD 规范，根据这份方案 PDF 和原始户型图，帮我生成《XX项目》整套 KNX 智能家居施工对接图。」

脚本引擎会自动完成：
1. **外框尺寸线仿射校准**：自动识别方案 PDF 与原始 CAD 的外框总尺寸（如 `14810 × 12170`），亚毫米级精确提取全部射灯、格栅灯、高/中/低/木作灯带、智能面板、存在传感器及开合帘/卷帘坐标。
2. **底图清洗与分层**：自动去除凌乱活动家具，保留建筑墙体、吊顶虚线与外框尺寸，全部压暗为纯 ACI `250` 灰。
3. **全套分页自动出图**：封面 + `P001 平面布置图` + `P002 灯具布置图（优化）` + `P003 灯具尺寸图（原生 DIMLINEAR 自动标注）` + `P004 220V 零火线` + `P005 DALI 规划图` + `P006 灯带连线图（紫色弧线）` + `P007 开关连线规划图（正交 EIB 绿线）` + `P008 KNX 系统图` + `P009 施工规范`，并一次性批量导出全套 ISO A3 PDF 进行逐页视觉质检。

### 2. 如何修改已生成的图纸
- 所有生成的 `.dwg` 均为**全矢量标准 AutoCAD 文件**（真实图块、`LINE`、`SPLINE`、`DIMENSION`、`MTEXT`、分层分色），直接在 AutoCAD 2026 中即可任意选中、移动、编辑文字和改线。
- 也可以直接让 Antigravity 通过 `autocad_lisp` / `autocad_modify` 对打开的图纸进行批量改层、改字或加回路。

### 3. 如何导出打印 PDF
- 脚本默认调用 `DWG To PDF.pc3` + `ISO A3 (420.00 x 297.00 MM)` 横向满幅居中打印，当前使用 `acad.ctb`（保留彩色线色）。
- 如需切换为您的公司专用打印样式，将 `睿光智能.ctb` 放入：
  `~/Library/Application Support/Autodesk/AutoCAD 2026/R25.1/roaming/@zh_CN@/Plotters/Plot Styles/`
  并在导出参数中指定 `ctb="睿光智能.ctb"` 即可。

## 三、已知限制与注意事项

1. **串行执行与输入独占**：AutoCAD 自动化期间会临时激活 AutoCAD 窗口并切换输入法至 `ABC` 发送命令，请避免在脚本运行期间手动在 AutoCAD 中敲键盘。
2. **唯一工作文件名**：不要同时在 AutoCAD 中打开两个同名 `.dwg` 标签页，否则窗口切换会无法唯一定位。
3. **带属性（`ATTRIB`）图块**：当前空白模板中的常用图块（如 `智能面板`）多为无属性纯图形块；若未来新增带属性块，需使用 `_.INSERT` 命令或补全 `ATTRIB + SEQEND` 插入。
4. **字体与打印样式**：本机暂未找到 `睿光智能.ctb` 与部分天正建筑字体（`tj-roma0.shx`），PDF 导出暂用 `acad.ctb`，中文标题采用 `Arial Unicode MS` / `Heiti SC`（实测显示完整清晰）。

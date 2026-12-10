---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范在 Mac 版 AutoCAD 2026 中自动生成可编辑 CAD 施工对接图（DWG + A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/施工对接图、使用睿光 CAD 模板出图、批量生成原理图或平面连线图时使用。
---

# 睿光智能 CAD 施工对接图 Skill

本 Skill 将「睿光智能」的绘图规则与底层 AutoCAD for Mac 执行引擎分离维护，支持在标准空白模板上生成**全矢量、可继续编辑、可正确打印**的 DWG 与 PDF 图纸。

## 关键资产位置

- **空白标准模板**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/rigvon_template.dwg`
- **绘图规范细则**：[drawing-rules.md](references/drawing-rules.md)
- **执行引擎脚本**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/cad_engine.py`
- **AutoCAD Mac MCP 服务**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/autocad-mac-mcp/server.py`

## 标准工作流程

1. **读取需求与解析输入源**
   - 输入通常由两部分组成：① **Keynote 方案（或导出 PDF）**（提供灯光优化点位、开关/传感器/窗帘/AP 点位、场景逻辑与设备 BOM 清单）；② **项目原始 CAD 图纸**（提供建筑平面与顶面底图）。
   - 从原始 CAD 中挑选所需的平面图、顶面图清洗并入 `RIGVON-底图-平面/顶面（250）` 图层（统一压暗为 250 号灰背景）；若方案对灯光做了优化，顶面图需同步按优化点位调整。
   - **工程变通原则**：`drawing-rules.md` 只是基础参照，实际项目（平层/复式/别墅、设备增减、现场交底变更）必有差异。出图时必须结合具体项目的原始 CAD 结构与方案逻辑灵活变通（如按实际系统增减图纸页数、调整电箱分箱与线材分组、识别非标准图块或符号），不能死板机械套用；遇到关键工程参数缺失或冲突时主动提出确认。
2. **准备模板副本（严禁修改原模板）**
   - 复制 `rigvon_template.dwg` 为新项目唯一英文临时文件名（如 `work_<timestamp>.dwg`），使用 `cad_engine.open_blank_canvas()` 打开并确认模型空间已清空。
3. **绘制与编号**
   - 插入图框（`新图框` 放 `0` 层、`说明` 与页码/图名放 `RIGVON-图框-睿光智能（250）` 层）。
   - 按 `drawing-rules.md` 规范选择对应 `RIGVON-*` 图层插入设备图块、绘制正交线/样条线（`SPLINE`）、写入中文 `MTEXT` 说明与 `DIMENSION` 标注（使用 `睿光标注` 样式）。
4. **图纸自检**
   - 检查图层颜色、字体、设备/回路数量是否与输入清单一致，排查漏标、重号、文字重叠。
5. **保存与导出 PDF**
   - 调用 `_.QSAVE` 保存工作副本，按图框窗口导出 `ISO A3` PDF，关闭并重命名拷贝为中文交付文件名（`<项目名>_<图名>.dwg/.pdf`）。

## Mac 版 AutoCAD 2026 必守防错规则（实测血泪总结）

1. **必须设置 `(setvar "CECOLOR" "BYLAYER")`**，且所有新实体未指定颜色时显式设为 `256`（ByLayer），防止原图 `CECOLOR=BYBLOCK` 导致 EIB 绿线等变成白色。
2. **禁止直接对中文路径调用 `SAVEAS`**，应先用英文路径 `QSAVE` 保存，再由 Python `shutil.copy2` 复制/重命名为中文交付文件；且操作前确保工作文件名在 AutoCAD 窗口中唯一，不与已打开标签重名。
3. **AutoLISP 文件编码**：中文版 AutoCAD for Mac 读取 `.lsp` 使用 `GB18030`，`server.py` 已内置 `GB18030` 写入与 `UTF-8/GB18030` 自动解码。
4. **长 `MTEXT`（>250 字符）**：在 DXF 中会被拆为多个 `3` 组码 + 末尾 `1` 组码，读取或序列化时必须保留全部 `3` 组码，不可只读 `assoc 1`。
5. **禁止使用 `ZOOM _E`**：原图部分图块原点远在 `x=5.7e7`，应使用精确图框窗口 `ZOOM _W`。
6. **禁止调用 `(setvar "FILEDIA" 0)`**：Mac AutoCAD 2026 会拒绝该变量设置；LISP `(command ...)` 本身不弹文件框。
7. **串行执行与输入法防护**：`autocad-mac-mcp` 依赖键盘事件，必须串行调用；`_send_keys` 已自动切至 `ABC` 输入法并拉起 AutoCAD 前台。

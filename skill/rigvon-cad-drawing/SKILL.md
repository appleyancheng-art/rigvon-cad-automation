---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范在 Mac 版 AutoCAD 2026 中自动生成可编辑 CAD 施工对接图（DWG + A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/施工对接图、使用睿光 CAD 模板出图、批量生成原理图或平面连线图时使用。
---

# 睿光智能 CAD 施工对接图 Skill

本 Skill 将「睿光智能」的绘图规则与底层 AutoCAD for Mac 执行引擎分离维护，支持从 **Keynote 方案 PDF + 原始建筑 CAD（`.dwg`）** 在标准空白模板上生成**全矢量、可继续编辑、可正确打印**的整套 DWG 与 ISO A3 PDF 施工对接图。

## 关键资产位置

- **空白标准模板**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/rigvon_template.dwg`
- **标准 KNX 系统图矢量母版**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/knx_system_diagram_tpl.lsp`
- **绘图规范细则**：[drawing-rules.md](references/drawing-rules.md)
- **核心算法引擎（PDF 仿射校准、避墙自动标注、正交/弧线布线）**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/rigvon_layout_engine.py`
- **AutoCAD 执行与批量出图引擎**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/cad_engine.py`
- **AutoCAD Mac MCP 服务**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/autocad-mac-mcp/server.py`

## 标准工作流程

1. **解析方案 PDF 与原始 CAD 校准（禁止估算坐标）**
   - 从 Keynote 方案 PDF 提取 BOM 清单（机柜/电源/DALI 模块/网关/面板/传感器/开合帘/卷帘/射灯/灯带/线材），并与各点位页矢量图元交叉校验数量。
   - **外框尺寸线亚毫米级仿射映射**：分别识别方案 PDF 灯光页与设备页的外框总尺寸线（如 `14810 × 12170`），以及原始 CAD 中对应外框 `DIMENSION` 锚点，精确映射所有射灯、格栅灯、灯带（闭合灯槽矩形 vs 严格水平/垂直中心线）、面板、传感器与窗帘坐标。
   - **底图清洗与分层分工**：
     - `P001 平面布置图`：保留建筑墙体、门窗、固定柜体与外框标注，移除凌乱活动家具，整体压暗为纯 ACI `250` 灰，叠加房间名称标注。
     - `P002–P007` 技术施工页：统一使用**无活动家具、无标高杂字的纯净顶面底图**（纯 ACI `250` 灰 + 保留全部外框尺寸标注）。
   - **工程变通原则**：`drawing-rules.md` 是基线规范，实际项目（平层/复式/别墅、系统增减、现场交底变更）需灵活增删页码与回路，遇到关键工程参数缺失或冲突时主动确认。

2. **准备模板副本与标准 `(0,0)` 图块（严禁修改原模板）**
   - 复制 `rigvon_template.dwg` 为唯一英文工作文件名（如 `lxw_v3_work.dwg`），通过 `RigvonCadSession.open_blank_canvas()` 清空模型空间、自动定义 `DASHED` 线型与 `(0,0)` 归心的 7 个标准图例同款图块（`RV_SPOT_55`、`RV_SPOT_75`、`RV_GRILLE`、`RV_PANEL`、`RV_SENSOR`、`RV_CURTAIN_OPEN`、`RV_CURTAIN_ROLLER`），避免原图旧图块 `5.7e7` 远点偏移。

3. **图框、图例与逐页绘制**
   - 统一采用 `新图框`（图层 `0`，`scale = 0.951233`，水平步距 `DX = 35975.5073`），批量更新块内项目名与日期。
   - **顶部图例条 `说明` 规则**：仅放于 **`P002–P007`** 技术施工页（`P001 平面布置图`、`KNX系统图`、`施工规范` **严禁放置 `说明`**，避免遮挡系统图标题）；且注意模板中 `说明` 插入点 `(0, 0)` 默认对齐 `P002`（`idx = 1`），故第 `idx` 页插入点必须为 `((idx - 1) * DX, 0.0)`。
   - **平面极简 UI 与布线拓扑**：
     - 平面设备仅使用标准图块，**严禁在平面开关/传感器/窗帘旁堆叠冗长中文标签**；平面唯一文字为右下角蓝色双框 `智能\P电箱`。
     - `P003 灯具尺寸图`：使用 `_.DIMLINEAR`（`OSMODE=0`、`睿光标注` 样式）生成原生可编辑 `DIMENSION`，并避让建筑墙体与吊顶梁线。
     - `P004 220V` / `P005 DALI` / `P007 EIB`：按房间分区正交（90° 贴墙/走廊双主干）走线回电箱，严禁跨房斜线或梳子线。
     - `P006 灯带连线图`：采用紫色平滑弧线（`RIGVON-布线-三芯灯带线（200）`）按房间将灯带汇入驱动检修点。
     - `KNX 系统图`：复用 `knx_system_diagram_tpl.lsp` 并按项目 BOM 替换网关/模块文字，补齐左蓝右绿外框，居中满幅放置（无图例条）。

4. **单次批量出图与强制视觉质检（未过检不交付）**
   - 保存工作 DWG 并拷贝为中文交付文件名；通过 `save_and_export_batch()` 在**单次 `run_lisp` 调用内**完成全部 `ISO A3` PDF 导出。
   - 使用 `pymupdf` 将全部导出 PDF 渲染为高分辨率 PNG，**逐页人工/视觉核查**：确认 0 图例溢出、0 标题遮挡、底图虚线与外框尺寸完整、点位精准落墙/落槽、走线清爽无杂乱、重开 DWG 可编辑，全部通过后再交付。

## Mac 版 AutoCAD 2026 必守防错规则（实测血泪总结）

1. **必须设置 `(setvar "CECOLOR" "BYLAYER")`、`CELTYPE="BYLAYER"`、`OSMODE=0`**，所有实体显式设颜色 `256`（ByLayer），防止原图 `CECOLOR=BYBLOCK` 导致 EIB 绿线变白或捕捉拉偏标注。
2. **缺失线型与标注样式会导致 `entmake` 静默返回 `nil`**：加载外部底图 LISP 前必须在目标模板中定义 `DASHED` 等线型（或统一映射），外框/灯具 `DIMENSION` 须通过 `_.DIMLINEAR` 原生生成而非直接 `entmake` 无 `*D` 匿名块的尺寸。
3. **禁止对中文路径调用 `SAVEAS`**：一律英文临时名 `_.QSAVE`，再用 Python `shutil.copy2` 复制为中文交付文件名；工作文件名在 AutoCAD 标签中须唯一。
4. **单次批量 `_.-PLOT`**：禁止连续发多条独立 `run_lisp` 调 `_.-PLOT`（第二次易超时），必须合并在同一次 LISP 调用中完成全套 PDF 导出。
5. **AutoLISP 文件编码与长 `MTEXT`**：中文版 AutoCAD for Mac 按 `GB18030` 读写 `.lsp`；超过 240 字符的 `MTEXT` 必须拆分为多个组码 `3` + 末尾组码 `1`。
6. **禁止 `ZOOM _E` 与 `(setvar "FILEDIA" 0)`**：原图旧块原点在 `5.7e7`，应始终用精确窗口 `ZOOM _W`；Mac AutoCAD 2026 拒绝 `FILEDIA 0`。
7. **串行执行、息屏与输入法防护**：`autocad-mac-mcp` 依赖键盘事件，串行调用且需保持 Mac 亮屏解锁；`_send_keys` 已自动切 `ABC` 输入法并加设发送前后延时防回车丢失。

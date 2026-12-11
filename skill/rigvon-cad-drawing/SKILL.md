---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范在 Mac 版 AutoCAD 2026 中自动生成可编辑 CAD 施工对接图（DWG + A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/施工对接图、使用睿光 CAD 模板出图、批量生成原理图或平面连线图时使用。
---

# 睿光智能 CAD 施工对接图 Skill（v4 工程级架构）

本 Skill 将「睿光智能」的绘图规则与底层 Mac 版 AutoCAD 2026 执行引擎彻底解耦，支持从 **Keynote 方案 PDF + 原始建筑 CAD（`.dwg`）** 在零缺陷标准母版上生成**模块化、全矢量、可继续编辑、可正确打印**的整套 DWG 与 ISO A3 PDF 施工对接图。

## 关键资产位置

- **零缺陷空白标准模板（64 KB，已清除全部 `5.7×10⁷` 畸形旧块）**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/rigvon_standard.dwg`（构建脚本：`scripts/build_standard_template.py`）
- **标准 KNX 系统图矢量母版**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/knx_system_diagram_tpl.lsp`
- **绘图规范细则**：[drawing-rules.md](references/drawing-rules.md)
- **核心布局算法引擎**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/rigvon_layout_engine.py`
- **AutoCAD 模块化执行与批量出图引擎**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/cad_engine.py`
- **AutoCAD Mac MCP 服务**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/autocad-mac-mcp/server.py`

## 标准工作流程

1. **解析方案 PDF 与原始 CAD 校准（禁止估算坐标）**
   - 从 Keynote 方案 PDF 提取设备 BOM（机柜/电源/DALI 模块/网关/面板/传感器/开合帘/卷帘/射灯/格栅灯/主灯/灯带/线材），并与点位页矢量图元 100% 交叉核验数量；若现场增项与方案 PDF 不一致，列出差异清单请设计师确认。
   - **外框尺寸线亚毫米级仿射映射**：分别识别方案 PDF 灯光页与设备页的外框总尺寸线，对齐原始 CAD 外框 `DIMENSION` 锚点，精确提取射灯、格栅灯、主灯/吊灯、高/中/低/木作/立面灯带、面板、传感器与窗帘坐标。
   - **底图模块化打包与分层分工**（参考 `scripts/export_lxw_bases_v4.py`）：
     - `P001 平面布置图`：完整保留建筑家具（展开旧版 2D `POLYLINE` 为 `LWPOLYLINE`、递归导出嵌套子块、保留块基点，严禁给 `INSERT` 加 `48` 组码导致家具丢失），裁剪越界杂线，打包为共享图块 `<PROJ>_PLAN_BASE`（纯黑打印 `color=7`），配完整外框标注块 `<PROJ>_OUTER_DIMS` 与房间名标注。
     - `P002–P008` 技术页：彻底剥离吊顶标高文字与标高三角 `▽—`，主墙体纯黑（`color=7`）、吊顶虚线 `DASHED` 为 `250` 灰，打包为共享图块 `<PROJ>_CEIL_BASE`，配 `<PROJ>_OUTER_DIMS`（按端点几何差识别横/竖标注防止漏掉对齐竖标，保留原图小尺寸错位 `(11)` 坐标，零叠字）。

2. **使用零缺陷母版与 `(0,0)` 归心标准图块（严禁修改原模板）**
   - `RigvonCadSession.open_blank_canvas(project_name=..., draw_date=...)` 每次构建必须先关闭同名旧工作图，再全新复制 `rigvon_standard.dwg` 为唯一英文临时文件（杜绝旧缓存块遮蔽新模板或家具块），并自动注入项目名/日期。
   - 模板内置 13 个 `(0,0)` 归心 1:1 标准图块：`RV_SPOT_55(r=22)`、`RV_SPOT_75(r=30)`、`RV_GRILLE(36×280)`、`RV_CHANDELIER`、`RV_LED_WALL`、`RV_SENSOR(r=40)`、`RV_PANEL(172×172)`、`RV_CURTAIN_OPEN_UNIT(1000mm可伸缩)`、`RV_CURTAIN_ROLLER_UNIT(1000mm可伸缩)`、`RV_AP`、`RV_CAM`、`RV_COVER_LOGO`、`RV_LEGEND_BAR`（满宽带边框、`背景音乐 开孔直径200mm`）。

3. **工程级布点、去重标注与差异化多系统布线**
   - **颜色与字体铁律**：图框文字（页码、图名、侧栏线材说明）、封面大字与黑粗横线、施工规范正文与 3 条实心黑粗分隔线、建筑主墙体一律 **`color=7`（白底黑字高对比度打印）**，封面与施工规范统一用 `Arial Unicode MS`（避免 `STHeitiSC-Light` 过细发灰）；外框尺寸线 `DIMCLRD/DIMCLRE=252` 浅灰、**`DIMCLRT=7` 纯黑锐字**；`LED灯` 线型必须 **`ltscale=10.0`**。
   - **顶部图例条 `RV_LEGEND_BAR`**：仅放于 **`P002–P007`** 左上角内框 `(315227.7 + ox, 339490.4)`；**封面、`P001`、`P008 射灯光束角`、`P009 KNX 系统图`、`P010 施工规范` 严禁放图例条**。
   - **平面精准吸附与贴盒**：KNX 面板必须优先按**建筑平面结构墙体（`plan_segs`）**吸附并旋转朝向（限幅 `220mm`，同墙床头双面板竖直对齐，绝不错吸吊顶灯槽线）；开合帘/卷帘必须向室内退入**真实窗帘盒净空**（严禁压在外窗 4 线玻璃框上），且 220V/EIB 接线一律接至窗帘**电机端部**（绝不接轨道正中）。
   - **各专业页核心工程规则**：
     - `P002 灯具布置图（优化）`：含射灯、格栅灯、主灯/吊灯、高/中/低/木作/立面灯带（`ltscale=10`）、贴盒窗帘位与居中柜格空白的 `木作灯带预留零火线` 标注（零压黑线）。
     - `P003 灯具尺寸图`：对称灯位去重不重标、按全部 `>=140mm` 梁/墙/灯槽线段避撞，确保走廊与阳台标注落在室内留白处，采用原生 `_.DIMLINEAR`（`睿光标注`、`DIMTXT=115`）。
     - `P004 220V 零火线`：多回路平行独立主干（粗蓝双框 `智能电箱`）+ 开口 `E` 字梳（绝不闭合）+ 餐吊灯由顶横干线居中直垂单线引下 + 电动窗帘电机端 220V 供电 + 木作灯带驱动柜边收口（绝不穿红字）。
     - `P005 DALI 规划图`：按 BOM 中 DALI 模块数量分严格东/西双总线拓扑（与 P004 明确区分），仅接入 DALI 调光灯具与驱动（不含普通非 DALI 餐吊灯与窗帘）。
     - `P006 灯带连线图`：使用原生 `entmake SPLINE` 平滑二阶贝塞尔样条曲线，**施工铁律：全部灯带三芯回路必须精准收口于就近的真实 `75mm` 射灯孔（或餐吊灯孔）中心**，确保封板后可通过射灯开孔检修 24V 驱动器（严禁落到无孔石膏板或墙边）；玄关 `所有三芯线进智能电箱` 居中过道空白处。
     - `P007 开关连线规划图`：贴墙手拉手正交绿色 EIB 总线串联贴墙面板、传感器与窗帘**电机端部**回电箱。
     - `P008 射灯光束角`：按空间照度规则标注 `L1(15°)/L2(24°)/L3(36°)/L4(8°)`（玄关端景小射灯用 `L4`）及右下角图例，标签自动四向避墙、避邻灯与避邻字。
     - `P009 KNX 系统图`：含精确齐平蓝/绿外框（确保出线 0mm 齐平不穿框），模块文案按本案 BOM 同步。
     - `P010 施工规范` & `封面`：纯黑 `Arial Unicode MS` 正文 + 实心黑粗分隔线 + `RV_COVER_LOGO`。

4. **全套单次批量出图与显微镜级视觉质检**
   - 验证 `ZOOM _E` 包围盒正常（无 `5.7e7` 漂移），保存工作 DWG 并拷贝为中文交付文件名；通过 `save_and_export_batch()` 在**单次 `run_lisp` 调用内**导出全部 `ISO A3` PDF（含封面）。
   - 用 `pymupdf` 将全部 PDF 渲染为高清 PNG，**逐页放大核对**：确认颜色对比、外框纯黑字与完整标注、家具完整、面板贴墙、窗帘贴盒、P006 全部三芯线落到射灯孔、P004/P007 接窗帘电机端、零文字压线与系统图蓝绿框齐平，全部过关后交付。

## Mac 版 AutoCAD 2026 防错守则

1. **变量初始化**：每次会话必须设 `CECOLOR="BYLAYER"`、`CELTYPE="BYLAYER"`、`LTSCALE=1.0`、`OSMODE=0`、`SECURELOAD=0`。
2. **DXF 子类组码顺序铁律**：`LWPOLYLINE` 的 `(43 . const_width)` 必须写在 `(100 . "AcDbPolyline")` 之后，否则 AutoCAD 静默忽略线宽；`INSERT` 严禁附带 `(48 . ltscale)`，且所有实体的 `62`/`48` 必须插在 `(8 . layer)` 紧后（`AcDbEntity` 子类内），否则 `entmake` 静默失败丢失实体。
3. **原生 `SPLINE` 用 `entmake`**：用度数为 2、3 控制点、6 节点 `[0,0,0,1,1,1]` 的 `entmake SPLINE` 零提示极速生成真样条曲线。
4. **防息屏与窗口置顶**：`RigvonCadSession` 自动拉起 `caffeinate -d -i -w <pid>` 防止长脚本中途 Mac 息屏；`server.py` 发送按键前自动 `AXRaise` 置顶并切换 `ABC` 英文输入法。
5. **单次批量 `_.-PLOT` + 英文临时名 `_.QSAVE`**：严禁中文路径直接 `SAVEAS`，也严禁连续独立 `run_lisp` 调 `_.-PLOT`。
6. **长 `MTEXT` 与 `GB18030`**：超过 240 字符的 `MTEXT` 自动拆 `3` 组码 + 末尾 `1` 组码；`.lsp` 按 `GB18030` 写入。

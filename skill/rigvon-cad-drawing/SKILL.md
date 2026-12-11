---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范（沈晨笑标准版 v2.0）在 Mac 版 AutoCAD 2026 中自动生成可编辑 CAD 施工对接图（DWG + A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/插座/施工对接图、使用睿光 CAD 模板出图、批量生成模块排布图、设备系统图或平面布线图时使用。
---

# 睿光智能 CAD 施工对接图 Skill（沈晨笑标准版 v2.0）

本 Skill 确立 **「沈晨笑标准版」**（基准母本：《锦江府KNX智能施工图.dwg》）为睿光智能主标准，将绘图规范与 Mac 版 AutoCAD 2026 执行引擎彻底解耦，生成**全矢量、零偏移、可继续编辑、可直接打印 ISO A3 PDF** 的整套施工对接图。
> 早期「徐月华版（v5.1）」资产、模板与规范已完整归档至 [`archive/xuyuehua/`](../../archive/xuyuehua/README.md)，不再作为新项目默认标准。

## 核心资产位置

- **零缺陷空白主母版（687 KB，内置 24 个 1:1 `(0,0)` 归心标准图块、13 个 `SCX-*` 语义图层与全部 8 种睿光自定义文字线型）**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/rigvon_scx_standard.dwg`
- **8 种睿光自定义线缆文字线型定义文件（`CAT6_LINE` / `BVR2X4_LINE` / `BV2X1.5_LINE` / `RVV2X1.5_LINE` / `KNX_LINE` / `LED_LINE` / `EIB` / `RVVSP2X1_5_LONG`）**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/rigvon_scx.lin`（一键重载与同步至本机 `acadiso.lin`：`scripts/load_scx_linetypes.py`）
- **24 个标准图块尺寸与元数据目录**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/templates/scx_native_blocks.json`
- **母版一键构建脚本**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/build_scx_template.py`
- **沈晨笑标准版可复用成图引擎**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/scx_builder.py`
- **AutoCAD 会话、单次批量 PDF 导出与带书签合并引擎**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/scripts/cad_engine.py`、`scripts/export_and_merge_pdf.py`
- **完整绘图规范细则**：[drawing-rules.md](references/drawing-rules.md)（及仓库文档 `docs/rigvon-cad-spec-scx-v2.md`）
- **AutoCAD Mac MCP 服务**：`/Users/yaoyancheng/.gemini/antigravity/scratch/rigvon-cad-automation/autocad-mac-mcp/server.py`

## 标准 10 页图纸体系（Modelspace 横向排布，`X=0` 起步，间距 `32000`）

每页精确 ISO A3 比例 **`27181.9 × 19221.5`**，图框 `SCX_FRAME_A3` 锚点精确位于左下角 `(0, 0, 0)`，右侧为品牌标准标题栏（已修正「次图→此图」），**左侧采用按需精简纵向图例（只列本页实际出现的设备与线型，禁止堆砌顶部冗长图例栏）**：

| 图号 | 图纸名称 | 底图处理 | 左侧图例 / 注释 | 核心出图规则 |
| :--- | :--- | :--- | :--- | :--- |
| **P000** | 封面 | 无底图（双细线 A3 框） | 无 | 右上彩色 `SCX_KNX_LOGO`；居中 `SCX_RIGVON_LOGO` + `睿光 全宅智能` + 实心粗黑条 + 项目名；中下 `制图/审核/日期`；右下 `联系电话` |
| **P001** | **KNX模块排布图** | 3 排 DIN 导轨箱体立面 `SCX_CABINET_3ROW`（真实物理毫米制，统一放大 `21.0839x`） | 无 | 按真实 DIN 模数（`1P=18mm`）横向紧贴排布漏保、24V 电源、KNX 电源、DALI 网关、HomeKit 网关、窗帘控制盒、12 路开闭执行器，每个模块正下方居中标红字名称（`h=118`，`Arial Unicode MS`，杜绝 Mac `_TEL_DIM/HZTXT` 丢字） |
| **P002** | **KNX设备系统图** | 无底图（原理框图） | 无 | 左上 `强电箱` → `1*4平方` → `照明单片漏保` → `总开` → 分别接向 `空调检修口 K`、`调光控制`、`开闭控制`、下排 KNX 模块、`开关面板/传感器`、`窗帘电机+24V变压器`；清晰区分红火/蓝零/黑控制/红黑 KNX/绿黄辅电 |
| **P003** | **KNX设备布线图** | **纯灰阶淡化**平面家具底图 + 土建外尺寸 | 10 项全量纵向图例（智能机箱、空调检修口、KNX面板、窗帘电机、红外发射器、烟感、人在、Dali线、KNX线、两芯护套线） | 严格**横平竖直正交直角 `LWPOLYLINE`（定宽 `20`）**：深蓝长虚线（DALI）直连 `智能机箱 → 各空调检修口 K`；翠绿虚线（KNX `EIB`）手拉手串全部面板与传感器；黑/青实线接红外与窗帘电机 |
| **P004** | **照明电源布线图** | **纯灰阶淡化**平面家具底图 + 土建外尺寸 | `空调检修口` + 橙色实线 `照明电源零火线2*2.5` | 专画 `强电箱 → 各区空调检修口 K` 及独立 220V 照明主干线 |
| **P005** | **灯具布线图** | **纯灰阶淡化**天花吊顶底图（含风口 `snj`） | `空调检修口` + 橙线 `2*1.5` + 蓝虚线 `Dali2*0.75带屏蔽` | 从各区 `空调检修口 K` 出发，橙+蓝平行正交双线手拉手串联该区筒射灯（`SCX_DOWNLIGHT_CROSS`） |
| **P006** | **吊顶灯带布线图** | **纯灰阶淡化**天花吊顶底图 | `空调检修口` + 青线 `灯带回路线2*0.75` | 红虚线 `LED_LINE` 标灯槽、橙色网格+红字标 `发光灯板`、黄色壁灯接口 `SCX_WALL_LIGHT_STRIP`、青色正交 `2*0.75` 回路线集中汇聚至对应 `空调检修口 K` |
| **P007** | **木作灯带布线图** | **纯灰阶淡化**天花/固定柜体底图 | 左下：`注：木作灯带预留220V照明电源` | 在全屋衣柜、书柜、台盆、踢脚线等木作位用红虚线 `LED_LINE` 标出灯带及局部红字说明 |
| **P008** | **灯具定位图** | 保留精装彩色天花底图 + 全部 `RC-DIM-1` 定位尺寸 | 无 | 展示全部 `SCX_DOWNLIGHT_CROSS` 定位点与毫米级距墙/居中标注 |
| **P009** | **插座布置图** | **纯灰阶淡化**平面家具底图 + 全部家电/房间文字 | 无 | 排布全部红色插座点位（`SCX_SOCKET_STD` / `SCX_SOCKET_ALT`）及离地高度标注（`0.3`/`0.4`/`0.5`/`1.2`/`1.5`/`1.8`）与 `转100v` 特殊电压标注 |

## 24 个 1:1 归心标准图块（平面与图例 100% 同源复用，禁止手绘近似替代）

- **图框与品牌**：`SCX_FRAME_A3`（左下归零）、`SCX_KNX_LOGO`、`SCX_RIGVON_LOGO`
- **智能设备符号（中心 `(0,0)`）**：`SCX_SMART_BOX`（已正置 `智能机柜`）、`SCX_POWER_BOX`（品红强电箱）、`SCX_AC_HATCH`（红框 `K` 空调检修口）、`SCX_KNX_PANEL`（青蓝 4 键面板）、`SCX_CURTAIN_MOTOR`（粉紫开合帘电机）、`SCX_IR_EMITTER`（GVS 红外发射器）、`SCX_SMOKE_SENSOR`（红芯烟雾报警器）、`SCX_PRESENCE_SENSOR`（蓝灰双环人在传感器）
- **1:1 真实 DIN 电箱与模块**：`SCX_CABINET_3ROW`（`565×692mm` 3 排导轨箱）、`SCX_MOD_2P_VIGI`（72×90）、`SCX_MOD_AUX_24V`（75×90）、`SCX_MOD_KNX_PSU`（72×90）、`SCX_MOD_DALI_2CH`（72×90）、`SCX_MOD_HOMEKIT`（70×90）、`SCX_MOD_WAREMA`（70×90）、`SCX_MOD_ACTUATOR_12`（216×90）、`SCX_MOD_BREAKER_MAIN`
- **灯具与插座**：`SCX_DOWNLIGHT_CROSS`、`SCX_WALL_LIGHT_STRIP`（亮黄）、`SCX_SOCKET_STD`（5.26×7.62 红插座）、`SCX_SOCKET_ALT`（`E` 插座）

## Mac 版 AutoCAD 2026 防错铁律

1. **系统变量初始化**：沈晨笑标准版必须设定 `LTSCALE = 10.0`、`CELTSCALE = 0.3`、`INSUNITS = 4`、`OSMODE = 0`、`CMDECHO = 0`；**严禁**设置 `BACKGROUNDPLOT` 或 `FILEDIA`（Mac AutoCAD 2026 拒绝这两项系统变量并报错）。
2. **输入法与弹窗防卡死**：`autocad-mac-mcp/server.py` 发送按键前已自动切 `TISCopyCurrentASCIICapableKeyboardInputSource`（防止豆包中文输入法吞掉首字符 `(` 误触发 `LOAD` 弹窗），并对 `-1719` 辅助功能权限错误与「文件已恢复」弹窗做了快速处理；若出现右侧宽屏黑边遮挡，执行 AutoCAD 菜单「窗口 → 重置选项板」即可恢复。
3. **块插入一律用 `entmake INSERT`**：严禁用命令行 `_.-INSERT` 插入块或外部 DWG（Mac 版统一比例块提示数不同且外部路径易卡死）；同类底图直接同库 `_.-BLOCK` 打包，再用 `entmake INSERT` 瞬时零弹窗放置，且 **绝对禁止给 `INSERT` 附带 `48` 组码**。
4. **`LWPOLYLINE` 定宽顺序与复杂线型字体**：`(cons 43 20.0)` 必须严格放在 `(100 . "AcDbPolyline") (90 . N) (70 . flag)` 之后，否则线宽静默失效；同时必须将 `Standard` 与历史样式 `cable_text` 的字体均映射为 `Arial Unicode MS` 并清空大字体 `4=""`，再用 `EXPERT=5` 从 `templates/rigvon_scx.lin` 重载全部 8 种线型（线型名严禁含 `*`，统一用 `X` 代替），确保 Mac 上线上文字（`EIB`/`RVVSP2*1.5`/`LED`/`CAT6`/`BVR2*4`/`BV2*1.5`/`RVV2*1.5`/`KNX`）完整渲染不丢字。
5. **单次批量出图与双重视觉验收**：所有 `_.-PLOT`（`DWG To PDF.pc3`、`ISO A3 (420.00 x 297.00 MM)`、`acad.ctb`）必须在**单次 `run_lisp`** 内串行发完；交付前必须用 `pymupdf` 渲染 **10 页全页并排对照图 + 400 DPI 关键图块/模块/插座特写**，人工目视确认零错位、零压字、零丢线后方可交付。

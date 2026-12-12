---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范（沈晨笑标准版 v2.3）在 Mac 版 AutoCAD 2026 中自动生成可编辑 CAD 施工对接图（DWG + A3 PDF）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/插座/施工对接图、使用睿光 CAD 模板出图、批量生成模块排布图、设备系统图或平面布线图时使用。
---

# 睿光智能 CAD 施工对接图 Skill（沈晨笑标准版 v2.3）

本 Skill 确立 **「沈晨笑标准版 v2.3」**（基准母本：《锦江府KNX智能施工图.dwg》，并结合《珑玺湾 11-2-803》多轮人工与显微镜实机审核红线定稿）为睿光智能主标准，将绘图规范与 Mac 版 AutoCAD 2026 执行引擎彻底解耦，生成**全矢量、零偏移、零交叉、零压设备、零悬空断线、细底图、可继续编辑、可直接打印 ISO A3 PDF** 的整套施工对接图。
> 早期「徐月华版（v5.1）」资产、模板与规范已完整归档至 [`archive/xuyuehua/`](../../archive/xuyuehua/README.md)，不再作为新项目默认标准。

## 核心资产位置（工作区根目录：`<REPO_DIR>`，执行 `./setup.sh` 安装时自动替换为本机绝对路径）

- **零缺陷空白主母版（687 KB，内置 24 个 1:1 `(0,0)` 归心标准图块、13 个 `SCX-*` 语义图层与全部 8 种睿光自定义文字线型）**：`<REPO_DIR>/templates/rigvon_scx_standard.dwg`
- **8 种睿光自定义线缆文字线型定义文件（`CAT6_LINE` / `BVR2X4_LINE` / `BV2X1.5_LINE` / `RVV2X1.5_LINE` / `KNX_LINE` / `LED_LINE` / `EIB` / `RVVSP2X1_5_LONG`）**：`<REPO_DIR>/templates/rigvon_scx.lin`（一键重载与同步至本机 `acadiso.lin`：`scripts/load_scx_linetypes.py`）
- **24 个标准图块尺寸与元数据目录**：`<REPO_DIR>/templates/scx_native_blocks.json`
- **15 个沈晨笑风格扩展自定义矢量图块库（HDL/MEAN WELL/Ycznwl/雷特DR/8键面板/卷帘与开合帘电机/iPad/弱电箱/射灯/格栅灯/吊灯 + `SCX_LED_START_DOT` 天蓝色灯带出线头实心圆点）**：`<REPO_DIR>/scripts/scx_custom_symbols.py`
- **母版一键构建脚本**：`<REPO_DIR>/scripts/build_scx_template.py`
- **沈晨笑标准版 v2.1 可复用成图引擎与项目样例**：`<REPO_DIR>/scripts/scx_builder.py`（内置 `offset_ortho_polyline` 真等距平行偏移与 `trim_polyline_endpoints` / `route_edge_to_edge` 外框边缘截停引擎）、`scripts/build_jinjiangfu_scx.py`、`scripts/build_longxiwan_scx.py`
- **AutoCAD 会话、单次批量 PDF 导出与带书签合并引擎**：`<REPO_DIR>/scripts/cad_engine.py`、`scripts/export_and_merge_pdf.py`
- **Mac AutoCAD 2026 Tahoe 视口右侧灰块守护程序**：`<REPO_DIR>/tools/autocad_viewport_guard/install.sh`（原生菜单栏守护 `AutoCAD视口守护.app`）及 `<REPO_DIR>/scripts/fix_autocad_viewport.py`
- **完整绘图规范与双 Agent 协作文档**：[drawing-rules.md](references/drawing-rules.md)、仓库根目录 `AGENTS.md`、`COLLABORATION.md`、`HANDOFF_STATE.md` 及 `docs/rigvon-cad-spec-scx-v2.md`
- **AutoCAD Mac MCP 服务**：`<REPO_DIR>/autocad-mac-mcp/server.py`

## 标准 10 页图纸体系（Modelspace 横向排布，`X=0` 起步，间距 `32000`）

每页精确 ISO A3 比例 **`27181.9 × 19221.5`**，图框 `SCX_FRAME_A3` 锚点精确位于左下角 `(0, 0, 0)`，右侧为品牌标准标题栏（已修正「次图→此图」），**左侧采用按需精简纵向图例（只列本页实际出现的设备与线型，禁止堆砌顶部冗长图例栏，且图例与平面/检修口数量前后严格一致）**：

| 图号 | 图纸名称 | 底图处理 | 左侧图例 / 注释 | 核心出图规则（v2.1 人工审核定稿版） |
| :--- | :--- | :--- | :--- | :--- |
| **P000** | 封面 | 无底图（双细线 A3 框） | 无 | 右上彩色 `SCX_KNX_LOGO`；居中 `SCX_RIGVON_LOGO` + `睿光 全宅智能` + 实心粗黑条 + 项目名；中下 `制图/审核/日期`；右下 `联系电话` |
| **P001** | **KNX模块排布图** | 3 排 DIN 导轨箱体立面 `SCX_CABINET_3ROW`（真实物理毫米制，统一放大 `21.0839x`） | 无 | 按真实 DIN 模数（`1P=18mm`）横向紧贴排布漏保、24V 电源、KNX 电源、DALI 网关、融合/HomeKit 网关、窗帘/开闭执行器，每个模块正下方居中标红字名称（`h=118`，`Arial Unicode MS`，杜绝 Mac `_TEL_DIM/HZTXT` 丢字） |
| **P002** | **KNX设备系统图** | 无底图（原理框图） | 无 | ① **DALI 总线统一用单根黑线（`col=7`）代表双芯 `RVVP 2*0.75`，主干与所有下引支线必须统一使用等宽 `LWPOLYLINE`（`cw=18.0`），严禁主干粗、支线细或蓝黑双画**；② **系统图不画无关弱电箱/CAT6、不把 iPad 挂入 KNX 总线**；③ **右侧 KNX 面板/传感器/窗帘合并为一个完整绿框**，且开合帘与卷帘**每个电机各自接齐 4 根线**（上方红+黑 2 根 EIB 总线、下方红火+蓝零 2 根 220V 供电）；④ 禁止任何标注压线，检修口编号与平面图数量严格一致 |
| **P003** | **KNX设备布线图** | **纯灰阶淡化**平面家具底图 + 土建外尺寸 | 仅列本页真实设备与线型（不留无用 iPad 图例） | ① **DALI 通讯线（蓝 `RVVSP2X1_5_LONG`）必须从智能机箱一对一独立放射平行直达每个空调检修口外框，严禁共用主干或半路 T 接**；② **KNX 总线抛弃鱼骨主干，改用真实“点对点手拉手”直角折线，每段线到图块外边缘即止（绝不穿透图块中心）**，线型采用无字绿色密虚线 **`KNX_LINE`（`lts=1.0`，`SCX-布线-KNX通讯线` 专层）**；③ iPad 不挂 KNX 总线；④ CAT6 网线单独错开 DALI 线束入机箱 |
| **P004** | **照明电源布线图** | **纯灰阶淡化**平面家具底图 + 土建外尺寸 | `强电箱` + `智能机箱` + `空调检修口` + `BVR 2*4` + `BV 2*2.5` | ① **强电箱必须按原建筑真实嵌墙朝向旋转贴墙放置**；② **各路 `BV 2*2.5` 照明电源线必须从智能机箱一对一平行错开、独立放射直达各空调检修口外框边缘，严禁重合叠线或半路 T 接** |
| **P005** | **灯具布线图** | **纯灰阶淡化**天花吊顶底图（含风口） | `空调检修口` + 各类调光灯具 + 橙 `BV 2*1.5` (`lts=1.0`) + 蓝 `RVVSP` (`lts=0.1`) | ① **仅串联 DALI 调光灯具（射灯/格栅灯）；普通开关控制的餐厅吊灯/主灯不接 DALI，移至 P006 走独立控制回路**；② 从各分区 `空调检修口 K` 外框边缘出发，**橙+蓝双线必须采用真·等距平行偏移（`offset_ortho_polyline`，间距 `75mm`）**，90° 拐角严格齐平、绝不斜平移交叉打叉；③ `RVVSP2X1_5_LONG` 比例设 `0.10`、`BV2X1.5_LINE` 比例设 `1.0` |
| **P006** | **吊顶灯带布线图** | **纯灰阶淡化**天花吊顶底图 | `空调检修口` + `餐厅吊灯（如有）` + 红 `LED_LINE` + **天蓝 ACI `140` 回路线** | ① **仅画吊顶灯带及独立开关控制的吊灯回路**（不混画无关立面/背景墙灯带）；② **每条灯带/吊灯必须走独立回路折线，在检修口边框并排错开接入，严禁合线重叠**；③ 回路线统一用高对比度**天蓝色（ACI `140`，`SCX-布线-灯带回路线` 专层）**；④ **每条回路线起端必须放置天蓝色实心圆点图块 `SCX_LED_START_DOT`（`r=40mm`）标示电工出线头**；⑤ 空调检修口数量与 P003–P005 严格统一 |
| **P007** | **木作灯带布线图** | **纯灰阶淡化**天花/固定柜体底图 | 左下：`注：木作灯带预留220V照明电源` | 在全屋衣柜、书柜、台盆、踢脚线等木作位用红虚线 `LED_LINE` 标出灯带及局部红字说明 |
| **P008** | **灯具定位图** | 保留精装彩色天花底图 + 全部 `RC-DIM-1` 定位尺寸 | 按需列出灯具统计 | 展示全部灯具定位点与毫米级距墙/居中标注 |
| **P009** | **插座布置图** | **纯灰阶淡化**平面家具底图 + 全部家电/房间文字 | 无 | 排布全部红色插座点位（`SCX_SOCKET_STD` / `SCX_SOCKET_ALT`）及离地高度标注（仅在原图含插座布置需求时出图） |

## 标准图块体系（24 个母版块 + 15 个沈晨笑风扩展块，100% 同源归心）

- **图框与品牌**：`SCX_FRAME_A3`（左下归零）、`SCX_KNX_LOGO`、`SCX_RIGVON_LOGO`
- **智能设备符号（中心 `(0,0)`）**：`SCX_SMART_BOX`、`SCX_POWER_BOX`、`SCX_WEAK_BOX`、`SCX_AC_HATCH`、`SCX_KNX_PANEL`（4键）、`SCX_KNX_PANEL_8`（8键）、`SCX_CURTAIN_MOTOR` / `SCX_OPEN_CURTAIN_MOTOR`、`SCX_ROLLER_MOTOR`、`SCX_IR_EMITTER`、`SCX_SMOKE_SENSOR`、`SCX_PRESENCE_SENSOR`
- **1:1 真实 DIN 电箱与模块**：`SCX_CABINET_3ROW`、`SCX_MOD_2P_VIGI`、`SCX_MOD_AUX_24V` / `SCX_MOD_MEANWELL_24V`、`SCX_MOD_KNX_PSU` / `SCX_MOD_HDL_KNX_PSU`、`SCX_MOD_DALI_2CH` / `SCX_MOD_HDL_DALI`、`SCX_MOD_HOMEKIT` / `SCX_MOD_YCZNWL_GW`、`SCX_MOD_WAREMA`、`SCX_MOD_ACTUATOR_12`、`SCX_MOD_DR_RELAY`、`SCX_MOD_BREAKER_MAIN`
- **灯具、出线标记与插座**：`SCX_DOWNLIGHT_CROSS`、`SCX_SPOT_75`、`SCX_SPOT_55`、`SCX_MAG_GRILLE`、`SCX_CHANDELIER`、`SCX_WALL_LIGHT_STRIP`、**`SCX_LED_START_DOT`（P006 天蓝色实心圆点 `r=40mm`）**、`SCX_SOCKET_STD`、`SCX_SOCKET_ALT`

## Mac 版 AutoCAD 2026 防错铁律（v2.3）

1. **系统变量与细底图线宽初始化**：必须设定 `LTSCALE = 10.0`、`CELTSCALE = 0.3`、`INSUNITS = 4`、`OSMODE = 0`、`CMDECHO = 0`、`LWDEFAULT = 9`；灰阶建筑底图层 `SCX-底图-灰阶` 及底图块内全部图元必须显式写入 **`0.05mm`（`(370 . 5)`，P008 彩色底图 `0.09mm`）**，确保导出 PDF 时底图纤细轻盈、彩色机电布线突出；**严禁**设置 `BACKGROUNDPLOT` 或 `FILEDIA`。
2. **严禁关闭 Metal（必须保持 `METALMODE = 1`）+ 视口守护**：Apple Silicon + macOS 27 下将 `METALMODE` 设为 `0`（OpenGL）会导致缩放时中文 TrueType 字形纹理缓存串字乱码！必须保持 **`METALMODE = 1`**，右侧拉大/全屏灰块交由原生菜单栏守护 `AutoCAD视口守护.app`（`tools/autocad_viewport_guard/install.sh`）自动对齐。
3. **三门禁几何走线铁律（零交叉 + 零压设备 + 0.00mm 精确贴边）**：
   - **零交叉门禁（`find_ortho_crossings() == 0`）**：机箱多路干线（P003 DALI / P004 电源）及检修口多路支线（P005 射灯 / P006 灯带）严格按平面无交叉扇出顺序与检修口四向分区规划；
   - **线段与所有非目标设备零重叠门禁（`find_wire_device_overlaps() == 0`）**：**严禁任何导线擦边、压过或穿透任何非终点设备符号**（如 P004 橙线擦过检修口顶边、P003 导线压过面板/传感器/电机/检修口），走线通道必须与所有非目标设备边框保持 **`>= 45–60mm`** 净距；
   - **0.00mm 实测边框齐边贴合门禁（`find_endpoint_gaps() == 0`）**：所有设备裁切盒 `BOX_*` **严禁拍脑袋估算**，必须由 AutoCAD 块内真实图元边界经 `local_edge * sx / PLAN_S - 1.5mm` 精确换算（支持非对称四向 `(lx, by, rx, ty)`，如 `SCX_SMART_BOX` 顶边 `+200` / 底边 `-215`、`SCX_POWER_BOX` 旋转 90° 后非对称边界、窗帘电机主体 `±24mm`），并在 `trim_polyline_endpoints()` 传入 `margin=0.0` 与显式真实设备中心 `start_center`/`end_center`；P002 系统图所有设备接点按实测块边界及弦高公式精确齐平、L 型干线终点补足 `+W_WIRE/2` 消掉直角缺口，确保 CAD 内放大到 1000 倍依然严丝合缝。
4. **块插入一律用 `entmake INSERT`、`EXPERT=5` 统一重定义块**：严禁用命令行 `_.-INSERT`；`EXPERT=5` 下调用 `_.-BLOCK` 禁止再附带 `"_Y"` 确认参数；绝对禁止给 `INSERT` 附带 `48` 组码。
5. **`LWPOLYLINE` 定宽顺序与复杂线型字体**：`(cons 43 20.0)` 必须严格放在 `(100 . "AcDbPolyline") (90 . N) (70 . flag)` 之后；所有文字样式绑定 `Arial Unicode MS` 并清空大字体 `4=""`，用 `EXPERT=5` 从 `templates/rigvon_scx.lin` 重载全部 8 种线型。
6. **全图一致性自检 + 400 DPI 关键节点验收**：所有 `_.-PLOT` 在单次 `run_lisp` 中串行发完（启用按对象线宽打印 `"_Y"`）；交付前必须核查检修口数量/图例前后一致、全部走线归属 `SCX-布线-*` 专层（不落 `0` 层），并用 180 DPI 全页 + **400 DPI 关键节点（P002 接点、P005 检修口出线、P006 检修口接入点）放大验收**确认零交叉、零断线、底图细线宽清晰。

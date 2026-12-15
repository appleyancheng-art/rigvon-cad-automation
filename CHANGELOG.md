# 更新日志（Changelog）

> 本项目遵循 **每次 GitHub 更新必须写明明确更新日期（`YYYY-MM-DD`）** 规范，方便同事与双 Agent（Antigravity / Codex）快速核对当前版本是否为最新。

---

## 2026-12-16 · 施工图使用指南

按首次安装、日常画图和原地更新整理首页，补充底图与方案准备、配置示例和检查顺序。绘图程序、标准母版和模板版本保持 v3.3.4。

## [v3.3.4] - 2026-12-15

- **全面吸收人工校正版 P008 灯具定位图标准：原生可编辑 AutoCAD `DIMENSION`（`睿光标注` · 洋红 ACI `220` · 闭合全墙到墙链）**：
  - `engine/scx_builder.py` 新增 `ensure_dimstyle_rigvon()` 与 `add_linear_dim()`，彻底告别旧版不可联动的散装 `LINE + MTEXT`，全面改用原生 AutoCAD `_.DIMLINEAR` + `_.DIMTEDIT` 生成 100% 可拖拽编辑的真 `DIMENSION` 图元；
  - 完整沉淀 **`睿光标注`** 标准标注样式：图层 `SCX-标注-灯具定位` 升级高对比洋红玫红 **ACI `220`**（黑底 CAD 与白底 A3 PDF 均醒目）、**`DIMFXLON=1` + `DIMFXL=4.0`（`120mm` 固定短延伸线杜绝长腿穿插）**、`_ArchTick` 45° 建筑斜杠、`DIMTXT=5.5×30=165mm`（A3 打印约 `2.6mm` 国标可读字高）、整数毫米 `DIMDEC=0`；
  - `engine/scx_project_runner.py` 升级 `compute_p008_complete_dims()`：**每间房横向/纵向主链均闭合「墙 → 灯 → 灯 → 对侧墙」** 便于电工双向校核居中与误差，开放区域同排（`<=34mm`）自然拉通为一条 `DIMCONTINUE` 式共线通长链，回字形吊顶内框居中灯具自动识别闭合吊顶内框边线闭环定位，门垛桥接阈值放宽至 `>=120mm` 防卫生间窄门洞跨房，`<450mm` 紧密连续标尺自动经原生 `DIMTEDIT` 错落排布彻底杜绝 `350350` 粘连。
- **彻底根治中小户型缩放 `>1.0` 导致原生标注数值偏大的比例陷阱**：
  - `engine/scx_project_runner.py` 的 `_compute_auto_fit()` 将缩放上限锁死为 **`<= 1.0`**（中小户型严格保持 Modelspace **1:1 真实毫米**入框，绝不放大至 `1.129×`）；同时 `睿光标注` 自动写入 **`DIMLFAC = 1.0 / plan_scale`**，哪怕超大别墅缩小至 `0.75×`，现场或设计师在 AutoCAD 中直接用 `DLI` 测量仍 100% 输出真实毫米。
- **修复 `autocad-mac-mcp/server.py` 将 `AutoCAD视口守护.app` 误判为 AutoCAD 本体的隐藏 Bug**：
  - 收紧 `_running()` 进程匹配正则为 `AutoCAD 20[0-9][0-9]\.app/Contents/MacOS/AutoCAD($| )`，确保安装菜单栏视口守护程序后、AutoCAD 未启动时 MCP 仍能正常自动拉起 AutoCAD 2026。

## [v3.3.3] - 2026-12-14

- **P008 灯具定位图升级 100% 全灯具 X/Y 双轴完整标尺（墙到灯 + 灯间距、零漏标、零重叠）**：
  - `engine/scx_project_runner.py` 全面重构 `draw_p008_auto_dims()` 并引入 `compute_p008_complete_dims()`：
    - 修复旧版错用含家具的全量 `segments` 且缺失 Y 轴墙到灯标尺的缺陷，改用真实结构墙 `wall_segments` + `plan ∩ ceil` 双线隔墙自动识别（自动排除家具线与吊顶跌级灯槽线）；
    - 新增门洞桥接防跨房串联（杜绝厨卫门洞把两间房灯具串成一链）、距离加权直对墙面优先（防止远墙覆盖门头近墙或悬空延伸线）及 2D 包围盒防字重叠避让；
    - 保证全屋 **100% 每一只射灯/筒灯/格栅灯** 均具备清晰可读的墙到灯与灯间距 X+Y 定位尺寸且 `text_overlaps = 0`。
- **成品文件名永久统一规范为 `（项目名称）KNX智能施工图`**：
  - `engine/scx_project_runner.py` 新增 `_safe_project_file_stem()`，默认导出 DWG 与合并 PDF 统一命名为 `<项目名称>KNX智能施工图.dwg` 与 `<项目名称>KNX智能施工图.pdf`（去除空格与非法路径符，不再拼拼音 slug 或 `_沈晨笑标准版` 后缀）；同步固化进 `SKILL.md` 与 `drawing-rules.md`。
- **AutoCAD 动态块隐藏可见性过滤（根治底图家具重影）+ P003 跨系统交叉检测**：
  - `engine/extract_orig_dwg.py` 展开嵌套/匿名动态块（`*U*`）时自动跳过 `DXF 60 = 1`（隐藏可见性状态图元），彻底消除多规格床具/沙发动态块在底图上多层叠线的重影问题；
  - `engine/scx_project_runner.py` 门禁 1 新增 `P003_CROSS_SYS`（`KNX × DALI × CAT6` 跨系统交叉提示），辅助实机前一步清零 P003 全系统交叉。

## [v3.3.2] - 2026-12-14

- **团队共享图块库「AI 自绘新图块自动入库并同步云端」协议 + 49 块合一母版升级**：
  - `engine/scx_custom_symbols.py` 按实物外观矢量自绘并入库 2 个新 DIN 导轨模块：`SCX_MOD_HUIFENG_K19`（惠风 `K19` 4P KNX 中央空调控制模块，含左侧 OLED 屏、右侧 `SYS/DEV/NET` 指示灯与 `SET/▲/▼` 三键及底部 `G1–Y | A B` 八端子）与 `SCX_MOD_THINKA`（`Thinka KNX-HKV1.2` 4P Apple HomeKit 网关，含三色点标、HomeKit 配对二维码区、红黑 KNX 端子与 DC 口）；
  - 重烤 `templates/rigvon_scx_standard.dwg` 为 **49 块零缺陷母版**，同步更新 `templates/scx_native_blocks.json` 与 5×10 可视化图鉴 `scx_symbol_catalog.png`，并将 `scripts/bake_scx_template_v3.py` 随公开分发仓一并下发；
  - `SKILL.md` / `drawing-rules.md` / `AGENTS.md` 写入团队共享红线：凡在任意项目中由 AI 经确认新绘并烘焙入母版的图块，项目收尾须严格脱敏核查（零客户文件）后同步回云端 GitHub 仓库，让其他同事下次启动 `setup.sh --check-update` 时直接自动获得，彻底免去重复绘制。
- **RGBW 彩光五芯线 + 独立 220V 预留强电 + 动态多模块 P002 系统图**：
  - `scx_project_runner.py` 的 `P006` 原生支持 `"cores": 5`（RGBW 彩光灯带自动以高亮洋红 ACI `200` 绘制五芯回路线 `RVV 5*1.0`、独立图例与防压检修口居中标注）；
  - 新增 `aux_220v_devices`（支持 `iPad 上墙` / `HomePod 吸顶` 等独立 220V 设备：P003 仅示意点位并避让、不挂 KNX 总线；P004 由强电箱独立引出 220V 强电预留线并纳入五门禁 QA）；
  - `P002` 系统图升级为动态 N 模块自动排布（支持 5/6/7 模块自适应宽度与双路 DALI 端口 0.00mm 自动对准，且 `n_dr==0 && n_ch==0` 时不再虚构普通开关灯，支持 `rgbw_led_drivers` 显示）。
- **布线间距与 CAT6 清晰度加固 + 检修口极简分区规范**：
  - `scx_project_runner.py` 将 P003 `CAT6` 六类网线与图例升级为高亮青色（ACI `4`、`ltscale=0.85`、`cw=30.0`），彻底解决黑底 CAD 下暗淡难辨的问题；
  - `scx_auto_router.py` 的 `auto_route_star_planar()` 加大 `<=3` 路同侧出线间距至 `>=155mm` 并启用 `halo=1` 走线避让，消除平行 DALI 干线近距重合；
  - `SKILL.md` / `drawing-rules.md` 明确 100–160㎡ 普通住宅检修口按东西/南北分区精简为 **2 个（`K1–K2`）**。

## [v3.3.1] - 2026-12-13

- **每次使用前自动核对云端仓库版本并原地更新（`setup.sh --check-update`）**：
  - `setup.sh` 新增 `--check-update` 启动前自检模式：自动 `git fetch origin` 对比本地与云端版本号/提交（支持 8 秒超时断网降级不阻塞离线工作）；若云端有更新且本机工作区干净，自动执行 `git pull --ff-only` 与跨客户端 Skill 同步，并提示 Agent 重读最新 `SKILL.md` 与图鉴后再开始画图；若研发仓本地有未提交改动则安全跳过不覆盖；
  - `SKILL.md` 与分发 `AGENTS.md` / `README.md` 将 `bash "<REPO_DIR>/setup.sh" --check-update` 列为第 0 步强制红线。
- **47 块合一母版升级（新增 3 款常用 DIN 导轨模块）**：
  - `engine/scx_custom_symbols.py` 参照实机产品外观矢量自绘并入库 3 个标准导轨块：`SCX_MOD_ABB_DALI`（ABB `DG/S 2.64.1.1` 4P 双通道 DALI-2 网关，带标志性红条与 A/B 端子）、`SCX_MOD_HDL_GWASC`（HDL `M/GWASC.1` 2P 纤薄 KNX/LAN/双485 网关）、`SCX_MOD_ZHONGHONG_VRF`（中虹 6P `KNX VRF` 中央空调温控器，含状态屏与多针端子排）；
  - 重烤 `templates/rigvon_scx_standard.dwg` 为 **47 块零缺陷母版**，同步更新 `templates/scx_native_blocks.json` 与 5×9 全满图鉴 `scx_symbol_catalog.png`。
- **窗帘电机贴窗帘盒左/右端墙角 + 直线灯带物理端点硬吸附与防共线压红线**：
  - `SKILL.md` / `drawing-rules.md` 写入窗帘电机硬规范：严禁放窗户正中，必须按方案遮阳图紧凑落位于窗帘盒左端（`rot=pi`）或右端（`rot=0`）贴侧墙角；
  - `scx_project_runner.py` 新增 `_resolve_led_start_pt()` 强制所有非闭合直线灯带的 `RVV 3*0.75` 三芯回路线与起端天蓝圆点落于物理端头（`p1`/`p2`），杜绝接在线段中间；
  - `scx_auto_router.py` 的 `auto_route_p006_loops()` 新增 `_led_collinear_overlap_len()` 直线灯带共线惩罚，三芯线全部垂直切入灯带端头、彻底不压红线。
- **Mac AutoCAD 外来 DWG 弹窗自动放行 + 系统图与 P009 细节抛光**：
  - `autocad-mac-mcp/server.py` 升级 `_dialog()` 同时识别 `AXDialog` 与顶层 `AXStandardWindow` 模态窗，打开天正/浩辰/中望等非 Autodesk DWG 弹出「打开 - 外来 DWG 文件」时自动点击「继续打开 DWG 文件」；
  - `scx_project_runner.py` 的 P002 支持 `dual_ch_single_dali_module`（单台双通道 DALI 网关同时引出两路 DALI 总线）、`dr_relay_count=0`（面板继电器开闭灯自适应文案）与长型号字高适配；P009 移除与原生 `CAT6_LINE` 线型重叠的冗余中点文字并自动隐藏 `0` 数量无线监控图注。

## [v3.3] - 2026-12-13

- **全套 1/2/3/4/6/8 键正方形 KNX 智能面板重绘 + 44 块母版升级**：
  - `engine/scx_custom_symbols.py` 参照 86 型金属边框智能面板产品风格，统一重绘 6 款 **1:1 完美正方形（`120×120`）** 面板图块：`SCX_KNX_PANEL_1`（1键）、`SCX_KNX_PANEL_2`（2键）、`SCX_KNX_PANEL_3`（3键）、`SCX_KNX_PANEL_4` / `SCX_KNX_PANEL`（4键）、`SCX_KNX_PANEL_6`（6键）、`SCX_KNX_PANEL_8`（8键，告别旧版 160×120 宽长方形），包含外金属框、左右侧青蓝微光灯条、内凹面板框、精准按键分格及居中微指示条；
  - 全部 44 个图块已永久烘焙入 `templates/rigvon_scx_standard.dwg`，并同步更新 `templates/scx_native_blocks.json` 与 `skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`；
  - `scx_project_runner.py` 升级 P002 系统图、P003 左侧图例及平面布点，全面原生支持 `1/2/3/4/6/8` 键面板动态匹配与等距防挤排版。
- **智能面板 0.0 mm 严格紧贴墙面吸附（Wall-Flush Snap）**：
  - `extract_orig_dwg.py` 在 `<name>_meta.json` 中新增独立 `wall_segments`（仅结构墙/柱图层）；
  - `scx_project_runner.py` 新增 `_snap_panels_to_walls()`：支持 `wall_x`/`wall_y` + `wall_side` 精确指定或 `snap_to_wall: true` 自动吸附，按实际出图比例将每块壁装面板背面外框 `0.00 mm` 严丝合缝紧贴所在房间的室内墙面或柜面，彻底消除骑墙与浮空偏移。
- **缺省图标「先询问、后按风格矢量自绘」规范写入 Skill**：
  - 明确面向 Antigravity / Codex 等高阶模型的扩展协作协议：遇到母版图块库暂未收录的新产品/新模块图标时，先主动询问用户是否需要按沈晨笑标准版矢量风格现场自绘，经确认后按 1:1 原点居中与规范色系编写原生 `BLOCK` 并无缝纳入六门禁流水线。

## [v3.2] - 2026-12-13

- **全量落地 60 射灯外部实战测试 15 项缺陷与新特性（`#01–#15`）**：
  - **P0 级严重问题根治（`#01–#04`）**：
    - `#01`：`scx_project_runner.py` 在 `orig_center` 缺省或为 `[0,0]` 时自动回退读取 `meta_json["orig_center"]`，并在 `cad_engine.py` 新增实机 **Gate 6（`verify_extents` / `EXTMIN & EXTMAX`）** 阻断底图漂移；
    - `#02`：`cad_engine.py` 重写 `flush()`，改为逐行输出至多行 staged `.lsp`（`~/.acmcp/stages/_flush_all.lsp`）并单次 `(load ...)`，彻底根除 44KB 单行拼接引发的 120s 假死超时；
    - `#03`：`scx_auto_router.py` 升级为**非均匀精确端口注入正交网格** + 2 点/3 点直连快路径 + `remove_collinear_hairpins()` 与 `straighten_terminal_jogs()` 后处理，并在 `scx_builder.py` 新增 `find_terminal_doglegs()` 检测（实测 60 射灯全 10 页末端波折 `0` 处）；
    - `#04`：`extract_orig_dwg.py` 与 `scx_project_runner.py` 取消 P008 天花底图亮黄 `ACI 40` 硬编码（`_ensure_thin_base_lsp()` 同步清洗旧提取文件），P008 统一采用灰阶天花底图 `SCX_BASE_CEIL_GREY`。
  - **P1 级布线与门禁升级（`#05–#09`）**：
    - `#05`：`auto_route_star_planar()` 同侧多路端口按目标相对机箱方位角单调排序，消除出箱口交叉与大绕远；
    - `#06`：`OrthogonalGridRouter` 连续障碍膨胀加密安全余量 + KNX 自由边自动试探，杜绝紧邻检修口擦边压设备；
    - `#07`：`auto_route_p006_loops()` 改为曼哈顿距离**由短到长**布线、单边超 4 路自动收窄间距并多侧溢出防穿心（实测单检修口 7 路 0 交叉 0 穿心），且 `chandeliers` 兼容 `{"pt": [x, y], "hatch": "K4"}`；
    - `#08`：`find_ortho_crossings()` 新增**单条多段线 180° 共线自重叠**硬拦截；P005 首灯落入检修口边宽内直接对齐出线取消微台阶，并对倾斜天花行做 `<=44mm` 平滑与末灯防折返；
    - `#09`：P007 木作灯带默认复用 P006 无交叉回路布线器，自动补齐 `K1..Kn` 检修口、`SCX_LED_START_DOT`、天蓝色 `RVV 3*0.75` 回路线、图例、离线预览 `preview_P007.png` 与五门禁质检（支持 `wood_loops: false` 关闭）。
  - **P2 级提取器与体验优化（`#10–#13`）**：
    - `#10`：`extract_orig_dwg.py` 新增 `--crop-walls` 自动裁外图框、`--exclude-layers` 剥旧图标层、展开几何中心归窗（修复远程基点块漏检），并同步捕获 `IMAGE / OLE2FRAME / SPLINE / ELLIPSE / HATCH / SOLID` 写入 `candidates.json["other_objects"]` 防止室外 PoE 监控等图片图标静默蒸发；
    - `#11`：P002 系统图动态省略 `4键面板×0` 及数量为 `0` 的窗帘电机类型，并自动收齐 EIB 横总线末端；
    - `#12`：P008 `draw_p008_auto_dims()` 增加实墙线段遮挡校验杜绝跨房间标注，并对 `<350mm` 超近双灯数字错层防挤；
    - `#13`：`scx_project_runner.py` 新增 `--no-pdf` 参数（仅出可编辑 `.dwg` + 实机 Gate 6 核查）；`setup.sh` 检测到已有 `~/.codex/config.toml` 路径变更或缺少 `--python ">=3.11"` 时自动备份并原地更新。
  - **新特性落地（`#14–#15`）**：
    - `#14`：新增 **`--keep-orig-icons` 模式**（`extract_orig_dwg.py` 量测原图标外框 + `scx_project_runner.py` 保留原图设备图标样式与位置，仅叠加六门禁零交叉零波折布线与 P000/P001/P002）；
    - `#15`：新增按需专页 **「网络与监控弱电布线图」（`P009`，有插座图顺延 `P010`）**：`auto_route_network_balanced()` 从弱电机柜左/下/右三面均衡拉出 `CAT6 六类网线`（接入吸顶 AP / 室外 PoE 监控 / 智能机柜并沿线标注），室内无线监控仅标 `预留220V电源`，全点位加 `r=480mm` 红圈高亮定位并纳入五门禁 QA 与 `preview_P009.png`。

## [v3.1] - 2026-12-13

- **全面落地两台外部 Mac（Codex + 豆包桌面端）实战外测复盘修复**：
  - **新增全自动零交叉避障正交布线器（`engine/scx_auto_router.py`）**：
    - `OrthogonalGridRouter`：网格对齐外向设备端口 + 强障碍避让 + 已走线槽独占 + 零自交正交 A*；
    - `auto_route_star_planar`（P003 DALI 与 P004 照明电源，支持与 `BVR4`/`CAT6` 协同避让）、`auto_route_knx_hand_in_hand`（Prim MST + 正交 A* 保证 100% 连通零交叉）、`auto_route_p005_lighting`（多候选防 180° 折返双线蛇形 + 多检修口跨区自动换区，50 射灯实战 `0.12s~1.00s` 通过全门禁）、`auto_route_p006_loops`（网格错开多侧端口独立回路）。
  - **三门禁升级为「五门禁硬质检」（`engine/scx_project_runner.py`）**：
    - 新增 **Gate 4（100% 工程覆盖率）**：强制校验 P005 每只射灯/格栅灯距橙线 `<=25mm`（实测立即拦截旧方案 44 只漏接灯具）、P003 全部 KNX 设备连通 `SMART_BOX`、每个检修口均获供电与 DALI、P006 全部灯带与吊灯均有回路；
    - 新增 **Gate 5（布局完整性）**：全局校验强电箱/智能机箱/弱电箱与同页设备严禁坐标重叠，且所有设备严格落在安全 A3 画布区 `X∈[6600,23200], Y∈[800,18500]` 内不压标题栏/图例。
  - **底图提取与矢量定位升级（`engine/extract_orig_dwg.py` + `engine/cad_engine.py`）**：
    - 修复原提取 LSP 缺失 `(ssadd (entlast) _base_ss)` 导致首次出图 0 墙体的缺陷，并在 `cad_engine.py` 增加 `entnext _prev_last` 双保险；
    - 增加 1 层嵌套 `INSERT` 图块展开，同时导出 `<name>_candidates.json` 提供原图块与圆灯孔精确相对坐标。
  - **排版与图纸完整性修复（`engine/scx_project_runner.py`）**：
    - **P001**：按 `scx_native_blocks.json` 实测真实模块宽度动态计算 DIN 步距并自动 1→2→3 排换行，彻底根除 12 路执行器等宽模块互相重叠或冲出机箱边框；
    - **P002**：动态隐藏数量为 `0` 的空负载圆圈，原生支持 4/6/8 键面板分项标注；
    - **P003–P008**：新增 `_compute_auto_fit()` 自动居中缩放底图与点位，彻底杜绝户型冲进右侧标题栏；
    - **P008**：新增 `draw_p008_auto_dims()` 自动生成灯具间距与靠墙定位尺寸标注（ACI `44`）。
  - **新 Mac 兼容性与 MCP 弹窗加固（`autocad-mac-mcp/server.py` + `setup.sh` + `SKILL.md`）**：
    - `setup.sh`、`SKILL.md` 与所有 `uv run` 命令强制加 `--python ">=3.11"`，根治新 Mac 默认 Python 3.9.6 解析 `mcp>=1.2` 失败；
    - `server.py` 的 `_dialog()` 显式忽略 macOS 15/26/27 屏幕共享悬浮胶囊 `WindowSharingSessionButton`，彻底消除假模态弹窗导致的 `TimeoutError`；
    - `SAFE_DIALOGS` 新增国内装修/天正 DWG 常见弹窗白名单（`不支持的对象` / `未找到参照` / `未解析的参照`）；
    - `SKILL.md` 与分发 `AGENTS.md` 明确封杀绕过引擎自写 `ezdxf`/`AcCoreConsole` 重绘假 `SCX_*` 块与设 `FILEDIA = 0`。

## [v3.0.1] - 2026-12-12

- **补全跨 Agent 防迷路安装、复用与原地更新 SOP（基于豆包桌面端实测反馈）**：
  - 在 `SKILL.md`、分发仓 `README.md`、`AGENTS.md` / `CLAUDE.md` 明确写入：
    1. **先查后装、严禁重复克隆**：检测本机是否已有 `~/rigvon-cad-automation` 或已安装 Skill，已有就直接用，不再乱克隆第二份；
    2. **强制固定永久安装目录 `~/rigvon-cad-automation`**：严禁克隆进 `~/Doubao/chats/...` 或 `/tmp/...` 临时对话目录导致删对话失效；
    3. **明确原地版本更新流程**：给出可一键复制发给 AI 的原地更新提示词与 `cd ~/rigvon-cad-automation && git pull --ff-only && ./setup.sh` 命令；
    4. **终端直跑免卡原生 MCP**：明确告知豆包等无自动 MCP 配置文件的客户端可直接跑 5 步命令行脚本驱动 AutoCAD。

## [v3.0] - 2026-12-12

- **研发库与同事分发库彻底分离**：
  - 研发环境单独保留开发历史、项目脚本和发布工具。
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

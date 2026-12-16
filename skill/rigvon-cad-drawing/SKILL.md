---
name: rigvon-cad-drawing
description: 按照“睿光智能”绘图规范（沈晨笑标准版 v3.3.4）在 Mac 版 AutoCAD 2024/2025/2026 中自动生成可编辑 CAD 施工对接图（保存为 `（项目名称）KNX智能施工图.dwg/.pdf`）。当用户要求绘制或修改睿光智能 KNX/DALI/灯光/窗帘/电箱/网络监控/插座/施工对接图、使用睿光 CAD 模板出图、保留原图图标叠布线、或批量生成模块排布图/系统图/平面布线图时必须使用本技能，并严格走 49 块母版（含 1/2/3/4/6/8 键正方形面板与 ABB/HDL/中虹/惠风K19/Thinka 导轨模块）、面板 0mm 贴墙吸附、窗帘电机贴窗帘盒左/右端墙角、RGBW 彩光五芯线与 220V 独立设备预留强电、动态块隐藏图元过滤、P008 原生可编辑 `睿光标注`（洋红 ACI 220 + 固定短延伸线 + 闭合全墙到墙链 + 吊顶内框居中基准 + 1:1 真实毫米防比例放大）、缺省图标先询问后按风格矢量自绘并回传云端、非均匀精确网格零波折布线器与六门禁硬质检。
---

# 睿光智能 CAD 施工对接图 Skill（沈晨笑标准版 v3.3.4 — 通用分发生产版）

> **更新日期**：`2026-12-16` ｜ **仓库根目录**：`<REPO_DIR>`（由 `./setup.sh` 自动绑定本机路径）

---

## 2026-12-16 离线预演与交付前核对

- **实机互斥**　首次勘察 DWG、正式出图或进行任何依赖 AutoCAD 的操作之前，先确认用户另一端空闲并按协作协议持有独占锁。离线预演通过仅表示本次已执行的检查符合条件。首轮隔离副本完成错图、存盘与第 9 种线型验证。写入前仍须复核目标路径、任务归属、存盘及关图结果。新版先暂存整批，校验后逐个切换。实机复验仍使用全新隔离目录。
- **输出与归属**　两端在研发仓内默认使用 `项目输出/<项目名>`。新项目显式指定 `outputs.dir` 时也放在该目录下。已有显式目录继续生效，通用分发版缺省使用 `./outputs`。旧成品缺少归属记录、同名项目冲突或人工改过成品时，先保留原件并换用空目录。出现 `.scx-pending.json` 时停止，按记录对照 `.scx-previous` 与当前文件逐项核实后恢复，禁止直接删除记录重跑。
- **加载目录**　临时 AutoLISP 文件只放在 `~/.acmcp` 直属目录。新机先确认该目录归本人且在 AutoCAD 的 `TRUSTEDPATHS` 内。需调整时须先获准并独占实机，勿降低 `SECURELOAD` 或信任整个项目目录。
- **预演凭据**　按 `previews.json` 检查启用页。封面、柜体和系统图是示意预览，不能替代真实 PDF。五门禁清零、底图来源校验通过且 P008 严格复算一致后才生成 `preview.sha256`。出现 `F04 DIAGNOSTIC ONLY` 时预览图仅供排查，即使退出码为 0 也不能进实机，项目、图签日期、底图、路径点列、标尺、引擎或母版变化后重新执行 `--preview-only`。局部选页、`--force` 和 `--no-pdf` 的实机输出仅放入独立草稿目录。
- **底图证据**　使用第 3 版缓存记录（含块基点、图层继承和圆弧展开修正），按页核对平面和天花的配准提示、裁剪与丢失清单。旧缓存须经允许后重新提取。灰阶脚本限提取器生成的数据格式。启用 `--keep-orig-icons` 要逐设备核对可见图标，几何候选不能证明型号。检查 AP 和 PoE 端口时区分设备本体、文字留白和高亮圈。
- **旧项目迁移**　生产使用新提取的 DWG 全文件摘要、TSV、聚类、灰阶文件与元数据。失效时停止，确认后从原图在新目录重新提取。旧 TSV 仅用显式 `--tsv` 与独立输出目录离线复核。只有人工核对过的旧墙线才可设 `bases.plan.walls_confirmed` 或 `bases.ceil.walls_confirmed` 为 true，此选项不能替代生产缓存校验。
- **配置和布线**　先检查设备及回路报错中的字段路径。直线灯带手工接线必须落在端点，共用端点用 `device_id` 指定目标。KNX 允许机箱多支路与实际底盒端子无环分支，禁止悬空 T 接、环路、重边和自环。已审核的路径在 `routes` 固化。自动 KNX 同分候选按名称排序，旧项目重算后核对完整点列、线长和告警。局部页只作局部复核。
- **设备与负载**　P001 与 P002 共用 `cabinet.modules` 或分排清单。给模块填写唯一 `id`，在 `system_diagram.cabinet_modules_p002` 里按展示顺序引用柜内模块 ID。旧标签可继续使用，出现 `SYSTEM REVIEW` 要核对角色、数量和端口。无实物时只按显式 `reserve_dali`、`reserve_curtain_motor`、`reserve_panel_keys` 画预留。
- **开闭与彩光**　`dr_relay_count` 缺省时按机柜 DR 模块计数。无模块且有吊灯时标为控制待定，明确填 0 表示面板控。`leds_ceiling[].cores=5` 单独计入 RGBW，和木作灯带、普通吊顶灯带、吊灯分别核对。未指定驱动数量时按每条灯带一驱估算，按实际分组填写 `rgbw_led_drivers`、`ceiling_led_drivers`、`wood_led_drivers`。有五芯灯带时 RGBW 驱动数不得为 0。
- **预演报告**　五项硬检查外，单独读 `P003_CROSS_SYS` 和 `Terminal Doglegs` 提示并逐点复核。P003 至 P007 的检修口编号在图块外另行排版，请在实际 PDF 核对编号与红色 K 的对应关系及周边线路。P008 核验失败也会尝试保存诊断图。即使有 PNG，仍须核对退出码与各项报告。P008 演示缺墙显示 `NOT_EVALUATED`，未选页或无灯显示 `SKIP`。真图无可靠墙线、无尺、零锚、重复灯位、断框或漏标均须先修正。
- **P008 复核**　有灯且选页时检查 `P008 PASS`。如同时出现 `P008 REVIEW`，仅表示离线预演可继续。按灯位索引复核 34 mm 内视觉合排、单侧链、嵌套内框、成对窄槽及墙与内框混用，按标尺索引复核 `partition_end`。视觉合排仍按 34 mm 分组，坐标有差异时补独立尺寸。共同双线隔墙、结构墙角和短墙端面分别标为 `shared_partition`、`structural_corner`、`structural_cap`。手动 `plan_scale` 超过 1 时，改为 1 或启用 `auto_fit`。`text_overlaps` 估算尺寸文字之间的相交，`line_text_hits` 估算尺寸线或延伸线与文字相交。两项均须结合打印结果复查。正式成图仍需核实双轴精确定位、主链两端闭合和墙面来源。
- **DALI 线缆**　P003 图例为「Dali通讯主线 RVVSP 2*1.5」。P002 和 P005 支线为 `RVVP 2*0.75`。生产母版已载入 9 种线型。P003 主线使用 `RVVSP2X1_5_LONG`，P005 实体和图例线段使用 `RVVP2X0_75_LONG`。交付前放大 PDF 核对实体、图例和线上文字。

## ⚠️ 最高优先级红线（任何 AI Agent 严禁违反）

无论你是 **Codex、Antigravity、Claude Code、Cursor 还是豆包/Trae 等助手**，接到安装、更新或画图任务时，以下规则为绝对红线：

0. **启动前自动核对云端版本（有新版先更新）、严禁重复克隆、终端直跑、强制 Python 3.11+**：
   - **每次画图/修改图纸前必做云端版本核对（v3.3.1 铁律）**：在开始第 1 步勘察前，**必须先运行** `bash "<REPO_DIR>/setup.sh" --check-update` 自动对比本地与云端 GitHub 仓库（`origin/main`）版本；若发现云端有更新且工作区干净，自动原地拉取（`git pull --ff-only`）并同步本机 Skill，**更新后重新读取最新 `SKILL.md` 与 `scx_symbol_catalog.png` 再开始画图**（若离线或开发仓有未提交改动则安全跳过不破坏工作区）。
   - **日常画图直接用本机已装好的 `<REPO_DIR>`**：只要你已经读到本 `SKILL.md`，说明本机已经安装完毕！**严禁**再次 `git clone` 新副本，**严禁**克隆进 `~/Doubao/chats/...` 或 `/tmp/...` 等临时对话目录（新电脑首次安装必须固定克隆到 `~/rigvon-cad-automation`）。
   - **手工全量原地升级**：如需强制刷新线型与 MCP 配置，进入已有 `<REPO_DIR>` 执行 `git pull --ff-only && ./setup.sh` 并核对 `CHANGELOG.md` 最新日期。
   - **豆包等无原生 MCP 配置文件的客户端可直接终端出图**：核心 5 步脚本通过命令行直接驱动 AutoCAD，无需等待客户端手动配好对话内原生 MCP。
   - **所有 `uv run` 必须显式带 `--python ">=3.11"`**：防止在默认 Python 3.9.6 的新 Mac 上解析 `mcp>=1.2` 失败。
1. **严禁手搓画图、严禁绕过引擎自写 `ezdxf` / `AcCoreConsole` 重绘母版块；缺省图标须「先询问、后按风格矢量自绘」**：
   - **绝对禁止**在空白图或客户原始 `.dwg` 里直接用 `LINE`/`CIRCLE`/`RECTANGLE`、`autocad_draw` 或自写 `ezdxf` 脚本手画图框、标题栏、图例或已内置的母版图块！
   - 必须基于内置 **49 块** 的母版 `<REPO_DIR>/templates/rigvon_scx_standard.dwg`（含全新 `1/2/3/4/6/8` 键统一 `120×120` 正方形 86 型金属边框面板 `SCX_KNX_PANEL_1/2/3/4/6/8` 及 `ABB DG/S 2.64.1.1`、`HDL M/GWASC.1`、`中虹 KNX VRF`、`惠风 K19`、`Thinka KNX-HKV1.2` 导轨模块），通过统一引擎 `<REPO_DIR>/engine/scx_project_runner.py` 生成全套图纸（若客户要求保留原图自带图标，加 `--keep-orig-icons` 参数）。
   - **新设备 / 缺省图标「先询问、后按风格矢量自绘，并自动入库同步云端」协议（v3.3.2 团队共享图块库铁律）**：当客户方案中出现当前 49 块母版图鉴（`scx_symbol_catalog.png` / `scx_native_blocks.json`）尚未收录的新产品、新型面板或新模块时：
     1. **严禁**拿无关旧图标凑合、默默省略，或未经同意擅自造新样式；
     2. **必须先主动询问用户**：“当前图块库暂未收录 `<设备名/型号>`，是否需要我按照沈晨笑标准版矢量风格为您现场绘制原生 CAD 图块并纳入本次图纸及云端母版库？”；
     3. **用户确认需要后**，严格按照本库风格（1:1 真实毫米比例、原点 `(0,0,0)` 居中、外框与细部层级分明、对应标准 ACI 色系、正方形 86 型面板保持 1:1 正方形外观）写入 `engine/scx_custom_symbols.py`，更新 `engine/scx_template.py` 的图块清单及配套数量校验。`scripts/bake_scx_template_v3.py --dry-run` 只检查资源。获得实机授权且确认空闲后，在独占锁下用 `--stage <全新目录>` 生成隔离候选。核对 49 块实测值、空模型重开、线型、PDF、图鉴与摘要，若新增块须按变更后的清单验收。另行确认后用 `--promote <同一目录>` 整套更新，遇未完成事务先核对备份及恢复记录。同步更新 `SKILL.md` 图块数与 `CHANGELOG.md`（写明 `YYYY-MM-DD` 日期）并执行 `./setup.sh --sync-skill`；
     4. **项目收尾必须同步新图块到云端 GitHub 仓库（确保全团队下次复用免重画）**：推送前先执行 `git status` 严格确认**仅含通用母版/图块/引擎/文档文件，绝不夹带任何客户 `.dwg`/`.pdf`/`workspace_data/`/`outputs/` 文件**；若本机有写权限则经用户确认后立即提交推送至云端（开发源仓须同步运行 `scripts/publish_dist.py` 发布公开分发仓）；若同事本机为只读克隆权限，则自动生成脱敏 PR 或补丁包交由管理员合入云端。
2. **严禁盲猜坐标、严禁漏查非标准对象（`IMAGE / OLE2FRAME / SPLINE`），智能面板必须 0.0 mm 严格紧贴墙面**：
   - 拿到客户原始装修 `.dwg` 后，**必须先运行 `engine/extract_orig_dwg.py`**（可加 `--crop-walls` 自动裁掉客户 35m 外图框、`--exclude-layers` 剥离旧图标层、`--keep-orig-icons` 量测原图标真实外框），自动导出 `wall_segments` 墙体线段表。
   - **面板 0.0 mm 紧贴墙面铁律（Wall-Flush Snap）**：所有壁装智能面板（1/2/3/4/6/8 键）**严禁浮空偏离墙面或骑在墙体中心线上**！在 `project_spec.json` 的 `panels[]` 中必须填写精确墙面基准（`"wall_x": <墙内面X>, "wall_side": "W"|"E"` 或 `"wall_y": <墙内面Y>, "wall_side": "S"|"N"`，或 `"snap_to_wall": true`），由引擎按实际 `plan_scale` 自动将面板背面外框 `0.00 mm` 严丝合缝紧贴所在房间的室内墙面或柜体立面。
   - **窗帘电机贴窗帘盒左/右端墙角铁律**：所有开合帘/卷帘/升降帘电机**严禁摆放在窗户正中央或房间空白处**！必须对照方案遮阳点位图（优先贴近预留插座与侧墙），将电机头紧凑落位在窗帘盒**左侧或右侧墙角端**（靠左端侧墙时 `rot = pi`、靠右端侧墙时 `rot = 0.0`，双轨两电机紧贴窗洞边线并排落于窗帘盒内，中心距约 `170–190mm`）。
   - **检修口极简分区 + RGBW 五芯线 + 独立 220V 预留强电**：普通 100–160㎡平层检修口优先按西/东分区精简为 **2 个（`K1–K2`）**（大平层 3–4 个），避免盲目堆砌造成平行干线拥挤；RGBW 彩光灯带在 `leds_ceiling` 中标 `"cores": 5` 自动绘制洋红五芯线（`RVV 5*1.0`）与独立图例；iPad 上墙 / HomePod 吸顶等纯 220V 设备写入 `aux_220v_devices`，在 P003 不挂 KNX 总线、在 P004 由强电箱独立引出 220V 强电预留线。
   - 读图核对 `plan_grid.png` / `ceil_grid.png` 及 `<name>_candidates.json`（含 `inserts`、`circle_lights` 和 **`other_objects`**，杜绝室外 PoE 监控等 `IMAGE`/`OLE2FRAME` 图标静默丢失！）。
3. **布线默认留空 `"routes": {}` 交给内置非均匀精确网格自动布线器**：
   - v3.2 内置 `<REPO_DIR>/engine/scx_auto_router.py`（精确端口坐标注入非均匀网格 + 末端波折拉直 + 方位角单调星型扇出 + 短回路优先多侧溢出 + P005 零 180° 自重叠双线蛇形 + P009 三面均衡 CAT6 网络布线），60 射灯 10 页全套图纸可在 `<0.3s` 内自动算出 **0 交叉、0 波折** 路径；**禁止**浪费时间手写多轮 `refine_routes*.py` 猜坐标！
4. **严禁跳过五门禁离线预演 + 实机 Gate 6 范围核查**：
   - 向 AutoCAD 写入前，**必须先运行 `scx_project_runner.py --spec <spec.json> --preview-only`**，确保五项硬质检全为 **`0 / 0 / 0 / 0 / 0`**（交叉含单线 180° 自重叠 / 线与非目标设备重叠 / 端点缝隙 `<=4mm` / 100% 覆盖含 P005 射灯、P007 木作回路与 P009 网线 / 电箱不堆叠不越框）且末端波折告警为 `0`，并目视检查 `preview_P003..P009.png`；
   - 实机成图采用多行 staged `.lsp` 单次 `(load)`（1000+ 图元约 3 秒写入，彻底杜绝 44KB 单行超时），并强制过 **Gate 6（实机 `EXTMIN / EXTMAX` 边界门禁）** 杜绝底图漂移。
5. **严禁未做视觉复检即交付；成品文件名严格统一为 `（项目名称）KNX智能施工图`（v3.3.3 铁律）**：
   - 所有最终保存的图纸文件**统一命名**为 **`<项目名称>KNX智能施工图.dwg`**（及按需导出的 **`<项目名称>KNX智能施工图.pdf`**，去除项目名内部多余空格与路径非法字符，**不加**拼音 slug 前缀或 `_沈晨笑标准版` 后缀）；
   - AutoCAD 生成结束后（若只需 DWG，`--no-pdf` 写入独立草稿，须单独验收），必须目视确认关键页无误后再交付（尤其核对 **P008 灯具定位图**：原生可编辑 `睿光标注` 洋红 `ACI 220` 标尺、`DIMFXLON=1` 固定短延伸线、闭合「墙→灯→灯→对墙」连续链、吊顶内框居中基准、1:1 真实毫米无比例放大、100% 全部射灯零漏标零压字；以及底图动态块无多态重影）。
6. **Mac AutoCAD 铁律**：保持 **`METALMODE = 1`**（禁止设 `0` 导致缩放汉字乱码）；**严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA = 0`**；不要用命令行 `_.-INSERT` 插块。

---

## 核心资产位置（全自包含、零外部缓存依赖）

- **49 块合一空白母版**（永久烘焙 24 原生块 + 25 自定义块含 1/2/3/4/6/8 键正方形面板与 ABB/HDL/中虹/惠风K19/Thinka 模块、13 个 `SCX-*` 图层、9 种线型）：`<REPO_DIR>/templates/rigvon_scx_standard.dwg`
- **49 图块实测精确尺寸元数据**：`<REPO_DIR>/templates/scx_native_blocks.json`
- **49 图块 + 9 线型可视化图鉴（开始画图前必看）**：`<REPO_DIR>/skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`
- **9 种线型源定义（与生产母版一致）**：`<REPO_DIR>/templates/rigvon_scx.lin`
- **5 个通用核心生产模块**：
  - 原图勘察与 0.05mm 细底图提取器（含 `--crop-walls` / `--exclude-layers` / `--keep-orig-icons` / 远程基点块归窗 / 动态块 `DXF 60=1` 隐藏图元自动过滤防多态家具重影 / `IMAGE & OLE2FRAME` 捕获）：`<REPO_DIR>/engine/extract_orig_dwg.py`
  - 非均匀精确网格零波折自动布线器：`<REPO_DIR>/engine/scx_auto_router.py`
  - 配置驱动一键成图引擎（自动回退 `orig_center` + Gate 6 + 成品统一命名 `（项目名称）KNX智能施工图` + 严禁放大底图比例 `plan_scale<=1.0` + P001 真实宽度换行 + P002 零数量动态清理 + P003 跨系统交叉检测 + P007 木作回路 + P008 原生 `睿光标注` ACI 220 闭合墙到墙/吊顶内框双轴标尺 + P009 网络监控专页 + `--keep-orig-icons` + `--no-pdf`）：`<REPO_DIR>/engine/scx_project_runner.py`
  - 底层画图与几何避障库（多行 staged `.lsp` `flush()` + 单线 180° 自重叠拦截 + 微型波折检测）：`<REPO_DIR>/engine/scx_builder.py`、`engine/cad_engine.py`
  - 180/450 DPI 视觉质检渲染器：`<REPO_DIR>/engine/qa_render.py`
- **标准配置模板**：`<REPO_DIR>/examples/project_spec.example.json`
- **完整绘图规则细则**：`<REPO_DIR>/skill/rigvon-cad-drawing/references/drawing-rules.md`
- **Mac AutoCAD 2026 右侧灰块守护程序**：`<REPO_DIR>/tools/autocad_viewport_guard/install.sh`

---

## 强制执行流程（任意新客户项目）

### 第 0 步：自动核对云端版本（有新版本先更新）
每次启动新画图或改图任务时，先执行一键云端版本核对与安全原地更新：
```bash
bash "<REPO_DIR>/setup.sh" --check-update
```
- 若输出 `[UPDATED]`，说明云端已发布新版并自动同步至本机 Skill，**立刻重新读取最新 `SKILL.md` 与 `scx_symbol_catalog.png`** 后再进入第 1 步；
- 若输出 `[OK]`（已是最新）或离线 `[WARN]`，直接进入第 1 步。

### 第 1 步：看标准图鉴 + 勘察客户原始 `.dwg`
先读图查看 `<REPO_DIR>/skill/rigvon-cad-drawing/references/scx_symbol_catalog.png` 与 `<REPO_DIR>/examples/project_spec.example.json`，再运行原图勘察：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --inspect "<客户原始.dwg>" --out-dir "<项目工作目录>/extracted"
```
查看生成的 `dwg_overview_clusters.png` 与 `clusters.json`，确定**平面图**与**天花图**对应的 Cluster 编号。

### 第 2 步：提取 0.05mm 极细灰阶底图 + 生成坐标网格图与全量候选点表
分别提取平面图（`plan`）与天花图（`ceil`）；若原图自带超大旧图框加 `--crop-walls`，有旧图标干扰层加 `--exclude-layers "层名1,层名2"`，客户要求保留原图图标样式时加 `--keep-orig-icons`：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --extract "<客户原始.dwg>" --cluster <平面ClusterID> --name plan --crop-walls --out-dir "<项目工作目录>/extracted"

uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow python3 "<REPO_DIR>/engine/extract_orig_dwg.py" \
  --extract "<客户原始.dwg>" --cluster <天花ClusterID> --name ceil --crop-walls --out-dir "<项目工作目录>/extracted"
```
打开 `plan_grid.png` / `ceil_grid.png` 与 `*_candidates.json`（务必核查 `inserts`、`circle_lights` 与 `other_objects` 中的监控/网络点位）以及方案 PDF，核对 BOM、图页范围（有网络监控配 `"network"` 自动出 `P009`，有插座配 `"sockets"` 自动顺延 `P009/P010`）与 `(rx, ry)` 坐标。

### 第 3 步：填写 `project_spec.json` 并运行离线自动布线预演 + 五门禁质检
复制 `<REPO_DIR>/examples/project_spec.example.json` 为 `<项目工作目录>/project_spec.json` 后，先删除示例中的 `outputs.dir` 或将其改到本项目专属目录，再填入真实设备坐标。新项目自动布线时 `routes` 留空 `{}`，旧项目保留已核准的手工路线，`bases.*.orig_center` 可省略（v3.2 自动从 `meta_json` 回退读取真实世界原点），运行离线预演：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 "<REPO_DIR>/engine/scx_project_runner.py" \
  --spec "<项目工作目录>/project_spec.json" --preview-only
```
启用保留图标时，预演与实机两条命令都要加 `--keep-orig-icons`。确认五门禁全零（`0 / 0 / 0 / 0 / 0`），逐项核对 `Terminal Doglegs <85mm` 和跨系统交叉提示，逐张检查本次预览。P008 单独读尺寸报告，先核对所有 `REVIEW`，勿以布线图代替尺寸验收。

### 第 4 步：AutoCAD 实机批量成图 + Gate 6 核查 + 导出合并 A3 PDF
五门禁全零、提示与 P008 已核实且实机条件满足后执行正式成图（`--no-pdf` 仅存草稿，`--keep-orig-icons` 必须与预演一致）：
```bash
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow python3 -u "<REPO_DIR>/engine/scx_project_runner.py" \
  --spec "<项目工作目录>/project_spec.json"
```

### 第 5 步：双门禁视觉验收后交付
按本批页清单逐张核对 `*_qa/P000_full.png` 至末页及对应的 `zoom_*.png`：
- 实机 **Gate 6 (`EXTMIN/EXTMAX`)** 必须为 `PASS`（0 漂移）；
- P001 宽模块自动 1–3 排换行，须另核第三排容量和右边界；P002 无任何 `×0` 空项（含无 4 键面板时自动省略 `4键面板×0`）；
- P003–P009 零交叉、零 180° 自重叠、零末端波折、100% 覆盖；P007 木作灯带接入检修口；P008 灰阶天花底图采用原生可编辑 `睿光标注`（洋红 `ACI 220`、`DIMFXLON=1` 短延伸线、1:1 真实毫米 `DIMLFAC=1/plan_scale`）全灯具 100% 闭合墙到墙与吊顶内框 X/Y 定位且零重叠零跨墙；P009 网络监控三面均衡 CAT6 + 红圈高亮清晰无误；最终保存文件名为 `<项目名称>KNX智能施工图.dwg`（及按需 `.pdf`）。

---

## 标准图纸体系一览（沈晨笑标准版 v3.3.4）

| 图号 | 图纸名称 | 底图 | 核心标准要点（详见 `references/drawing-rules.md`） |
| :--- | :--- | :--- | :--- |
| **P000** | 封面 | 无 | `SCX_KNX_LOGO` + `SCX_RIGVON_LOGO` + `睿光 全宅智能` + 粗黑条 + 项目名 + 制图/审核/日期/电话 |
| **P001** | KNX模块排布图 | `SCX_CABINET_3ROW` (`21.0839x`) | 按实测物理宽度自动计算 DIN 间距与 1–3 排自动换行 + 正下方居中红字型号 |
| **P002** | KNX设备系统图 | 无（原理框图） | 动态省略全部 0 数量负载/面板/窗帘类型；按实际键数自动显示对应 1/2/3/4/6/8 键正方形面板图块；DALI 单根纯黑等宽 `cw=18.0`；右侧合并单绿框；窗帘各接 4 线 |
| **P003** | KNX设备布线图 | 0.05mm 灰阶平面 | 自动居中；1/2/3/4/6/8 键统一正方形面板且背面 **0.0 mm 紧贴室内墙面**（不骑墙不浮空）；图例按实际键数动态排布；方位角单调 DALI 放射；KNX 设备端子无环连接，复核末端波折；CAT6 直线入机箱 |
| **P004** | 照明电源布线图 | 0.05mm 灰阶平面 | 强电箱按嵌墙旋转；`BVR 2*4` 与方位角单调 `BV 2*2.5` 一对一平行放射，净距 `>=50mm` |
| **P005** | 灯具布线图 | 0.05mm 灰阶天花 | 仅接 DALI 调光灯具（排除吊灯）；首灯对齐出箱 + `<=44mm` 倾斜行平滑 + 真 Offset 75mm 双线，零交叉零 180° 自重叠 100% 覆盖 |
| **P006** | 吊顶灯带布线图 | 0.05mm 灰阶天花 | 吊顶灯带 + 独立开关吊灯（支持 `{"pt":..,"hatch":"K4"}`）；**直线灯带的三芯回路线与起点圆点强制落于灯带一侧物理端点（`p1`/`p2`），严禁接在线段中间**；短回路优先、单口多侧溢出不穿心，天蓝 `ACI 140` + 实心圆点 |
| **P007** | 木作灯带布线图 | 0.05mm 灰阶平面 | 红虚线 `LED_LINE` + 按实际编号显示检修口、`SCX_LED_START_DOT` 与天蓝色 `RVV 3*0.75` 无交叉回路（所有直线灯带强制端点接线，可配 `wood_loops: false` 关闭） |
| **P008** | 灯具定位图 | 0.05mm 灰阶天花 | 统一灰阶底图绝不染亮黄、中小户型锁死 1:1 真实毫米（`plan_scale<=1.0`）；采用原生可编辑 AutoCAD `DIMENSION`（样式 **`睿光标注`**、洋红 **ACI `220`**、固定短延伸线 `DIMFXLON=1`、`_ArchTick`、大号 `165mm` 字高、`DIMLFAC=1/plan_scale`、`DIMRND=0` 取消母版的 5 mm 取整）输出全灯具 100% 闭合「墙→灯→灯→对墙」及吊顶内框居中 X/Y 标尺，`<450mm` 自动错开防粘连 |
| **P009** | 网络与监控弱电布线图（按需） | 0.05mm 灰阶平面 | 配 `"network"` 自动生成：吸顶 AP/室外 PoE 监控/智能机箱由弱电箱**三面均衡**拉 `CAT6` + 标注；室内无线监控仅标 `预留220V电源`；全点位加红圈高亮（`r=480mm`） |
| **P009/P010** | 插座布置图（按需） | 0.05mm 灰阶平面 | 配 `"sockets"` 按需生成（与网络图同在时顺延为 `P010`） |

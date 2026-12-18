# 睿光智能 CAD v4.0 多楼层别墅架构设计（沈晨笑标准版）

> **更新日期**：`2026-12-17` ｜ **适用范围**：多层独栋/联排/叠拼别墅与复式住宅（支持 2–8 层及地下层/阁楼，支持 v3.4 平层输入，须复核面板位移和新门禁）

---

## 一、平层 v3.4 vs 多楼层别墅 v4.0 工程差异矩阵

| 工程维度 | 平层标准（v3.4） | 别墅多楼层标准（v4.0） | 引擎落地模块 |
| :--- | :--- | :--- | :--- |
| **图纸页数与排布** | 9–11 页横向单排（`P000–P010`） | 25–50+ 页，默认 **二维矩阵排布**（首行封面/机柜/系统图，其下按系统分行、按楼层分列对齐；支持 `sheet_order: "by_system" \| "by_floor"` 与 `sheet_layout: "matrix" \| "row"`） | `engine/scx_villa.py`、`engine/scx_builder.py` |
| **图号与标题** | 固定 `P000..P009` | 全套顺序自动编号 `P000..P0xx`，楼层页自动冠层标（如 `[-2F] KNX设备布线图`），PDF 书签一一对应；空系统页（如无射灯阁楼）支持 `auto_skip_empty_sheets` 自动跳过 | `engine/scx_villa.py` |
| **智能机柜（P001）** | 单箱 3 排 54/72 位（`SCX_CABINET_3ROW`） | 新增 **4 排 96 位大箱**（`SCX_CABINET_4ROW`，如 Matech Q-96，支持 `rows: 4` / `row4` / `opening_size`）及 **多机柜** `cabinets: [...]`（总箱 + 分层分箱） | `engine/scx_custom_symbols.py`、`engine/scx_system.py` |
| **系统图（P002）** | 单层 2 组负载框 + 1–2 路 DALI | **全宅多层汇总系统图**：汇总全部楼层面板/传感器/窗帘/射灯/灯带；支持 `BVR 1*10` 大进线、多路漏保、5–12 台 DIN 模块（含 `SCX_MOD_HDL_485`）、1–4+ 路编号 DALI 总线、最多 6 组分层调光/开闭执行器负载框与预留开孔尺寸标注 | `engine/scx_villa.py`（`draw_p002_villa`） |
| **跨层竖井 / 立管** | 每套房单一实体强弱电箱与智能箱 | 主机柜层标注实体总箱（支持 `p004_feeder_cable` 如 `BVR 2*4`）；非主机柜层在管井/服务带放跨层立管节点并设 `is_riser: true`（`hubs.*.label` / `legend_label`，如 `智能机箱(引自-2F)`、`弱电立管(引自-2F)`），自动省略重复 `BVR 2*4` 进线与 `P003 CAT6` 跨接，保证每层线路闭合零断点 | `engine/scx_project_runner.py`（`draw_plan_sheet`） |
| **专用扩展图块** | 49 块生产母版 + 9 线型（保持散列不变） | 保持 49/9 母版 100% 不动，工作图按需自动注入 **8 款别墅扩展矢量图块**：`SCX_CABINET_4ROW`、`SCX_MOD_HDL_485`、`SCX_CEILING_AP`、`SCX_POE_CAMERA`、`SCX_GARDEN_BOX`、`SCX_WALL_SCONCE`（24V壁灯）、`SCX_PENDANT_LAMP`（24V吊灯）、`SCX_LAN_PORT`（固定有线网口） | `engine/scx_custom_symbols.py` |
| **原图多层提取** | 单次 `--cluster` 或 `--window` | 新增 `--extract-batch <windows.json>`、`--cluster-cell <mm>`、`--preset plan\|ceil`（天花自动剔除家具/洁具/门板/地花/剖面等杂层）、`--keep-orig-lights`（红色 `0.18mm` 保留原图灯具，支持 `exclude_light_zones` 剥离楼梯间重投影灯并记录 `kept_light_pts` 供引擎补绘方案新增红灯）、专用无灯 `bases.ceil_led`（P006 零射灯穿透）与 `--rotate 0\|90\|180\|270`（窄长竖向户型横置入 A3），批量生成 C01/C02/C11 认证底图 | `engine/extract_orig_dwg.py`、`engine/scx_bases.py` |
| **灯带芯数、24V 装饰灯与网络** | 默认三芯 `RVV 3*0.75` + RGBW 五芯 | 严格按方案协议区分芯数：**DT6/单色温 `"cores": 2`（`RVV 2*0.75`）、DT8/双色温 `"cores": 3`（`RVV 3*0.75`）、RGBW `"cores": 5`（`RVV 5*1.0`）**；新增 `decor_lamps`（24V 壁灯/吊灯/长条吊灯 + `extra_pts` 串联）避障接入 P006；网络页支持 `show_ac_hatches: true`（显示空调检修口并避障，AP 紧邻检修口落位）与 `lan_ports`（影音/电视柜固定有线 CAT6 网口） | `engine/scx_project_runner.py`、`engine/scx_auto_router.py`、`engine/scx_validation.py` |
| **多楼层质检与 P008** | 单层五门禁 + 单层 P008 + Gate 6 | 每层默认开启 0mm 面板贴墙（未贴墙由 Gate 5 `PANEL_FLOATING` 硬拦截）、`keep_orig_lights` 免叠画原灯、自动布线、五门禁硬质检与原生 `睿光标注` P008（含共线碎墙段合并与双侧门洞墙垛锚定，多比例自动按层分配 `DIMSTYLE` 防 `DIMLFAC` 串扰）；全矩阵统一 `preview.sha256`、Gate 6 与单脚本 40+ 页 A3 PDF 出图 | `engine/scx_villa.py`、`engine/scx_dimension_qa.py`、`engine/scx_delivery.py`、`engine/qa_render.py` |

---

## 二、多楼层配置结构（`floors[]`）

当配置文件顶层包含 `"floors": [...]` 数组时，`engine/scx_project_runner.py` 自动分派至 `engine/scx_villa.py`；不含 `"floors"` 时沿用平层入口。v3.4 旧项目须重新预演，核对同层底图前缀、原灯保留设置、面板位移和实际支撑。

完整脱敏示例见 [`examples/villa_spec.example.json`](../examples/villa_spec.example.json)，核心字段：

- `project.sheet_order`：`"by_system"`（默认，按系统分行、按楼层分列，贴合沈晨笑别墅矩阵习惯）或 `"by_floor"`（按楼层分行）。
- `project.sheet_layout`：`"matrix"`（默认二维矩阵，模型空间非负坐标 `[0..max_x, 0..max_y]`）或 `"row"`（横向单排）。
- `project.auto_skip_empty_sheets`：默认 `true`，自动省略无对应设备的楼层页（如无筒射灯的阁楼不生成空白射灯图和 P008）。
- `project.keep_orig_lights`：可选 `true`（也可在单层覆盖），与提取器 `--preset ceil --keep-orig-lights` 配合时，在 P005/P008 上直接保留底图中的原图红色灯具符号而不重复叠画标准灯块（对方案新增且原图不存在于 `kept_light_pts` 的灯具仍自动补绘红灯块），布线与 P008 标尺仍 100% 自动生成；同时在 `floors[i].bases.ceil_led` 挂接无灯天花底图，使 P006 纯粹呈现灯槽灯带与 24V 装饰灯。
- `floors[i].decor_lamps`：24V 调光壁灯（`kind: "sconce"`）/ 吊灯（`kind: "pendant"`）/ 长条吊灯（`kind: "linear_pendant"`），支持 `cores: 2|3` 与 `extra_pts` 同回路就近串联，自动在 P006 绘块并避障接回检修口。
- `floors[i].network.show_ac_hatches` & `lan_ports`：开启 `show_ac_hatches: true` 可在网络页叠加显示空调检修口并纳入自动避障（方便吸顶 AP 紧邻检修口落位）；`lan_ports` 用于标注影音室/大屏电视柜固定有线 `CAT6` 网口。
- `floors[i].hubs.*.is_riser`：非主机柜楼层标 `true` 后，自动省略重复 `BVR 2*4` 进线与 `P003 CAT6` 跨接，保持竖井立管语义准确。
- `cabinet` / `cabinets`：单箱支持 `rows: 3 | 4` 与 `row1..row4`；多箱使用 `cabinets: [...]` 依次生成独立模块排布页。
- `system_diagram.floor_dali_groups` / `actuator_groups`：可选显式指定分层 DALI 总线与开闭执行器分组；省略时自动按楼层汇总。
- `floors[i]`：每层独立配置 `id`、`name`、`bases`（`<tag>_plan` / `<tag>_ceil`）、`hubs`、设备数组、`network`、`room_labels`、`routes: {}` 及可选 `floor_sheets`。

---

### 选页、配准和发布核对

- 同一份页计划决定底图、绘制、定位、页号和质检。仅设置 `network.include_smart_box: true` 也有网络页。显式空页被拒绝，缩减选页强制写独立草稿。合订 PDF 内嵌页角色，单页文件夹的 `.scx-pages.json` 同步保存 `roles`。多机柜或不同排序时按角色取图，每张定位页各有放大图。
- 每层使用独立的底图前缀，如 `b1`、`f1`、`attic`，可用 `base_prefix` 指明。各角色旋转一致，按归心后的墙线配准，允许不同世界窗口。平票、无票与冲突证据按 Skill 复核。`previews.json` 中 `diagnostic_only` 表示仅供排查。只有 `signed` 加有效的整套凭证才可进入正式流程。
- 平层可按需加载同一组扩展块。旧配置默认吸附面板，核对位移日志。关闭自动吸附仍需实墙或可核验的平面支撑，柜面提示需人工确认。
- P002 保留自动汇总，补充备注另起一行。最多六组，每组至多六项，通道按实际模块核验。装饰灯按回路和点数分别计数。开闭与调光按设备定义区分，P006/P007 两芯和三芯混用时逐路标记。
- 批量提取先检查全部参数，暂存成功后统一切换。初次写入及失败回滚均保留原始 DWG。网格大小变更时由已校验 TSV 重算，旧来源摘要失效时应重新提取。清除重复投影的区域使用旋转归心后的坐标，按原灯块中心整组处理。

## 三、批量底图提取与出图命令

```bash
# 1. 勘察多层原图（楼层间距紧凑时调小 --cluster-cell，如 1500）
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow \
  python3 engine/extract_orig_dwg.py --inspect "<原图.dwg>" --cluster-cell 1500 --out-dir "<工作目录>/extracted"

# 2. 按楼层窗口清单一次提取全部楼层 plan/ceil 认证底图
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pillow \
  python3 engine/extract_orig_dwg.py --extract "<原图.dwg>" --extract-batch "<工作目录>/batch_windows.json" --out-dir "<工作目录>/extracted"

# 3. 离线预演（全楼层 5 门禁 + P008 + 统一 preview.sha256）
uv run --python ">=3.11" --with pillow --with pymupdf \
  python3 engine/scx_project_runner.py --spec "<工作目录>/villa_spec.json" --preview-only

# 4. 实机生成整套 DWG + 分批合并带书签 A3 PDF（需确认另一端空闲并持独占锁）
uv run --python ">=3.11" --with "mcp>=1.2,<2" --with pyproj --with pymupdf --with pillow \
  python3 -u engine/scx_project_runner.py --spec "<工作目录>/villa_spec.json"
```

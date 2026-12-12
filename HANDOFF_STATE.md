# 当前项目交接看板（HANDOFF_STATE）

> **最后更新**：2026-12-12 15:18（+08:00）
> **当前标准版本**：沈晨笑标准版 **v2.3**
> **最后执笔**：Antigravity
> **本地主工作区**：`~/Desktop/Codex项目/睿光CAD绘制`（或克隆后的本地仓库目录）
> **远程仓库**：`https://github.com/appleyancheng-art/rigvon-cad-automation`（branch: `main`）

---

## 一、已完成的核心里程碑（均已实机 400 DPI 视觉验收通过）

1. **环境与 MCP 稳定化**：
   - 打通 Mac 版完整版 AutoCAD 2026（简体中文）+ `autocad-mac-mcp/server.py`（已修复中文菜单、豆包输入法吞括号、`-1719` 权限快速诊断、`autocad_dialog` 激活点击、安全弹窗与恢复文件提示自动审批）。
   - Antigravity MCP (`~/.gemini/config/mcp_config.json`) 与双端 Skill（`~/.gemini/config/skills/rigvon-cad-drawing/` + `~/.codex/skills/rigvon-cad-drawing/`）均已切换至本目录。
2. **确立主标准「沈晨笑标准版 v2.0」并归档旧版**：
   - 早期「徐月华版 v5.1」全套资产已完整归档至 `archive/xuyuehua/`。
   - 建成零缺陷空白主母版 `templates/rigvon_scx_standard.dwg`（0 实体画布、24 个 1:1 `(0,0)` 归心 `SCX_*` 图块、13 个 `SCX-*` 语义图层）。
3. **8 种睿光自定义带文字线型库（已同步至母版与本机 `acadiso.lin`）**：
   - 维护于 `templates/rigvon_scx.lin`：`CAT6_LINE`、`BVR2X4_LINE`、`BV2X1.5_LINE`、`RVV2X1.5_LINE`、`KNX_LINE`、`LED_LINE`、`EIB`、`RVVSP2X1_5_LONG`。
   - 根治 `cable_text` 缺失 Windows SHX 字体导致的线上文字消失问题，240/400 DPI 实测粗多段线（`cw=20`）清晰呈现 `EIB / RVVSP2*1.5 / BV2*1.5 / BVR2*4 / CAT6 / LED`。
4. **《成都 · 锦江府》10 页 1:1 复刻 + 极速实景演示**：
   - 脚本：`scripts/build_jinjiangfu_scx.py`、`scripts/live_speed_demo_scx.py`（全 10 页纯绘制仅 `4.23s`）、`scripts/verify_jinjiangfu_scx.py`。
   - 成品（本地 `outputs/`）：`锦江府KNX智能施工图_沈晨笑标准复刻版.dwg` + `锦江府KNX智能施工图_沈晨笑标准版_全10页.pdf`。
5. **《江苏邳州 · 珑玺湾 11-2-803》端到端实战成图 & 多轮显微镜打磨至 v2.3（2026-12-12）**：
   - 15 个沈晨笑风格 1:1 扩展矢量图块：`scripts/scx_custom_symbols.py`（含 `SCX_LED_START_DOT` 天蓝色灯带出线实心圆点）。
   - 落地人工审核与显微镜复检全部红线（v2.1 → v2.2 → v2.3）：DALI 系统图单黑等宽 `cw=18.0`、独立星型放射干线、点对点 `KNX_LINE`、真 Offset 平行双线、0.05mm 极细 PDF 底图、`METALMODE = 1` 原生 Metal 渲染、原生菜单栏 `AutoCAD视口守护.app`、三门禁自动几何质检（交叉 `0` / 线与非目标设备重叠 `0` / 104 处端点实测贴边偏差 `0`）。
   - 成品（本地 `outputs/`）：`珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版.dwg` + `珑玺湾11-2-803_KNX智能施工图_沈晨笑标准版_全9页.pdf`（已通过 600 DPI 关键接点验收）。
6. **GitHub 显式更新日期机制（2026-12-12）**：
   - 新增 `CHANGELOG.md` 并在 `README.md` 顶部突出显示「当前版本 + 最近更新日期」，将更新日期规范写入 `AGENTS.md` 与 `COLLABORATION.md`。

---

## 二、本目录完整资产索引

| 路径 | 是否入 Git | 内容说明 |
| :--- | :---: | :--- |
| `AGENTS.md` / `COLLABORATION.md` / `HANDOFF_STATE.md` | ✅ | 双 Agent 协作规范、分工协议与交接看板 |
| `templates/rigvon_scx_standard.dwg` & `rigvon_scx.lin` & `scx_native_blocks.json` | ✅ | 沈晨笑标准版零缺陷空白母版、8 种线型库与 24 图块元数据 |
| `scripts/` | ✅ | 核心引擎（`scx_builder.py`、`scx_custom_symbols.py`、`cad_engine.py`、`load_scx_linetypes.py`、`build_jinjiangfu_scx.py`、`build_longxiwan_scx.py` 等），**全部已解除旧会话硬编码路径** |
| `skill/rigvon-cad-drawing/` | ✅ | 跨机器可安装的 `rigvon-cad-drawing` Skill 源码 |
| `autocad-mac-mcp/` | ✅ | Mac 版 AutoCAD 2026 MCP 服务（深度适配简体中文与输入法） |
| `docs/` | ✅ | 绘图规范 v2.0 与使用说明 |
| `archive/xuyuehua/` | ✅ | 已归档的徐月华版 v5.1 全套资产 |
| `samples/` | ❌ (ignored) | 客户原图与方案 PDF（含 `jinjiangfu_scx.dwg`、`longxiwan_orig.dwg`、`珑玺湾11-2-803（KNX方案）.pdf`、`lxw_human_final.dwg`、`江山云著3-1101（KNX智能家居施工图）.dwg`） |
| `outputs/` | ❌ (ignored) | 已生成的全部 DWG 与合并 PDF 成品 |
| `workspace_data/` | ❌ (ignored) | 迁移自 Antigravity 会话的参考渲染图、400 DPI 质检对比图（`scx_ref/`、`lxw_scx_qa/`、`lxw_scx_orig/`）、`~/.acmcp/stages` 基准备份（`acmcp_stages_backup/`）与 `CONVERSATION_LOG_SUMMARY.md` |

---

## 三、下一阶段协同待办队列（Backlog — 推荐 Codex 与 Antigravity 接力）

- [ ] **P1（推荐 Codex）— 抽取通用新项目配置驱动架构（Project Spec JSON → SCX 9/10 页全自动出图）**：
  - 将 `scripts/build_longxiwan_scx.py` 中的房间/空调检修口/电箱/走线逻辑抽象为通用配置驱动引擎（如 `scripts/scx_project_runner.py` + `project_spec.json` Schema），使未来任何新户型只需提供 `project_spec.json` + 原始 `.dwg` 即可零改代码出图。
- [ ] **P1（推荐 Codex）— 通用装修原始 CAD 自动勘察与底图提取器**：
  - 封装 `scripts/extract_orig_dwg_bases.py`：自动扫描任意装修公司 `.dwg` 中的平面图/天花图/插座图/强弱电箱图框坐标，自动导出灰阶/彩色底图块与外框尺寸，不再依赖手工硬编码窗口坐标。
- [ ] **P2（推荐 Codex）— 扩充沈晨笑风格 DIN 模块与设备图块库**：
  - 将 `scx_custom_symbols.py` 中已验证的 14 个高质量矢量块可选并入 `templates/rigvon_scx_standard.dwg`（从 24 块升级至 38 块标准库），并继续补充常见品牌模块（如 惠风 K19 中央空调网关、GVS/HDL 多路执行器、新风控制器、背景音乐主机、485 网关、无线 AP）。
- [ ] **P2（推荐 Codex + Antigravity 联调）— 自动化回归质检工具**：
  - 编写统一的 `scripts/qa_render_scx.py`（自动按页渲染 180 DPI 全页 + 自动检测图例/标题栏/模块区/中心走廊做 400 DPI 裁剪），并加入实体碰撞/文字越界静态检查。
- [ ] **P3（待客户确认）— 珑玺湾细节微调**：
  - 等待用户审阅已打开的《珑玺湾 11-2-803》全 9 页 PDF（如智能机箱位置、空调检修口位置、是否需补充原装修插座图生成 `P009`、或调整部分回路用线）。

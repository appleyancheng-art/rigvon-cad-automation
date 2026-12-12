# 睿光智能 CAD 施工对接图自动化（Mac + AutoCAD 2026）

> **当前标准版本**：**沈晨笑标准版 v2.3** ｜ **最近更新日期**：**`2026-12-12`** ｜ **完整记录**：[CHANGELOG.md](CHANGELOG.md)

一套基于 **Mac 版完整版 AutoCAD 2026 + AutoLISP MCP + 专用绘图 Skill** 的智能家居（KNX / DALI / 灯光 / 窗帘 / 电箱 / 插座）施工对接图自动化工作流，支持 **Antigravity + Codex** 双 Agent 协同推进。

> **主标准说明**：以《锦江府KNX智能施工图》10 页体系为母本，经《珑玺湾 11-2-803》多轮人工审核与 600 DPI 实机显微镜迭代定稿至 **v2.3**（零交叉、线不压设备、0.00mm 实测边框贴合、0.05mm 极细 PDF 底图、`METALMODE = 1` 原生 Metal 渲染）。早期「徐月华版（v5.1）」全套资产已完整归档至 [archive/xuyuehua/](archive/xuyuehua/README.md)。

## 最近更新记录（按更新日期）

| 更新日期 | 版本 | 主要更新内容 |
| :--- | :---: | :--- |
| **2026-12-12** | **v2.3** | 新增线与非目标设备避障门禁（`find_wire_device_overlaps`）与 104 端点贴合门禁（`find_endpoint_gaps`）；实测全部图块真实边界实现 0.00mm 贴边；修复 P004 橙线压 `K3` 顶边并消除 P003 机箱周边跨系统交叉；建立 GitHub 更新日期规范 |
| **2026-12-12** | **v2.2** | 新增零交叉自动质检门禁（`find_ortho_crossings`）；灰阶底图注入 `0.05mm` 极细 PDF 线宽；恢复 `METALMODE = 1` 根治缩放汉字串字乱码；修复 P002 / P006 接点与断线 |
| **2026-12-12** | **v2.1** | 落地人工审核全套红线（P002 DALI 单黑等宽 `cw=18.0`、P003 独立星型+无字密虚线、P005 真 Offset 平行双线、P006 天蓝独立回路+`SCX_LED_START_DOT`）；新增原生菜单栏 `AutoCAD视口守护.app` 修复 Tahoe 右侧灰块 |
| **2026-12-11** | **v2.0** | 确立沈晨笑标准版为主标准，发布零缺陷空白母版、8 种带文字线型库、扩展矢量图块库、一键安装脚本与双 Agent 协作规范 |

## 快速安装此 Skill（任意 Mac 电脑 2 步完成）

### 方式 A：直接让你的 AI 助手（Antigravity / Codex / Claude Code）安装
将下面的链接和指令发给 AI 即可自动克隆并安装：
> 请从 `https://github.com/appleyancheng-art/rigvon-cad-automation` 克隆仓库到本地，执行 `./setup.sh` 安装 `rigvon-cad-drawing` Skill、8 种自定义线型与 `autocad` MCP 服务。

### 方式 B：终端手动 2 行安装
```bash
git clone https://github.com/appleyancheng-art/rigvon-cad-automation.git
cd rigvon-cad-automation && chmod +x setup.sh && ./setup.sh
```

`./setup.sh` 会自动完成：
1. 将 `rigvon-cad-drawing` Skill 同步安装至本机 Antigravity（`~/.gemini/config/skills/`）、Codex（`~/.codex/skills/`）及 Claude Code（`~/.claude/skills/`），并自动替换本机绝对路径；
2. 校验 `uv` 与 Python 依赖（`mcp` / `pyproj` / `pymupdf` / `pillow` / `ezdxf`）；
3. 自动将 8 种睿光自定义线缆文字线型（`templates/rigvon_scx.lin`）追加至本机 AutoCAD `acadiso.lin`（自动留存 `.rigvon_bak` 备份）；
4. 输出适配本机路径的 Antigravity / Codex `autocad` MCP 配置片段。

> **权限前提**：需安装完整版 **AutoCAD for Mac 2024+**（推荐 AutoCAD 2026，LT 版不支持 AutoLISP），并在 macOS「系统设置 → 隐私与安全性 → 辅助功能」中允许 AI 客户端与终端。

## 双 Agent 协作入口

- [AGENTS.md](AGENTS.md)：Antigravity 与 Codex 共同遵守的顶层工程规范与安全红线
- [COLLABORATION.md](COLLABORATION.md)：Antigravity × Codex 分工矩阵、AutoCAD 独占锁协议、新项目 SOP 与 10 条 Mac AutoCAD 避坑清单
- [HANDOFF_STATE.md](HANDOFF_STATE.md)：实时交接看板（当前已完成产出、目录资产清单与下一阶段待办 Backlog）

## 仓库结构

- `skill/rigvon-cad-drawing/`：专用绘图 Skill（含 [SKILL.md](skill/rigvon-cad-drawing/SKILL.md) 与 [drawing-rules.md](skill/rigvon-cad-drawing/references/drawing-rules.md)），同步至 `~/.gemini/config/skills/rigvon-cad-drawing/` 与 `~/.codex/skills/rigvon-cad-drawing/`
- `templates/rigvon_scx_standard.dwg`、`templates/rigvon_scx.lin` & `templates/scx_native_blocks.json`：沈晨笑标准版零缺陷空白母版（687 KB，内置 24 个 1:1 `(0,0)` 归心标准图块、13 个 `SCX-*` 语义图层与 8 种自定义文字线型 `CAT6_LINE`/`BVR2X4_LINE`/`BV2X1.5_LINE`/`RVV2X1.5_LINE`/`KNX_LINE`/`LED_LINE`/`EIB`/`RVVSP2X1_5_LONG`）
- `scripts/scx_custom_symbols.py`：按沈晨笑风格扩展的 15 个 1:1 自定义矢量图块库（HDL/MEAN WELL/Ycznwl/雷特DR/8键面板/开合帘与卷帘电机/iPad/弱电箱/75&55射灯/磁吸格栅灯/餐厅吊灯 + `SCX_LED_START_DOT` 天蓝出线实心圆点）
- `scripts/build_scx_template.py` & `scripts/load_scx_linetypes.py`：一键构建零缺陷母版、同步 8 种自定义线型至模板与本机 `acadiso.lin` 并输出 240 DPI 线型校验表
- `scripts/scx_builder.py`：沈晨笑标准版 v2.3 可复用成图引擎（封面、A3 动态图框、左侧按需纵向图例、真 Offset 平行双线、非对称实测边框贴合与三门禁自动质检）
- `tools/autocad_viewport_guard/`：原生 Apple Silicon 菜单栏守护程序 `AutoCAD视口守护.app`（配合 LaunchAgent 自动修复 macOS 26/27 下 AutoCAD 放大/全屏右侧灰块）
- `CHANGELOG.md`：按明确更新日期（`YYYY-MM-DD`）维护的完整版本变更记录
- `scripts/cad_engine.py` & `scripts/export_and_merge_pdf.py`：可复用 Mac AutoCAD 2026 会话、防息屏保护、单次批量 ISO A3 PDF 导出与带中文目录书签的 PDF 合并脚本
- `scripts/build_longxiwan_scx.py`：《珑玺湾 11-2-803》从客户 PDF 方案 + 装修原始 CAD 到沈晨笑标准版 9 页 DWG + 合并 PDF 的端到端实战脚本（支持 `--preview-only` 1 秒无 CAD 走线预演）
- `scripts/export_scx_jinjiangfu_data.py`、`scripts/build_jinjiangfu_scx.py`、`scripts/live_speed_demo_scx.py` & `scripts/verify_jinjiangfu_scx.py`：《锦江府》10 页完整复刻数据提取、全量生成、实时极速绘制演示与 400 DPI 显微镜验收脚本
- `autocad-mac-mcp/`：基于 `medjbilou/autocad-mac-mcp`（MIT）深度适配 Mac 简体中文版 AutoCAD 2026 的 MCP 服务（已修复中文菜单、豆包中文输入法吞括号、`-1719` 权限快速诊断、弹窗自动激活点击、安全弹窗与恢复文件提示自动审批）
- `docs/`：[沈晨笑标准版绘图规范 v2.0](docs/rigvon-cad-spec-scx-v2.md) 与 [使用说明](docs/USER_GUIDE.md)
- `archive/xuyuehua/`：已归档的徐月华版（v5.1）全套模板、13 个归心图块、生成脚本与 Skill 快照
- `workspace_data/`（本地独享，已加入 `.gitignore`）：参考图、400 DPI 质检截图、`jjf_smart_data.json` 与 `~/.acmcp/stages` 基准缓存备份
- `setup.sh` & `mcp_config.example.json`：新机一键环境初始化与 MCP 配置示例

## 环境要求与一键安装

1. **硬件与系统**：macOS（Apple Silicon / Intel）
2. **CAD 软件**：完整版 **AutoCAD for Mac 2024+**（实测 AutoCAD 2026；AutoCAD LT 不支持 AutoLISP）
3. **运行依赖**：Python 3.11+、[`uv`](https://docs.astral.sh/uv/)、`pymupdf`、`pillow`
4. **系统权限**：在「系统设置 → 隐私与安全性 → 辅助功能」中授予 AI 客户端（如 Antigravity）与终端权限。

执行初始化：

```bash
chmod +x setup.sh && ./setup.sh
```

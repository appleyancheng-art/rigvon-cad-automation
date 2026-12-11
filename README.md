# 睿光智能 CAD 施工对接图自动化（Mac + AutoCAD 2026）

一套基于 **Mac 版完整版 AutoCAD 2026 + AutoLISP MCP + 专用绘图 Skill** 的智能家居（KNX / DALI / 灯光 / 窗帘 / 电箱 / 插座）施工对接图自动化工作流。

> **当前主标准**：**沈晨笑标准版（v2.0）**（以《锦江府KNX智能施工图》10 页体系为母本）。早期「徐月华版（v5.1）」全套资产已完整归档至 [archive/xuyuehua/](archive/xuyuehua/README.md)。

## 仓库结构

- `skill/rigvon-cad-drawing/`：专用绘图 Skill（含 [SKILL.md](skill/rigvon-cad-drawing/SKILL.md) 与 [drawing-rules.md](skill/rigvon-cad-drawing/references/drawing-rules.md)），已同步至 `~/.gemini/config/skills/rigvon-cad-drawing/`
- `templates/rigvon_scx_standard.dwg`、`templates/rigvon_scx.lin` & `templates/scx_native_blocks.json`：沈晨笑标准版零缺陷空白母版（687 KB，内置 24 个 1:1 `(0,0)` 归心标准图块、13 个 `SCX-*` 语义图层与 8 种自定义文字线型 `CAT6_LINE`/`BVR2X4_LINE`/`BV2X1.5_LINE`/`RVV2X1.5_LINE`/`KNX_LINE`/`LED_LINE`/`EIB`/`RVVSP2X1_5_LONG`）
- `scripts/build_scx_template.py` & `scripts/load_scx_linetypes.py`：一键构建零缺陷母版、同步 8 种自定义线型至模板与本机 `acadiso.lin` 并输出 240 DPI 线型校验表
- `scripts/scx_builder.py`：沈晨笑标准版可复用成图引擎（封面、A3 动态图框、左侧按需纵向图例、正交定宽布线、零偏移图块放置）
- `scripts/cad_engine.py` & `scripts/export_and_merge_pdf.py`：可复用 Mac AutoCAD 2026 会话、防息屏保护、单次批量 ISO A3 PDF 导出与带 10 页中文目录书签的 PDF 合并脚本
- `scripts/export_scx_jinjiangfu_data.py`、`scripts/build_jinjiangfu_scx.py`、`scripts/live_speed_demo_scx.py` & `scripts/verify_jinjiangfu_scx.py`：《锦江府》10 页完整复刻数据提取、全量生成、实时极速绘制演示与 400 DPI 显微镜验收脚本
- `autocad-mac-mcp/`：基于 `medjbilou/autocad-mac-mcp`（MIT）深度适配 Mac 简体中文版 AutoCAD 2026 的 MCP 服务（已修复中文菜单、豆包中文输入法吞括号、`-1719` 权限快速诊断、安全弹窗与恢复文件提示自动审批）
- `docs/`：[沈晨笑标准版绘图规范 v2.0](docs/rigvon-cad-spec-scx-v2.md) 与 [使用说明](docs/USER_GUIDE.md)
- `archive/xuyuehua/`：已归档的徐月华版（v5.1）全套模板、13 个归心图块、生成脚本与 Skill 快照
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

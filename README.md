# 睿光智能 CAD 施工对接图自动化（Mac + AutoCAD 2026）

一套基于 **Mac 版完整版 AutoCAD 2026 + AutoLISP MCP + 专用绘图 Skill** 的智能家居（KNX / DALI / 灯光 / 窗帘 / 电箱）施工对接图自动化工作流。

## 仓库结构

- `skill/rigvon-cad-drawing/`：可喂给任意 AI 的专用绘图 Skill（含 [SKILL.md](skill/rigvon-cad-drawing/SKILL.md) 与 [drawing-rules.md](skill/rigvon-cad-drawing/references/drawing-rules.md)）
- `autocad-mac-mcp/`：基于 `medjbilou/autocad-mac-mcp`（MIT）深度适配 Mac 简体中文版 AutoCAD 2026 的 MCP 服务（已修复版本检测、中文菜单、豆包/中文输入法拦截、GB18030 编码、`FILEDIA` 报错、`AXRaise` 窗口置顶与安全弹窗自动审批）
- `scripts/build_standard_template.py`：一键构建零缺陷空白母版 `templates/rigvon_standard.dwg`（清除全部 `5.7e7` 旧块并注入 13 个 `(0,0)` 归心标准图块与满宽 `RV_LEGEND_BAR`）
- `scripts/rigvon_layout_engine.py`：v4 工程级核心算法引擎（方案 PDF 尺寸线仿射映射、面板贴墙吸附与旋转、窗帘盒满宽匹配、去重避墙灯具标注、4 回路 220V vs 双总线 DALI、本房检修口原生 `SPLINE` 灯带走线、贴墙 EIB 总线、光束角自动分配）
- `scripts/cad_engine.py`：可复用模块化 AutoCAD 执行与单次批量 ISO A3 PDF 导出引擎（`RigvonCadSession`，内置防息屏保护、模块化底图/外框标注打包、原生 `entmake SPLINE`）
- `templates/rigvon_standard.dwg` & `templates/knx_system_diagram_tpl.lsp`：64 KB 零缺陷标准空白母版及 KNX 电箱与总线系统图矢量母版
- `docs/`：绘图规范提取报告 [rigvon-cad-spec-v1.md](docs/rigvon-cad-spec-v1.md) 与使用说明 [USER_GUIDE.md](docs/USER_GUIDE.md)
- `setup.sh` & `mcp_config.example.json`：新机一键环境初始化与 MCP 配置示例

## 环境要求与一键安装

1. **硬件与系统**：macOS（Apple Silicon / Intel）
2. **CAD 软件**：完整版 **AutoCAD for Mac 2024+**（实测 AutoCAD 2026；AutoCAD LT 不支持 AutoLISP）
3. **运行依赖**：Python 3.11+、[`uv`](https://docs.astral.sh/uv/)、`ezdxf`
4. **系统权限**：在「系统设置 → 隐私与安全性 → 辅助功能」中授予 AI 客户端（如 Antigravity）与终端权限。

执行初始化：

```bash
chmod +x setup.sh && ./setup.sh
```

并将 `mcp_config.example.json` 中的 `autocad` 服务合并到您的 AI 客户端 MCP 配置（如 `~/.gemini/config/mcp_config.json`）。

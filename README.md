# 睿光智能 CAD 施工对接图自动化（内部标准分发版）

> **当前标准版本**：**沈晨笑标准版 v3.0** ｜ **最近更新日期**：**`2026-12-12`** ｜ **完整变更**：[CHANGELOG.md](CHANGELOG.md)

一套开箱即用的 **Mac 版 AutoCAD（2024/2025/2026）+ AutoLISP MCP + 39 块合一母版 + 配置驱动通用出图引擎**，支持 **Codex、Antigravity、Claude Code、Cursor、豆包/Trae 等任意 AI 助手**按睿光智能「沈晨笑标准版」规范全自动生成可编辑施工对接图（`.dwg` + 带书签合并 ISO A3 `.pdf`）。

---

## 最近更新记录（按更新日期）

| 更新日期 | 版本 | 主要更新内容 |
| :--- | :---: | :--- |
| **`2026-12-12`** | **`v3.0`** | **分发版与研发源仓库（`-Source`）彻底分离**；39 块合一零缺陷母版开箱即用 + 39 块可视化图鉴；新增通用客户原图提取器 `extract_orig_dwg.py`（带 500/1000mm 坐标网格图）与配置驱动出图器 `scx_project_runner.py`；MCP 根治豆包/搜狗等中文输入法吞字符与中文用户名兼容问题；`setup.sh` 支持跨 Agent 一键安装、自动写入 Codex MCP 与 `--doctor` 体检 |
| **2026-12-12** | **v2.3** | 新增线与非目标设备避障门禁（`find_wire_device_overlaps`）与端点贴合门禁（`find_endpoint_gaps`）；实测全部图块真实边界实现 0.00mm 贴边；修复 P004 橙线压 `K3` 顶边并消除 P003 机箱周边跨系统交叉 |
| **2026-12-12** | **v2.2** | 新增零交叉门禁（`find_ortho_crossings`）；灰阶底图注入 `0.05mm` 极细 PDF 线宽；强制 `METALMODE = 1` 根治缩放汉字乱码 |
| **2026-12-12** | **v2.1** | 沉淀多轮人工审核红线（P002 DALI 单黑等宽 `cw=18.0`、P003 独立星型+无字密虚线、P005 真 Offset 平行双线、P006 天蓝独立回路+`SCX_LED_START_DOT`）；新增 `AutoCAD视口守护.app` |

---

## 一键安装 / 更新（任意 Mac 电脑 2 步完成）

### 方式 A：直接让你的 AI 助手（Codex / Antigravity / Claude / 豆包等）安装
直接把下面这段话发给 AI：
> 请从 `https://github.com/appleyancheng-art/rigvon-cad-automation` 克隆（或 `git pull` 更新）仓库到本地，执行 `./setup.sh` 完成 `rigvon-cad-drawing` Skill、8 种自定义线型、`autocad` MCP 自动配置与 `--doctor` 健康体检。

### 方式 B：终端 2 行安装 / 更新
```bash
git clone https://github.com/appleyancheng-art/rigvon-cad-automation.git
cd rigvon-cad-automation && chmod +x setup.sh && ./setup.sh
```
> 已安装过的电脑，后续升级只需在仓库目录执行：`git pull && ./setup.sh`

`./setup.sh` 会自动完成：
1. 将 `rigvon-cad-drawing` Skill（含强约束 5 步剧本 + 39 块可视化图鉴）同步至本机 Antigravity（`~/.gemini/config/skills/`）、Codex（`~/.codex/skills/`）、通用 Agent（`~/.agents/skills/`）、Claude Code 与 Cursor；
2. 校验 `uv` 与 Python 依赖，自动检测本机 AutoCAD 2024/2025/2026 版本；
3. 自动将 8 种自定义线型写入本机 AutoCAD `acadiso.lin`（保留 `.rigvon_bak` 备份）；
4. 自动向 `~/.codex/config.toml` 追加 `[mcp_servers.autocad]`（保留 `.rigvon_bak` 备份）并输出 Antigravity MCP 配置片段；
5. 自动运行 `--doctor` 体检并执行 1 秒离线三门禁自检（`0 交叉 / 0 压设备 / 0 端点缝隙`）。

> **安装后必做 2 件事**：
> 1. **重启 Codex / Antigravity / Claude Code** 让新安装的 Skill 与 MCP 生效；
> 2. 在 macOS「系统设置 → 隐私与安全性 → 辅助功能」中勾选你的 AI 客户端与终端；若在 macOS 26/27 下遇到 AutoCAD 拉大/全屏右侧出现灰块，运行 `bash tools/autocad_viewport_guard/install.sh` 启用原生视口守护（保持 `METALMODE = 1`）。

---

## 极简纯净目录结构（零研发杂项干扰）

- `skill/rigvon-cad-drawing/`：强约束绘图 Skill（[SKILL.md](skill/rigvon-cad-drawing/SKILL.md)、[drawing-rules.md](skill/rigvon-cad-drawing/references/drawing-rules.md) 与 [39 块+8 线型图鉴](skill/rigvon-cad-drawing/references/scx_symbol_catalog.png)）
- `templates/`：**39 块合一零缺陷空白母版** `rigvon_scx_standard.dwg`、8 种自定义线型 `rigvon_scx.lin`、39 块实测精确尺寸目录 `scx_native_blocks.json`
- `engine/`：4 个通用生产脚本：
  - `extract_orig_dwg.py`：任意客户装修 `.dwg` 自动视图聚类勘察 + 0.05mm 极细底图提取 + 500/1000mm 坐标网格图生成
  - `scx_project_runner.py`：配置驱动一键成图引擎（内置三门禁自动质检与 1 秒离线预演）
  - `scx_builder.py` & `cad_engine.py`：沈晨笑标准版画图与几何避障核心库
  - `qa_render.py`：180 DPI 全页 + 450 DPI 关键接点视觉验收渲染器
- `examples/`：[project_spec.example.json](examples/project_spec.example.json)（可直接复制修改的标准项目配置模板）
- `autocad-mac-mcp/`：深度加固的 Mac AutoCAD MCP 服务（强制原生 `ABC` 键盘免疫豆包/搜狗输入法吞字符、支持中文用户名、自动检测 AutoCAD 2024–2026、5K/6K 屏幕截图防超限）
- `tools/autocad_viewport_guard/`：macOS 26/27 原生菜单栏视口守护程序（`AutoCAD视口守护.app`）

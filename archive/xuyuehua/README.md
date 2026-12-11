# 徐月华版 CAD 施工对接图标准（已归档）

> **归档状态**：本目录保留「睿光智能」第一阶段完成并验收的 **徐月华版（v5.1）** 全套模板、图块数据、生成脚本与绘图规范。
> 自 2026-12-11 起，睿光智能主标准切换为 **沈晨笑版**（以《锦江府KNX智能施工图》为母版基准）。

## 已归档资产清单

- `templates/`
  - `rigvon_standard.dwg`：徐月华版零缺陷空白母版（19 个干净图块，含 13 个 1:1 归心公司原版图块与满宽 `RV_LEGEND_BAR`）
  - `rigvon_native_blocks.json`：从徐月华版人工原图提取的 13 个 1:1 `(0,0)` 归心原版图块矢量库
  - `knx_system_diagram_tpl.lsp`：徐月华版 KNX 强弱电箱及系统图矢量母版
  - `rigvon_template.dwg`：早期江山云著图框提取母版
- `scripts/`
  - `build_standard_template.py` / `extract_rigvon_native_blocks.py`：徐月华版母版与 1:1 图块构建脚本
  - `rigvon_layout_engine.py` / `build_longxiwan_v4.py` / `export_lxw_bases_v4.py`：珑玺湾 11-2-803（11 页，v5.1）全自动生成与底图打包脚本
  - 早期江山云著 3-1101（13 页）复刻及迭代脚本
- `docs/rigvon-cad-spec-xuyuehua-v1.md`：徐月华版首版绘图规范提取报告
- `skill/`：归档时点的 `rigvon-cad-drawing` 徐月华版 Skill 快照（`SKILL.md` 与 `references/drawing-rules.md`）

## 已验收里程碑

- **江山云著 3-1101**：13 页全套复刻通过。
- **珑玺湾 11-2-803**：11 页（封面 + `P001–P010`）通过 400 DPI 1:1 图块级与 220 DPI 全页显微镜核查（`P003` 0 撞墙、`P006` 50/50 原生 `SPLINE` 全部接入真实 `75射灯孔`/吊灯孔、13 个公司原版图块 1:1 像素对齐）。

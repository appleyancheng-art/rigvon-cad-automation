# 睿光智能 CAD 施工对接图自动化（内部分发生产版 v3.0）

> **更新日期**：`2026-12-12` ｜ **分发仓库**：`https://github.com/appleyancheng-art/rigvon-cad-automation`

本仓库是给同事电脑及所有 AI 编程助手（**Codex / Antigravity / Claude Code / Cursor / 豆包 / Trae**）直接安装的**纯净生产分发版**。

## 最高优先级执行铁律（严禁违背）

1. **必须先读 Skill 与图鉴**：画任何图纸前，先读取 `skill/rigvon-cad-drawing/SKILL.md`、`skill/rigvon-cad-drawing/references/drawing-rules.md` 与 `skill/rigvon-cad-drawing/references/scx_symbol_catalog.png`（39 个内置标准图块 + 8 种线型图鉴）。
2. **严禁手搓画图**：严禁在空白图或客户原图里手画图框、图例、标题栏、电箱、面板、灯具！必须走内置 39 块母版 `templates/rigvon_scx_standard.dwg` 与统一引擎 `engine/scx_project_runner.py`。
3. **强制 5 步流水线**：
   - 第 1 步：`engine/extract_orig_dwg.py --inspect` 勘察客户原始 `.dwg` 的平面/天花区域；
   - 第 2 步：`engine/extract_orig_dwg.py --extract` 提取 `0.05mm` 极细灰阶底图与带 500/1000mm 坐标标尺的 `plan_grid.png` / `ceil_grid.png`，结合方案 PDF 读出真实坐标；
   - 第 3 步：参照 `examples/project_spec.example.json` 填写 `project_spec.json`；
   - 第 4 步：运行 `engine/scx_project_runner.py --spec <json> --preview-only`，**三门禁 QA（交叉/压设备/端点缝隙）必须全为 `0 / 0 / 0`** 并读图复核 `preview_P003..P006.png`；
   - 第 5 步：运行 `engine/scx_project_runner.py --spec <json>` 实机成图，读图验收自动生成的 180/450 DPI `*_qa/*.png` 后再交付。
4. **Mac AutoCAD 铁律**：保持 `METALMODE = 1`（严禁设 `0` 造成缩放汉字乱码）；严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA`；不要用命令行 `_.-INSERT`。

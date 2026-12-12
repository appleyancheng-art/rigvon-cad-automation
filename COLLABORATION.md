# Antigravity × Codex 双 Agent 协同开发与出图手册

本文档规范 **Antigravity** 与 **Codex** 在本项目工作区（GitHub: `appleyancheng-art/rigvon-cad-automation`）中的无缝接力与高效协作。

---

## 一、双 Agent 优势分工矩阵

| 任务类型 | 推荐主责 Agent | 协作者 | 说明 |
| :--- | :---: | :---: | :--- |
| **通用算法与离线工程开发**：PDF 方案解析器重构、通用新项目 CLI、正交布线与避障路由算法、尺寸无碰撞算法、新增 DIN 模块/图块矢量定义（`scx_custom_symbols.py`）、单测与重构 | **Codex** | Antigravity | 无需独占 AutoCAD 焦点；可用 `--preview-only` 1 秒产出 PIL 走线预演图快速迭代 |
| **AutoCAD 实机联调与端到端出图**：母版维护（`rigvon_scx_standard.dwg`）、8 种线型重载、真实批量出图、处理 macOS 弹窗/选项板/输入法异常 | **Antigravity** | Codex | 具备原生 `autocad` MCP + `cua-driver` 桌面控制与多模态实时截图能力 |
| **双门禁视觉质检（200 DPI 全页 + 400 DPI 显微镜特写）**：人工目视级查错（压字、错位、丢线、漏点位、线型文字显示） | **Antigravity / Codex 均可** | 互审 | 渲染结果统一落盘于 `workspace_data/<project>_qa/`，另一方随时可读取复审 |
| **文档、Skill 与 GitHub 同步**：更新 `HANDOFF_STATE.md`、规范文档、Skill 镜像与 `git push` | **当次执笔方** | — | 谁改动谁收尾，离场前必须刷新 `HANDOFF_STATE.md` |

---

## 二、防冲突与交接协议（核心纪律）

### 1. AutoCAD 单写者锁（`~/.acmcp/agent.lock`）
Mac 版 AutoCAD 2026 的 `autocad-mac-mcp` 通过 AppleScript 激活窗口并向命令行输入 `(load "~/.acmcp/run.lsp")`。若两个 Agent 同时驱动，会导致焦点互抢、按键错乱或弹窗卡死。

- **上锁前检查**：查看 `~/.acmcp/agent.lock` 是否存在；若存在且对应 PID 仍在运行，**禁止启动 AutoCAD 任务**，等待其释放或提示用户确认。
- **获取锁**：写入一行 JSON/文本，例如：`agent=codex pid=12345 started=2026-12-12T12:00:00+08:00 task=build_longxiwan_scx`。
- **释放锁**：任务结束后，关闭临时工作图 `_*.dwg`（不留未保存弹窗），删除 `~/.acmcp/agent.lock`。

### 2. 接力交接（Baton Pass）标准动作
每次从一个 Agent 切换到另一个 Agent 前，离场方必须完成：
1. 确保所有新建/修改脚本**无硬编码路径**且通过至少 `--preview-only` 或 `py_compile` 检查。
2. **强制更新 GitHub 日期标记与交接看板**：
   - 刷新 `README.md` 顶部 **`最近更新日期：YYYY-MM-DD`** 与「最近更新记录」表；
   - 在 `CHANGELOG.md` 顶部追加带明确日期（`## [vX.Y] - YYYY-MM-DD`）的变更项；
   - 更新根目录 **`HANDOFF_STATE.md`**（最后编辑者、日期时间、Commit Hash、已完成里程碑与下一棒待办）；
   - `git commit` 信息必须包含明确更新日期 `[YYYY-MM-DD]`。
3. 若修改了 `skill/rigvon-cad-drawing/`，运行 `./setup.sh --sync-skill` 同步至 Antigravity 与 Codex 全局目录。
4. 执行 `git status`（核实无 `samples/` / `outputs/` / `workspace_data/` 泄露）→ `git commit` → 独立 `git push origin main`。

---

## 三、双端环境与 MCP 挂载配置

### 1. Antigravity（`~/.gemini/config/mcp_config.json`）
```json
{
  "mcpServers": {
    "autocad": {
      "command": "uv",
      "args": [
        "run",
        "--script",
        "<REPO_DIR>/autocad-mac-mcp/server.py"
      ],
      "env": {
        "ACMCP_BUNDLE_ID": "com.autodesk.AutoCAD2026"
      }
    }
  }
}
```

### 2. Codex（`~/.codex/config.toml`）
如需 Codex 直接调用 AutoCAD MCP 工具（注意遵守单写者锁协议），可在 `~/.codex/config.toml` 追加：
```toml
[mcp_servers.autocad]
command = "uv"
args = ["run", "--script", "<REPO_DIR>/autocad-mac-mcp/server.py"]

[mcp_servers.autocad.env]
ACMCP_BUNDLE_ID = "com.autodesk.AutoCAD2026"
```
> 提示：即便不配置 Codex 的 `autocad` MCP，Codex 也可以直接通过终端运行 `uv run --with "mcp>=1.2,<2" --with pyproj --with pymupdf python3 scripts/xxx.py` 调用仓库内 `autocad-mac-mcp/server.py`，或用 `--preview-only` 离线完成算法验证后交由 Antigravity 实机出图。

### 3. Skill 自动双端同步
执行 `./setup.sh`（或 `./setup.sh --sync-skill`）会自动将 `<REPO_DIR>` 替换为当前机器真实路径，同步写入：
- `~/.gemini/config/skills/rigvon-cad-drawing/`（Antigravity）
- `~/.codex/skills/rigvon-cad-drawing/`（Codex）

---

## 四、新项目 6 步标准生产流水线（SOP）

当收到一个新客户项目的「**Keynote/PDF 方案 + 装修公司原始 CAD（`.dwg`）**」时，按此流水线推进：

1. **资料入库**：将客户原始 `.dwg` 与方案 `.pdf` 放入 `samples/<项目简称>/`（已被 `.gitignore` 忽略，不入 Git）。
2. **双源解析（可由 Codex 离线完成）**：
   - 解析方案 PDF 全页（特别是报价单 BOM：机柜型号、模块清单、面板 4/8 键数量、人在传感器数量、开合帘/卷帘电机数量、射灯 75/55 数量、格栅灯、高/中/低/木作灯带与驱动数量、线材型号）。
   - 勘察原始 `.dwg` 包含哪些底图（平面图、天花吊顶图与真实空调风口、强弱电箱 `Q/R`、是否有插座点位图），**按需决定图页清单（`P000–P008` 或 `P000–P009`，严禁虚构不存在的系统或插座）**。
3. **缺项图块补齐（Codex 擅长）**：凡 `templates/rigvon_scx_standard.dwg` 24 个基础块 + `scripts/scx_custom_symbols.py` 14 个扩展块中尚未涵盖的设备/模块，按沈晨笑线图风格新增 1:1 归心图块至 `scripts/scx_custom_symbols.py`。
4. **离线走线预演与三门禁自动质检（Codex 擅长，1 秒出图）**：编写或调用生成脚本先跑 `--preview-only`，生成 `workspace_data/<项目>_qa/preview_*.png` 并强制通过 `scx_builder` 三项自动化几何门禁：`find_ortho_crossings() == 0`（零交叉）、`find_wire_device_overlaps() == 0`（严禁线段与任何非目标设备重叠/擦边，留 `>=45–60mm` 净距）、`find_endpoint_gaps() == 0`（按 AutoCAD 块真实边界 `local * sx / PLAN_S` 精确裁切，0.00mm 齐边直连、放大无断缝）。
5. **AutoCAD 2026 实机成图与合并导出（单写者锁）**：
   - 基于零缺陷空白母版 `templates/rigvon_scx_standard.dwg` 加载 8 种线型与自定义图块 → 构建灰阶/彩色底图块 → 一次性 `flush` 全部实体 → 保存可编辑 `.dwg` → 单次 `run_lisp` 批量导出 ISO A3 PDF → 合并为带中文书签的 `_全N页.pdf`。
6. **双门禁显微镜视觉验收**：渲染全部页面（180–220 DPI）与关键节点 400 DPI 放大图（`P001` 模块排布、`P003` 图例与走线、`P005` 平行双线文字、`P008` 定位尺寸），逐张人工目视确认零瑕疵后交付。

---

## 五、Mac 版 AutoCAD 2026 十大血泪避坑铁律（必看）

1. **严禁设置 `BACKGROUNDPLOT` 或 `FILEDIA`**：Mac 版 AutoCAD 2026 拒绝这两个系统变量并直接抛出 AutoLISP 异常。
2. **禁止命令行 `_.-INSERT` 插块**：统一比例块提示数不一致且外部路径极易卡死；一律使用纯 `entmake INSERT`，且 **绝对禁止给 `INSERT` 附带组码 `48`（ltscale）**。
3. **`LWPOLYLINE` 定宽组码 `(43 . cw)` 顺序严格**：必须放在 `(100 . "AcDbPolyline") (90 . N) (70 . flag)` **之后**，否则线宽静默退化为 0。
4. **中文输入法（豆包等）吞首字符 `(`**：`autocad-mac-mcp/server.py` 已内置 `TISCopyCurrentASCIICapableKeyboardInputSource` 双次切 ABC 逻辑，批量脚本统一设置 `ACMCP_KEEP_FOCUS=1`。
5. **复杂线型线上文字不显示的根因**：原图 `cable_text` 绑定了 Mac 缺失的 Windows SHX 字体；必须将 `Standard` 与 `cable_text` 字体映射为 `Arial Unicode MS`、清空大字体 `(4 . "")`，再用 `EXPERT=5` 重载 `templates/rigvon_scx.lin`。
6. **AutoCAD `.lin` 线型名禁含 `*`**：`*` 为 AutoCAD 符号名通配符，名称统一用 `X` 代替（`BVR2X4_LINE`、`BV2X1.5_LINE`、`RVV2X1.5_LINE`），引号内显示文字保留 `*`；描述栏用纯 ASCII `-` 避免 `acadiso.lin` 乱码。
7. **`_.-PURGE _B * _N` 误删未引用新块**：清理旧块前必须先临时插入全部要保留的 `SCX_*` 块作护盾，Purge 完再清空 Modelspace。
8. **弹窗点击需先激活 AutoCAD**：`server.py` 的 `autocad_dialog(press=...)` 已修复为点击前先 `activate` AutoCAD，防止后台状态下「不保存」点击失效。
9. **右侧大面积深灰黑边异常**：并非脚本损坏，是 AutoCAD 面板状态异常；在 AutoCAD 顶部菜单执行「**窗口 → 重置选项板**」即可瞬时恢复全宽画布。
10. **批量出图必须单次串行 `_.-PLOT`**：将全部页的 `_.-PLOT` 放进一次 `run_lisp` 中串行执行，避免多次焦点切换和弹窗中断。
11. **AutoCAD 2026 (`25.1.60.211`) 在 macOS 26/27 (Tahoe) 下拉大/全屏右侧大灰块 & 严禁关 Metal**：实测根因是 `NSSplitView` 内层水平分割条（`AXSplitter`）不随窗口缩放更新；**严禁**为修灰块将 `METALMODE` 设为 `0`（OpenGL 会导致 Apple Silicon 缩放中文 TrueType 字形纹理缓存串字乱码！）。正确方案为**保持 `METALMODE = 1`** 并安装原生菜单栏守护 `AutoCAD视口守护.app`（`bash tools/autocad_viewport_guard/install.sh`）。
12. **AppleScript `-1719` 需区分权限与启动期**：AutoCAD 重启瞬间 `menu bar 1` 尚未就绪也会抛出 `-1719`（无效的索引），`autocad-mac-mcp/server.py` 已修正为仅在错误文本包含 `"不允许辅助访问"` 或 `"not allowed assistive access"` 时报错提示重授辅助功能权限。

# 项目协作者与 AI 同步规则

1. **GitHub 自动同步**：本项目远程仓库为 `appleyancheng-art/rigvon-cad-automation`（Private）。每次对脚本、模板、文档或 Skill 进行打磨修改并验证通过后，自动执行 `git add`、`git commit` 与 `git push origin main`。
2. **Skill 双向同步**：修改 Skill 时需同时更新仓库内的 `skill/rigvon-cad-drawing/` 与本机全局目录 `~/.gemini/config/skills/rigvon-cad-drawing/`，确保 GitHub 与本地环境一致。
3. **隐私保护**：严禁将客户真实工程 `.dwg` 原图（`samples/`）或带客户信息的输出图纸（`outputs/`）提交到 Git。

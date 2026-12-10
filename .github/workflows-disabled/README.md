# 已停用的工作流（历史参考）

本目录存放仓库早期使用过的 GitHub Actions 工作流：`ci.yml`（push/PR 触发）与 `daily.yml`（cron 07:30 抓取发布）。

**2026-12-10 起本仓库禁用 GitHub Actions**（见 `AGENTS.md` 第 2 节）：

- 不触发、不启用、不新建 workflow；
- CI、构建、发布、部署全部在开发机本地与既有 Docker 环境完成；
- 定时采集由 `compose.yaml` 的 `scheduler` 服务负责。

把文件放在 `workflows-disabled/` 而不是 `.github/workflows/`，是为了让 GitHub 不把它们识别为可执行工作流。

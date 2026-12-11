# Stage 6.12 UI 截图证据包

- 生成时间：见 screenshot_index.json 的 generated_at
- 环境：真实生产容器 fundana:1.0.19（GIT_SHA 见索引），http://127.0.0.1:8091/
- 渲染方式：真实 Chrome headless（CDP 驱动，`audit/ui/stage612/_tools/cdp.mjs`），加载真实生产数据；无设计稿、无合成图、无 DOM 拼接。
- 视口：桌面 1440×900；移动 390×844（DPR 1，mobile 模拟）。
- 分组：
  - `baseline/` 部署前基线（1.0.18），记录问题现场；
  - `after/` 修复后本地渲染（1.0.19 代码、部署前镜像）；
  - `deployed/` **部署后在 1.0.19 生产容器上重拍**，覆盖状态与空态修复以此组为准。

## 本轮验证到的点
- 覆盖状态：概览首屏「正式净值日 2026-12-10 · 状态：证据未就绪（无冻结覆盖证据）」，来自 /api/v1/coverage/status，不再把 freshness 的 12-04 与发布日混排（F-78 / UI-A）。
- 移动端 390 宽：document.scrollWidth = 390，visualViewport.scale = 1，无横向溢出（UI-E）。
- 不存在基金：给出原因说明与「返回榜单 / 重新输入代码 / 搜索基金」三个动作，不再裸错误码（UI-D）。
- 研究页：正式增强榜 1 年窗口 11 只，观察池 398 只，与后端一致（UI-B）。
- 跟踪页：口径说明按交易日累积，不写死「1 个交易日」（UI-C）。

## 已知边界
- 覆盖证据在部署后首日仍为 `unverified`：gen100 的 run_context_v2 建于迁移 0064 之前，没有冻结证据。下一次真实发布（21:30 窗口或手动）写入 coverage_evidence_json 后，同一位置应变为「合格 / 目标日 / 覆盖率」，届时需再拍一张替换 `deployed/dep_overview_desktop.png`。
- 移动端截图只覆盖四个主路由；其余路由在 baseline 组有桌面版。

## 索引字段（screenshot_index.json）
screenshot_id / relative_path / route / page_name / entry_path / scenario / viewport / capture_time / environment / git_sha / image_id / publication_id / data_as_of / fixture_or_real / feature_ids / notes / group。字段缺失自检见 `field_missing_counts`（当前为空）。

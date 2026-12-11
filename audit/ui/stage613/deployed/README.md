# Fundana UI 截图证据 · Stage 6.13（1.0.22 生产部署）

全部截图取自生产容器 fundana-api 对外服务的前端（真实生产数据，非 mock、非本地静态文件）。

## 采集口径

| 项 | 值 |
| --- | --- |
| 采集时间 | 2026-12-11T08:55:39.872Z |
| git_sha | 0e9fdca（完整 0e9fdcae8f0b488d75edec447abdbe944fd43b47） |
| 镜像 | fundana:1.0.22 / sha256:2404fe1284f23fcd0afca1fcd821b4e9da4fb709447aa2e1b9f5b14beec4e0e5 |
| 应用版本（healthz code_version） | 1.0.22 |
| 发布 | generation 100 / publication 19d13f5a71a5469fa7a93078370b418a |
| 数据截止 | 净值 2026-12-10 / 指标 2026-12-10 |
| 环境 | deployed production, fundana-api container, http://127.0.0.1:8091/ (LAN 192.168.0.151:8091) |
| 数据性质 | real |
| 视口 | 桌面 1440x900，移动 390x844 |
| 截图数 | 24 |

采集器：_tools/capture613_meta.mjs（CDP headless Chrome，复用 audit/ui/stage612/_tools/cdp.mjs），原始事实 _tools/deployed_facts_1022.json。

## 文件

- screenshot_index.json —— 每张图的路径、路由、视口、feature_ids、git_sha、image_id、app_version、publication、data_as_of、environment、fixture_or_real、采集时间。
- route_inventory.json —— 16 个路由的名称/导航分组/活动项/渲染行数/滚动宽度，用于核对每条路由都有入口且有截图。
- feature_entry_matrix.json —— UI-01 至 UI-06 六项要求的入口、截图与结论。
- user_journeys.json —— 6 条用户旅程与逐步截图。
- deployed/*.png —— 24 张实际截图。

## 结论边界

- 截图证明渲染与信息可达，不证明数据正确性；数据口径结论在 audit/reports/current/ 五份报告中。
- 覆盖状态 unverified 是如实呈现（gen100 上下文建于 0064 之前），不是 UI 缺陷，也不得在 UI 上修饰为正常。
- 该包不入 Git，也不作为 GitHub Release 资产上传。

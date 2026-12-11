# Fundana 前端 UI/UX 基线走查（Stage 6.12 · 阶段 1）

- 采集时间：2026-12-11 11:24–11:41（Asia/Shanghai）
- 目标环境：`http://127.0.0.1:8091/`（api 容器同端口服务前端），GET `/` 返回 200 / 1838 B
- 数据快照：run `20261211T073802-screen-2e8975`，publication generation 100，`19d13f5a71a5469fa7a93078370b418a`
- 采集方式：Chrome 143 headless（CDP 直连，无第三方依赖）1440x900 / 390x844；每路由等待 `#main .loading` 消失后截图
- 只读约束：仅 GET；未点击「加入收藏 / 星标 / 移除 / 导出 CSV / 下载」等会发起写操作或下载的控件
- 截图 61 张，索引见 `audit/ui/stage612/baseline_index.json`

## 0. 一句话结论

功能面很全（16 个视图、9 个榜单、10 个详情页签、4 组研究视图都能出真实数据），但**首屏密度与列宽控制失控**：榜单 31 列在 1440 下要横向滚动 1171px，hero 右列 44% 永久留白，移动端导航 810px 塞进 362px。文案层存在**写死的历史说明与实际数据不一致**（跟踪榜「只积累 1 个交易日」、研究页「增强债正式榜为 0 只」），以及大量内部英文枚举直接外露（`strict_overlay`、`not_ready`、`LEVEL_2`、`warning`）。

---

## 1. 路由清单（16 个视图）

路由分发：`web/app.js:844 route()`，视图表 `web/app.js:825 VIEWS`；导航入口 `web/index.html:17-33`（15 个）。`#/fund` 无代码时是与 `#/fund/:code` 同一视图的另一状态。

| # | route | 页面名 | 代码位置（app.js） | 主要区块 | 可用交互 |
|---|---|---|---|---|---|
| 1 | `#/overview` | 概览 | `renderOverview` :887 | hero（候选池/净值观测/当日可申购/正式入选）→ 近一年横截面 4 卡 → 年化收益分布 + 各风格表现 → 筛选漏斗 → 风格分布 + 淘汰原因 → 稳健榜前 10 | 无筛选；`i` 图标 tooltip；前 10 行可点进详情；无图表交互 |
| 2 | `#/rankings` | 榜单 | `renderRankings` :1334 | 9 个榜单按钮 → 搜索/风格/排序/筛选 → 区间收益·年化 / 同家族去重 / 导出 → 31 列表格 → 分页 | 切榜（9）、关键字搜索、风格下拉（10）、排序下拉（11）、区间收益↔年化、去重、导出 CSV、上一页/下一页、行内勾选对比（≤3）、星标（写）、行点击进详情 |
| 3 | `#/tracker` | 跟踪榜 | `renderTracker` :1257 | 4 张统计卡（已记交易日/在榜/已退出/出现≥3次）→ 13 列表格 | 「含已退出」复选、行点击进详情 |
| 4 | `#/compare` | 基金对比 | `renderCompare` :2947 | 代码输入 + 对比按钮 → 归一化净值 → 年度收益 | 输入 1–3 个代码、对比；空态提示「至少需要 2 只基金」 |
| 5 | `#/watchlist` | 自选（页内标题「收藏」） | `renderWatchlist` :3087 | 添加行（代码+备注）→ 10 列表格 | 加入收藏（写）、移除（写）、行点击进详情 |
| 6 | `#/locked` | 持有期 | `renderLocked` :2821 | 4 张统计卡 → 持有期档位分布 → 筛选器 → 17 列表格 | 受限类型下拉（3）、档位按钮（5）、区间收益/年化、导出 CSV、分页 |
| 7 | `#/research` | 研究 | `renderResearch` :3282 | 影子榜窗口选择 → 影子榜复算（3 卡+表）→ 增强观察池 → v9/v10 排序影子 → v9/v10 影子前瞻 | 窗口下拉（365/730/1095/1825）、重新载入 |
| 8 | `#/diagnostics` | 诊断 | `renderDiagnostics` :3518；预览 `previewDiagnostic` :3540 | 11 个诊断 CSV 卡片 → 点击后表格预览（前 500 行） | 卡片点击预览；无排序/筛选/关闭/返回 |
| 9 | `#/quality` | 质量 | `renderQuality` :430 | 4 张卡（净值行数/有效日/年龄/最近门禁）→ 数据源成功率 → 字段缺失率 → 跨源核对 → 发布门禁历史 → 覆盖标记 → 幸存者偏差 | 7/30/90 天切换 |
| 10 | `#/alerts` | 告警 | `renderAlerts` :737 | 统计卡 → 告警明细 → 按类型 → 口径说明 | 榜筛选（全部/收益精选10/核心精选50/稳健/增强）、刷新 |
| 11 | `#/api-health` | API健康 | `renderApiHealth` :599 | 4 张卡 → 接口清单（21 行）→ 异常与降级详情 → 按来源分卡 → 健康度口径 | 1/7/30 天、刷新 |
| 12 | `#/forward` | 前瞻 | `renderForward` :314 | 4 张卡（证据等级/cohort 数/成熟观测/最近到期）→ cohort 一览 → 观察期进度 → 按观察期对比 → 证据等级说明 | 无 |
| 13 | `#/report` | 报告 | `renderReport` :3234 | 3 张卡（文件数/发布时刻/总字节）→ summary.md（`<pre>` 原文）→ 文件清单前 60 | 文件下载链接（GET 下载，未点击） |
| 14 | `#/runs` | 运行 | `renderRuns` :3175 | 溯源卡 → 运行历史（30 行）→ 抓取状态（状态分布 + 按来源） | 无 |
| 15 | `#/database` | 数据库 | `renderDatabase` :2912 | 3 张卡 → 占用构成表 | 无 |
| 16 | `#/fund/:code` | 基金详情 | `renderFund` :1506；hero :1551；页签 :1577/:1600 | hero（净值/年化/回撤/规模 + 4 徽章）→ 10 个页签 | 页签切换（10）、决策页签「对比轮次」下拉、净值页签日期/每页/预设/分页、费用页签「计算」、星标（写）；`?tab=` 深链同步 |

> 详情页 tab 与关注点：概览（九周期表 + 同类分位 + 净值曲线 + 筛选结论）、决策（排名走势、决策快照、反事实、跨源校验、原因码）、业绩（年度收益/区间涨跌）、净值明细（逐日行 + 分页）、风险（回撤/尾部）、因子、持仓、费用、经理、档案。

---

## 2. 功能入口映射草表

availability 取值：`implemented`（代码存在）/`reachable`（有可达入口）/`working`（实测有数据且交互生效）/`missing`/`hidden`/`broken`/`research_only`。

| feature_id | name | audience | backend API | frontend 路由 | entry_path | availability | 备注 |
|---|---|---|---|---|---|---|---|
| F01 | 全市场横截面概览 | 投资决策 | `/overview`, `/stats/storage`, `/publications/current`, `/market/summary`, `/rankings?board=bond_stable&limit=10` | `#/overview` | 顶部导航「概览」 | working | 日期口径与榜单不一致（见 P1-2） |
| F02 | 榜单浏览与筛选 | 投资决策 | `/rankings`, `/meta/labels` | `#/rankings` | 导航「榜单」 | working | 9 榜：稳健 33 / 增强 11 / 长期 20 / 核心 43 / 收益 10 / 新锐 30 / 观察 106 / 持有期 14 / 增强观察池 398 |
| F03 | 单只基金详情（10 页签） | 投资决策 | `/funds/{code}`, `/funds/{code}/decision`, `/peer`, `/nav`, `/nav/rows`, `/periods`, `/drawdown`, `/rank-history` | `#/fund/:code` | 榜单行 / 搜索下拉 / 跟踪行 / 自选行 / 手动输入代码 | working | 10 页签全部渲染；`?tab=` 可深链 |
| F04 | 多基金对比 | 投资决策 | `/compare?codes=` | `#/compare?codes=` | 导航「对比」/ 榜单勾选「去对比」 | working | 3 只实测；1 只→提示至少 2 只 |
| F05 | 自选列表 | 投资决策 | `/watchlist` | `#/watchlist` | 导航「自选」 | working | 存量 4 只 |
| F06 | 加/删自选与星标 | 投资决策 | `POST /watchlist`、`DELETE /watchlist/{code}`（app.js:295/:103/:3167） | 全局 | 星标按钮 / 「加入收藏」/「移除」 | implemented+reachable（**写，未实测**） | 只读约束下未触发 |
| F07 | 持有期受限清单 | 投资决策 | `/locked` | `#/locked` | 导航「持有期」 | working | 14 只；档位分布 9/2/0/0 + 未判定 3 |
| F08 | 跨交易日跟踪榜 | 研究/决策 | `/tracker` | `#/tracker` | 导航「跟踪」 | working | 18 个交易日、44 在榜、237 已退出 |
| F09 | 增强债影子榜（换窗口复算） | 研究 | `/research/enhanced_shadow?window=` | `#/research` | 研究页窗口下拉 | research_only / **broken** | 365/1095/1825 均未生成（404），UI 降级为警告且文案重复（P1-3） |
| F10 | 增强观察池（near-miss） | 研究 | `/research/enhanced_watch` | `#/research`；`#/rankings?board=bond_enhanced_watch` | 研究页 / 榜单第 9 个按钮 | research_only + working | 398 只，页面只显示 36 只 |
| F11 | v9/v10 排序影子 | 研究 | `/research/shadow_rank?limit=40` | `#/research` | 研究页第二段 | research_only + working | 有 meta 重合度（Jaccard） |
| F12 | v9/v10 影子前瞻 | 研究 | `/shadow-forward/summary` | `#/research` | 研究页第三段 | research_only + working | — |
| F13 | 诊断 CSV 预览 | 研究/数据 | `/diagnostics`, `/diagnostics/{name}` | `#/diagnostics` | 导航「诊断」→ 卡片 | working | 11 个文件；最大 coverage.csv 21.68 MB，仅预览 500 行 |
| F14 | 数据质量与发布门禁 | 运维/数据 | `/quality` | `#/quality` | 导航「质量」 | working | 首屏 4 卡 + 6 个表 |
| F15 | 幸存者偏差诊断 | 研究/数据 | `/survivorship` | `#/quality` 页内 | 质量页最下方 | working | 公开目录快照口径 |
| F16 | 产品告警 | 投资决策 | `/alerts` | `#/alerts` | 导航「告警」 | working | 15 条明细 |
| F17 | API 健康 | 运维 | `/api-health`, `/healthz` | `#/api-health` | 导航「API健康」 | working（数据不全） | 21 接口中 9 个 label 为「未知来源」 |
| F18 | 前瞻验证（cohort） | 研究 | `/forward/summary` | `#/forward` | 导航「前瞻」 | working | 24 cohort，1,360 成熟观测 |
| F19 | 发布报告与产物 | 运维/数据 | `/publications/current`, `/publications/summary`, `/publications/files/{path}` | `#/report` | 导航「报告」 | working（渲染缺陷） | 250 文件 / 27.37 MB；summary.md 未渲染 Markdown |
| F20 | 运行状态与溯源 | 运维 | `/runs?limit=30`, `/operations/status` | `#/runs` | 导航「运行」 | working | 溯源通过，12 张源表 16,621,316 行 |
| F21 | 数据库与存储 | 运维 | `/stats/storage` | `#/database` | 导航「数据库」 | working | — |
| F22 | 全局基金搜索 | 投资决策 | `/search?q=&limit=8` | 全局 | 顶栏搜索框 | working | 下拉 8 条，含代码/名称/风格 |
| F23 | 榜单/持有期导出 CSV | 投资/研究 | 无（前端生成） | `#/rankings`、`#/locked` | 工具条「导出 CSV」 | implemented+reachable（**未实测**） | 会触发下载，未点击 |
| F24 | 报告文件下载 | 运维 | `/publications/files/{path}` | `#/report` | 文件清单行 | implemented+reachable（**未实测**） | 同上 |
| F25 | 详情页 tab 深链 | 投资决策 | — | `#/fund/:code?tab=` | 详情页页签 | implemented+reachable（未验证刷新） | `history.replaceState` 写回地址栏 |

---

## 3. 实际走查发现的问题

> 每条给 route + 证据（截图文件名 / DOM 文本 / 量测值）。未实测的内容标「未验证」。

### P1 · 影响可用性

**P1-1 榜单 31 列，1440 宽下 47% 列宽在视口外**
- route：`#/rankings`
- 证据：`02_rankings_desktop.png`；量测 `.table-wrap` clientWidth 1310 / scrollWidth **2481**（溢出 1171px），`thead th` 计数 **31**（#、比、代码、名称、净值日期、指标日、日涨跌、正式分、排序分、长期分、风格、近1周…数据质量）。滚动容器无列冻结、无「列显示」开关、无溢出提示。
- 影响：核心排序字段（正式分/排序分）与右侧质量字段无法同屏比较；用户很难判断「按什么在排」。

**P1-2 「最新净值日期」口径三处不一致**
- route：`#/overview` / `#/rankings` / `#/quality`
- 证据：概览 hero 副标题（`01_overview_desktop.png`）：
  `候选池 9,215 只 · 数据截止 2026-12-04（覆盖 94.8%） · 最新 2026-12-10 仅 88.6% · 指标日 2026-12-04 · 20261211T073802-screen-2e8975 · generation 100`
  榜单 meta（`02_rankings_desktop.png`）：`净值 2026-12-10 · 指标 2026-12-10`；质量页（`09_quality_desktop.png`）：`净值有效日 2026-12-04 / 覆盖 94.8% · 最新 2026-12-10 仅 88.6% / 净值年龄 7 天`。
- 影响：同一屏里「数据截止」是 12-04，「净值日期」是 12-10；「最新净值日期」这个用户最关心的字段没有独立标签，被藏在括号里，容易被读成「数据到今天」。

**P1-3 研究页说明与实际发布矛盾，且缺失提示自我重复**
- route：`#/research`（1095 / 365 两种窗口）
- 证据：`07_research_desktop.png`、`47_research_window365_missing.png` 警告框文本：
  `尚未生成 365 天影子榜：尚未生成 365d 影子榜，请先运行 fundana shadow --window 365 请先运行 python3 -m fundana shadow --window 365`
  （同一句重复两次、`<code>` 未生效连成一行）。同页增强观察池提示「增强债 1 年窗口 7 项硬比较 0 只全过」；而 `/api/v1/research/enhanced_watch` 的 meta 仍写 `增强债正式榜为 0 只；本池为距门槛最近的观察名单`，实际 `/rankings?board=bond_enhanced` 返回 **11 只**正式入选，报告页 summary.md 也写「稳健 33 + 增强 11」。
- 影响：同一产品里三套口径互相打脸，研究页的结论不可信。

**P1-4 不存在的基金代码只有裸错误码**
- route：`#/fund/999999`
- 证据：`45_fund_unknown_code.png` —— 页面仅左上角一行红色 `999999`，无 `<h1>`、无「未收录/代码不存在」说明、无返回或重新输入入口。API：`{"ok":false,"error":{"code":"not_found","message":"999999"}}`，前端 `loadFund` 直接 `innerHTML = '<p class="err">' + err.message`（app.js:1546-1547）。
- 影响：错误信息对用户零信息量，且页面看起来是「坏了」。

**P1-5 跟踪榜副标题写死「只积累 1 个交易日」**
- route：`#/tracker`
- 证据：`03_tracker_desktop.png` 副标题原文：「目前只积累了 1 个交易日，所以首批基金的出现次数都是 1、频率都是 100%」；同屏统计卡：已记交易日 **18**、在榜 44、已退出 237、出现≥3 次 158；表格里出现次数 18、频率 100.0%、连续 18。
- 影响：文案把「18 天」说成「1 天」，等于自我否定数据；频率仍恒为 100% 说明区分度指标尚未生效，但页面没有解释。

### P2 · 明显体验缺陷

**P2-6 hero 右列 44% 永久空白（概览 + 详情）**
- route：`#/overview`、`#/fund/472007`
- 证据：`01_overview_desktop.png`、`16_fund_desktop.png`；量测 `.hero` 宽 1312，`grid-template-columns: 730px 522px`，但只有一个子元素 `.hero-main`（730px），右列 522px 空置（44%）。样式 `web/styles.css:184-189`。
- 影响：首屏最贵的位置浪费近一半，四个统计数字挤在左列 2x2。

**P2-7 API 健康：21 个接口里 9 个「未知来源」，异常被折叠进小字**
- route：`#/api-health`
- 证据：`11_api_health_desktop.png`；卡片「健康 / 降级 10 / 3」，小字才写「异常 4 · 未验证 4 · 未注册 0」；表格中 `未知来源 dj_nav_paged / tx_nav / tx_nav_batch / em_zqcc_year / em_index_kline / tx_index_kline / csrc_lifecycle / csrc_lifecycle_pdf / cb_new_composite` 共 9 行（DOM 提取）。
- 影响：运维无法从来源名定位到配置项；异常 4 个是比「降级 3」更该被看见的状态。

**P2-8 发布报告的 summary.md 原样输出 Markdown**
- route：`#/report`
- 证据：`13_report_desktop.png` —— `<pre class="md">` 内可见 `# 债券型基金筛选报告`、`> **这不是买入建议。**`、`[report.md](report.md)` 均为纯文本，标题/加粗/链接未渲染，链接不可点；同屏 `证据等级：LEVEL_2**` 原始枚举。
- 影响：报告是给人读的，现在需要人脑解析 Markdown 源码。

**P2-9 内部英文枚举直接外露**
- 证据：`strict_overlay`（`32_rankings_board_enhanced_watch.png`、`07_research_desktop.png` 的「差在哪」列，`checkCn()` 未覆盖该键，app.js:3268-3277）；`not_ready`（`12_forward_desktop.png` 观察状态列）；`LEVEL_2`（前瞻卡、报告 summary）；`warning`（`09_quality_desktop.png` 「最近门禁」）；`lifecycle-sync / corporate-actions / fees-recompute / holdings-repair / maintenance` 与中文模式名混排（`14_runs_desktop.png`）。
- 影响：中文产品里突然出现内部 token，读者无法判断严重程度。

**P2-10 诊断预览「份额代码」重复且无份额类别**
- route：`#/diagnostics` → `family_duplicates.csv`
- 证据：`46_diagnostics_preview_family_dupes.png` —— 富国基金家族 `007616,007616,021430,007616,007617,007618`（同一代码重复 3 次）；博时 `003566` 重复 4 次；全表无 A/C/D 类别列。
- 影响：这张表本意是「同家族重复入榜」，现在既看不出是哪几个份额，也像是数据重复 bug。
- 关联：卡片里 `manager_blocked.csv`、`relief_candidates.csv` 两个文件没有中文名（`08_diagnostics_desktop.png`），`DIAG_CN` 映射缺失。

**P2-11 「核心精选（50）」实际 43 只**
- route：`#/rankings` → 核心精选
- 证据：`30_rankings_board_core10.png` 同页按钮文案「核心精选（50）」；API `/rankings?board=bond_core` meta.total = **43**；页面无「不足 50 的原因」说明。
- 影响：与产品自己的「不强制凑固定数量」原则一致，但按钮名与数量不一致且无解释，读者会以为缺数据。

**P2-12 增强观察池静默截断 36/398**
- route：`#/rankings` → 增强观察池（研究）
- 证据：`32_rankings_board_enhanced_watch.png` 工具条「研究池显示 36 / 398 只（非正式入选）」，无分页按钮（榜单页分页在此榜被隐藏）、无导出。
- 影响：362 只不可达；「研究池」实际只能看 9%。

**P2-13 命名不一致：自选 / 收藏**
- route：`#/watchlist`
- 证据：导航写「自选」(`index.html:22`)，页内 `<h1>收藏</h1>`，按钮「加入收藏」（`05_watchlist_desktop.png`）。
- 影响：三个词指同一功能，新用户会怀疑「收藏」是不是另一份清单。

**P2-14 空态/错误态信息量过低且大片留白**
- 证据：`04_compare_desktop.png`（一句「至少需要 2 只基金」+ 700px 空白）、`35_rankings_search_empty.png`（「暂无数据」后整页空白，无「清除筛选」按钮）、`08_diagnostics_desktop.png`（内容 900px 内结束，页脚后全空）。
- 影响：空态没有下一步动作，用户只能靠猜。

### P3 · 观感与一致性

- **P3-15 语义色冲突**：涨用红、跌用绿（`styles.css:12,14`，中国市场习惯），但状态徽章 `.badge.good` 用绿、`.badge.bad` 用红（`styles.css:128-130`）。同一屏里「绿色」既可能是跌、也可能是「健康」。（`09_quality_desktop.png`、`11_api_health_desktop.png`）
- **P3-16 概览副标题裸出 run_id 并断行**：`… · 20261211T073802-screen-2e8975 · generation 100`，在 1440 下被折成两行且从 token 中间断（`01_overview_desktop.png`）。
- **P3-17 榜单首屏三行控件 + 5 句说明**：`02_rankings_desktop.png` 上方约 170px 是纯说明文字（含 9 个榜名、配额、影子榜口径），之后才是 9 个榜按钮、4 个筛选控件、7 个显示控件。
- **P3-18 `#/fund` 无代码时继承上一只基金**：从详情页点品牌/直接改 hash 到 `#/fund`，页面仍渲染 `472007`（`63_fund_entry_desktop.png`），因为 `route()` 只在有 arg 时更新 `state.fund`（app.js:872-876），而输入页需要 `state.fund` 为空（app.js:1507）。
- **P3-19 观察但未验证**：详情页「九周期风险收益」里近 1 周年化 12.16%、夏普显示 `5.00*` 带星号，页面脚注只解释「未达最小观测数显示 —」，未解释 `*`（`16_fund_desktop.png`）。是否为封顶值未验证，需后端口径确认。

---

## 4. 移动端 / 响应式实际表现（390x844）

| 观察点 | 实测 | 截图 |
|---|---|---|
| 顶部导航 | `#nav` 内容宽 **810px**，可视 **362px**，隐藏 448px；`overflow-x:auto` 无滚动条/渐变提示，15 个入口只露出前 6 个（概览…研究） | `55_rankings_mobile.png`、`56_fund_mobile.png` |
| 概览页整体缩放 | `#/overview` 在 390 设备下 `innerWidth` 被撑到 **461**（`scrollWidth` 461 = 布局宽），整页缩至约 0.85；同环境 `#/database`、`#/compare`、`#/rankings` 均为 390/390，问题是概览页独有 | `54_overview_mobile.png` |
| 顶栏高度 | `.topbar` 142px（品牌行 + 导航行 + 整行搜索框），占 844 视口的 17% | 同上 |
| 表格 | `@media (max-width:900px)` 给 `table{min-width:720px}`，表格在容器内横向滚动；详情页九周期表在 390 下只看到「窗口/年化/最大回撤/夏普/观测」，右侧被截 | `56_fund_mobile.png` |
| 卡片栅格 | `.grid.cols-*` 在 ≤620px 收成单列：概览 4 张统计卡各占一整行，首屏只能看到 1 张半 | `54_overview_mobile.png` |
| 筛选器 | 持有期页筛选器换行堆叠成 3 行，按钮与下拉混排 | `60_locked_mobile.png` |
| 搜索 | 移动端搜索框独占一行，展开的下拉覆盖首屏内容（正常行为，但无遮罩/关闭按钮） | `54_overview_mobile.png` |

结论：移动端**可用但不可读**——所有信息都在，靠横向滚动与纵向堆叠；导航与概览页缩放是两处硬伤。

---

## 5. 未覆盖 / 未验证

1. **写操作**：加入收藏、移除、星标、导出 CSV、报告文件下载全部未触发（只读约束），F06/F23/F24 仅到 `implemented+reachable`。
2. **深色模式**：`prefers-color-scheme: dark` 有样式（styles.css:23-27），未截图验证。
3. **键盘可达性与对比度**：只做了视觉观察，未跑 axe/对比度测量，未验证 focus 顺序、`:focus-visible` 在实际 Tab 导航下的表现。
4. **真实触屏手势**：仅用 CDP 视口模拟，未在真机验证双指缩放、惯性滚动、表格横滑手感。
5. **榜单其余 5 个榜**（观察榜/新锐榜/持有期受限榜/增强榜/稳健榜复访）未各出一张首屏，但共用 `loadRankings()` 同一渲染路径；已覆盖 4 个榜的差异状态。
6. **详情页「因子/经理」两个页签**未单独截图（已覆盖 8/10 个页签），渲染路径同 `renderFundTab`。
7. **诊断 11 个 CSV 只点开 1 个**（family_duplicates.csv）；coverage.csv 21.68 MB 未试，预览上限 500 行的性能未验证。
8. **多用户/权限**：页面无登录态，仅在 401 时会 `window.prompt` 要 token（app.js:258-264），该分支未触发。
9. **图表交互**：SVG 图表无 hover/tooltip/zoom 代码，未验证是否可读屏。

---

## 6. 截图索引摘要

| 分组 | 文件 | 数量 |
|---|---|---|
| 路由首屏（16 视图） | `01_overview_desktop` … `16_fund_desktop` | 16 |
| 整页长图 | `17_overview_full` … `27_api_health_full` | 11 |
| 对比（3 只） | `28_compare_3funds_desktop`、`29_compare_3funds_full` | 2 |
| 榜单交互/空态 | `30` … `36` | 7 |
| 详情页签 | `37` … `43`、`61`（未入选基金决策页） | 8 |
| 异常/缺失/筛选态 | `45`、`46`、`47`、`48`、`49`、`50`、`51`、`52` | 8 |
| 全局搜索 | `53_global_search_dropdown` | 1 |
| 移动端 390x844 | `54` … `60` | 7 |
| 入口/状态残留 | `63_fund_entry_desktop` | 1 |
| **合计** | | **61** |

字段说明见 `audit/ui/stage612/baseline_index.json`：`screenshot_id, relative_path, route, page_name, scenario, viewport, capture_time, url`（`relative_path` 相对仓库根）。

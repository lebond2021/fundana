# Stage 6.13 · UI/UX 改造说明

范围：只改 web/index.html、web/app.js、web/styles.css。未 commit、未改 fundana/ 后端、未重启容器。
代码基线：web/index.html 49 行、web/styles.css 529 行、web/app.js 4137 行。
diff 规模（git diff --numstat -- web/）：app.js 492+/123−、index.html 25+/16−、styles.css 108+/2−。

## 0 结论速览

| 项 | 状态 | 关键落点 |
| --- | --- | --- |
| UI-01 导航三层分组 | 已实现 | index.html L17-42；styles.css L73-88、L516-519、L429-435 |
| UI-02 概览状态栏（F-84） | 已实现（datasets 接口 404 时降级） | app.js statusBarHtml L147；renderOverview L1071 |
| UI-03 榜单核心列 + 全部列开关 | 已实现（默认 13 列含 #，语义 12 列） | app.js rankTable L1377、toggleRankCols L1354、decorateRankTable L1655 |
| UI-04 基金详情空态对账 | 已实现（10 个页签全部对账） | app.js noData L463；各 block 见 §2.4 |
| UI-05 报告页安全渲染 | 已实现（下载按钮 404 时自动隐藏） | app.js mdInline L3562、renderMarkdown L3583、renderReport L3691 |
| UI-06 专业区 + API 健康来源 | 已实现 | app.js apiSourceName L752、apiSourceCell L756、loadApiHealth L798 |

## 1 环境与部署事实（决定了几处降级）

- 8091 端口跑的是镜像内静态副本（/app/web），宿主 web/ 改动**不生效**；本阶段按要求只改代码 + 静态验证，线上仍是旧前端。
- 8091 实测：
  - GET /api/v1/coverage/status → 200，data.nav_as_of=2026-12-10、qualified=false、status=unverified、blocked_by=["coverage_evidence_missing"]、full_88/due_97 为 null、generation=100、publication_id=19d13f5a…、note=「该上下文建于 0064 之前，没有冻结覆盖证据」。
  - GET /api/v1/meta/datasets → 404（宿主机代码已实现，镜像未部署）。
  - GET /api/v1/publications/summary.md → 404；/api/v1/publications/summary（JSON）→ 200，summary_md 在其中。
- 因此 UI-02 必须能在 datasets 缺席时只显示覆盖证据；UI-05 的「下载原文」必须能自动消失。

## 2 逐项说明

### 2.1 UI-01 导航分组

**原问题**：15 个入口在一条 flex-wrap 的 nav 里平铺，无层级；窄屏直接换行堆成 2–3 行，挤占首屏且分组语义丢失。

**改法**：
- index.html L17-42：nav#nav 保留（加 aria-label="主导航"），内部改为 3 个 div.nav-group（role="group"，aria-label 分别为 普通用户 / 研究 / 专业），每组第一个子元素是 span.nav-group-title（普通 / 研究 / 专业）。
  - 普通：overview 概览、rankings 榜单、tracker 跟踪、watchlist 自选、compare 对比、locked 持有期
  - 研究：research 研究、forward 前瞻、report 报告
  - 专业：diagnostics 诊断、quality 质量、alerts 告警、api-health API健康、runs 运行、database 数据库
- styles.css L73-88：nav 由 flex-wrap 改为 align-items:center + flex-wrap:nowrap + overflow-x:auto；新增 .nav-group（内联 flex）、.nav-group + .nav-group（border-left 细线 + 左右内距，即三段视觉分隔）、.nav-group-title（10.5px 弱化小标题）、.nav-group a（flex:0 0 auto，不压缩）。
- styles.css L516-519：≤1200px 时 nav a 收紧为 5px 7px / 12.5px，并隐藏 .nav-group-title，仅保留左边框分隔，保证 1440 以下不溢出。
- styles.css L429-435（既有规则沿用）：≤760px nav 独占一行、宽度 100%、横向滚动条 4px。

**组件增删**：新增 .nav-group、.nav-group-title 两个类；没有删除任何入口或样式。15 个 href / data-view 与 route() 的高亮逻辑（app.js L1061-1063 doc.querySelectorAll("#nav a")）完全未动，分组后 active 仍按 data-view 命中。

**剩余问题**：≤1200px 用左边框代替组标题（1440 才同时有标题与分隔）；未做「更多」收纳菜单。

### 2.2 UI-02 概览顶部状态栏（F-84）

**原问题**：概览页没有统一的发布/覆盖状态入口；hero 的 sub 里把 coverageHtml(covParts) 与「指标日」拼成一段，和页面其它处的日期各说各话，且 coverage 缺失时会退化成历史口径文案，看不出「证据未就绪」。

**改法**（app.js）：
- L108 getCoverage()：只读 GET /api/v1/coverage/status，失败缓存 null，不重试、不回填。
- L121 getDatasets()：只读 GET /api/v1/meta/datasets，404/失败缓存 null（当前镜像即 404）。
- L130 coverageEvidenceText(cov)：qualified===true 或 status=qualified → 「合格」good；status=unqualified → 「不合格」bad；stale_evidence → 「证据过期」warn；其余（含接口缺失、unverified）→ 「未验证」warn。**没有把 qualified=false 映射成正常**。
- L138 frozenValueText(d)：frozen_value 为 null 时区分「已冻结（值缺失）」/「未冻结」/「—」，对象值 JSON 化，绝不输出 undefined/NaN。
- L147 statusBarHtml(cov, ds)：渲染**一条**状态行：
  - 正式净值日 = ds.publication.nav_as_of || cov.nav_as_of，两者都没有 → 「未发布」；
  - 指标日 = ds.publication.metric_as_of，有值才加「（发布冻结）」；
  - 覆盖 = cov.full_88.pct（fmtNum 2 位），缺失 → 「覆盖 未就绪」；括号内追 cov.due_97.pct 与 cov.status；
  - 证据 badge = 上面 coverageEvidenceText 的结果；
  - 之后依次是 blocked_by 的中文 chips（复用 COVERAGE_BLOCKED_CN，未登记 key 原样输出）、cov.note、ds.warnings（前缀「接口告警：」）；
  - 最后是 details.status-details：summary 写「数据口径明细（N 个数据集）」；表格 7 列 = 数据集 / 口径 / as_of / 落库时间 / 冻结值 / 状态 / 滞后天数；frozen_matches===false 时在冻结值后加「不一致」badge；ds 为 null 时降级为「数据集清单接口未就绪（/api/v1/meta/datasets 不可用或 404），本栏只显示覆盖证据，不补造数据集日期。」；ds 有但 datasets 为空时另有「数据集清单为空」文案；
  - 容器 title 汇总 generation / publication / business_date。
- L1071 renderOverview()：Promise.all 增加 getCoverage()、getDatasets()（解构 statusCov, statusDs），$main.innerHTML 首行拼 statusBarHtml(statusCov, statusDs)；同时**删除**原来的 fresh / metricAsOf / covParts 三行，hero 的 sub 只剩「候选池 N 只 · run_id · generation」。

**组件增删**：新增 .status-bar（L438-460）一族：.status-line / .status-key / .status-dot / .status-details / .status-warn / .status-blocked / .status-note；页面结构新增一个 #status-bar 与一个 details 表格；删除 hero sub 中的覆盖拼接与指标日两段文案。没有新增请求按钮。

**日期来源纪律**：状态栏日期只有 ds.publication.nav_as_of / ds.publication.metric_as_of / cov.nav_as_of 三个来源；没有用 MAX(nav_date)、今日日期、榜单 meta.nav_as_of 回填（loadRankings 的 meta 文案只写在榜单页自己的 #rank-meta 里）。

**剩余问题**：/meta/datasets 未部署，当前只能看到覆盖证据 + 降级说明；等镜像更新后自动补齐。

### 2.3 UI-03 榜单列治理

**原问题**：rankTable 一次性铺 31 列，首屏全是数字墙；没有 sticky，横向滚动后分不清是哪只基金；也没有「可申购」「所在榜单」这类决策列。

**改法**（app.js）：
- L1348 rankColsPref() / L1351 saveRankColsPref(v) / L1354 toggleRankCols()：localStorage 键 fundana.rankAllCols（"1" 展开全部列），默认 false（只显示核心列）；toggle 只更新 #col-toggle 文案并重跑 loadRankings()，不新增后端请求。
- L1377 rankTable(rows, start, showRank, opts)：内部 th()/td()/cell() 统一产出 data-col 与 col-extra（core=false 的列加 col-extra）；容器 class 在 state.rankAllCols 为 false 时带 cols-compact。新增 opts.boardLabel 用于「所在榜单」。
- L1366 buyableCell(r)：接口没有 buyable_state / purchase_status 时显示灰字「未提供」+ title 说明，**不猜**；confirmed_yes→good、confirmed_no→bad、其它→warn（label 走 labelOf("buyable")）。
- L1272 cmpBox(code, extra)：接受 col-extra，随列开关一起折叠。
- L1234 sortTh(key, label, cls, core)：核心列不加 col-extra。
- L1578 renderRankings()：第二行 toolbar 在「同家族只显示一只」后插入 #col-toggle 按钮（文案 全部列 / 核心列），bond_enhanced_watch（观察池另一套 7 列表格）不显示该按钮。
- L1655 decorateRankTable(body)：固定「首列 + data-col=code 列」（ths:nth-child 加 sticky-col，left 按可见列宽度累加，最后一个加 edge 阴影）；折叠列宽度为 0 自然跳过；横向溢出时插入 .col-hint「显示 X / 共 Y 列（可用「全部列」展开），可横向滚动（首列 / 代码列已固定）」。
- styles.css L463-464：.table-wrap.cols-compact th.col-extra / td.col-extra { display:none }；≤760px 榜单 .table-wrap 取消 max-height（L522-528），首屏直接看到数据行；页面宽度由既有 html,body max-width:100% + .table-wrap max-width:100% 兜底，只滚表格不整页缩放。

**默认列数**：核心列 13 个表头 = #、名次、代码、名称、风格、近1年年化、1年最大回撤、Sharpe、Sortino、Calmar、费率%（1/3/5年）、可申购、所在榜单（# 与 名次 同属「排名」，语义上 12 列）。
**全部列**：37 列（表头 37 个 key，行体 37 个 td，已逐 key 交叉核对一致）。新增列 4 个：sortino、calmar、可申购、所在榜单；**原有列一个都没删**（# 名次 比 ★ 代码 名称 净值日期 指标日 日涨跌 正式分 排序分 长期分 风格 近1周/1月/3月/6月 近1年年化 1年最大回撤 Sharpe 3年回撤 3年覆盖 5年覆盖 5年年化 可比性 风险 最差90日 家族规模 份额规模 经理最短 费率 持有期 数据质量 全部保留）。

**剩余问题**：/api/v1/rankings 行里没有 buyable_state / purchase_status / board 字段，所以「可申购」在真实数据下恒为「未提供」，「所在榜单」只能取 meta.board_label；要让这两列有真值需要后端补字段（本阶段按约束不动后端）。

### 2.4 UI-04 基金详情页签对账与空态

**原问题**：10 个页签里有多处在数据为空时直接留白，图表空态用未定义的 .empty 类；fundHero 在 pick.rank 为 null 时会打印 "null"；decisionBlock 在只有 pick 没有 decision 时同样空白。

**改法**：
- L463 noData(title, reason)：统一空态卡「该基金没有此项数据：原因」（empty-state 容器 + muted 说明）。
- 页签与空态逐项对账（FUND_TABS L1881 共 10 项，见 §5 对账差异）：
  1. overview 概览：overviewMetrics L1952（metrics 空 → noData「九周期风险收益」）、navCard/navSvg L2379（点数 <2 → noData）、decisionBlock L2027（decision 与 pick 都空 → noData「筛选结论」；pick.rank 为 null → 「—」）。
  2. decision 决策：decisionCard L3007（!d → notice 说明本轮未评分）；rankHistoryCard L2711 + loadRankHistory L2798（无轮次 → 「还没有可比较的筛选轮次。」）。
  3. performance 业绩：stageTable L1969（metrics 空 → noData「阶段涨幅」）、loadAnnualBars（空 → notice「没有可聚合的年度数据」）、loadPeriods（空 → notice「该区间没有净值记录」）。
  4. nav 净值明细：navCard + navRowsCard/loadNavRows（空 → notice「没有可聚合的净值数据」）。
  5. risk 风险：riskTable L1995（metrics 空 → noData「九周期风险收益」）、tailCard L2562（tail 空 → noData「三年尾部风险」）、ddSvg L2312（点数 <2 → noData「近 3 年净值点不足 2 个，无法绘制回撤曲线」）。
  6. factors 因子：factorsBlock L2124（无因子 → noData「风格因子暴露」；R²<5% → notice 说明 beta 不可信已留空）。
  7. holdings 持仓：holdingsBlock L2156（无持仓 → noData「债券持仓」；holding_history 空 → 只渲染已有部分）。
  8. fees 费用：feeScheduleTable L2228（无档位 → noData「费率阶梯」）；costCard/calcCost 走 notice。
  9. managers 经理：L1940（managersBlock 为空 → noData「现任经理」）。
  10. profile 档案：profileBlock L2063（profile 与 buyable 都空 → noData「基金档案」；fcode 缺失显示「—」）。
  - 未知页签 → noData「未知页签」（L1945），不留白。
- L2312/L2379 图表空态由未定义的 <p class="empty"> 改为 noData；加载失败一律走 api() 的 notice。
- 数字格式化底座 L47 numOk + L48-51 fmtInt/fmtNum/fmtPct/fmtPctPoint、L53 fmtCap、L214-216 sign*：任何 null/""/NaN 都输出「—」，从源头消灭 NaN / undefined。
- 状态类展示不做兜底映射：confidence / buyable / risk / tail_completeness 等一律原样 labelOf + 未知保留原始 key（labelOf 的 fallback）。

**组件增删**：新增 noData() 一个渲染函数 + 16 处调用；删除 3 处 <p class="empty"> 旧空态（明细见 §2.5 顺带修正的对比页两处 + 业绩页一处）。没有新增按钮。

**剩余问题**：任务写「12 个标签」，代码里 FUND_TABS 实际 10 个；缺的两个（例如公告 / 分红拆分）后端没有接口，按约束不新增无支撑页签，见 §5。

### 2.5 UI-05 报告页安全渲染

**原问题**：summary.md 被 esc() 后整段塞进 pre.md，长文不可读、没有标题导航、没有下载；若哪天改成 innerHTML 直出就是 XSS。

**改法**（app.js）：
- L3562 mdInline(s)：**第一行就是 out = esc(s)**（先整体转义），再把行内 code 用占位符摘出，随后只做三件事：链接、粗体、还原 code。
  - 链接正则 /[([^]]+)]((https?://[^s)]+))/ → <a href rel="noopener noreferrer" target="_blank">，只认 http/https（javascript: 不匹配）；href 里的引号已被 esc 成 &quot;，无法逃出属性。
  - 粗体 **x** → <strong>；code 内容来自已转义串，不会再解析。
- L3583 renderMarkdown(md)：逐行状态机，支持围栏代码块（内部整体 esc）、#/##/### 标题（生成 md-h-N 唯一 id 并收集到 MD_TOC）、--- 分隔线、表格（表头 + |---| 分隔行 + 行，套 .table-wrap）、有序/无序列表、段落；所有文本出口都走 mdInline，函数内不写任何 innerHTML。
- L3668 mdTocHtml()：左侧 aside.md-toc，按级别 lvl-2/lvl-3 缩进；L3677 scrollToHeading(id) 用 scrollIntoView smooth 滚动到标题。
- L3691 renderReport()：保留发布元信息与文件清单；summary.md 区域改成 .md-head（标题 + 「Markdown 已先转义再渲染，脚本与 HTML 不会执行」+ a#md-download href="/api/v1/publications/summary.md" download），正文写入 #md-host：有 TOC 时 .md-layout（aside + body），否则单列 .md-body；无 summary_md 时输出「（无 summary.md）」。
- L3683 probeSummaryMd()：渲染后 fetch HEAD /api/v1/publications/summary.md，!ok 或异常时 remove() 下载按钮——当前 404 场景下按钮会自动消失，不留死链。
- styles.css L467-513：.md-layout（220px + minmax(0,1fr)）、.md-toc（sticky，max-height 70vh）、.md-toc-link、.md-body 的 h1/h2/h3（scroll-margin-top:76px 避免被 sticky topbar 盖住）、表格 / code / pre.md-code 样式；≤900px 收成单列（L506-509）。

**组件增删**：新增 mdInline / mdSplitRow / renderMarkdown / mdTocHtml / scrollToHeading / probeSummaryMd 六个函数、MD_TOC 状态、.md-layout/.md-toc/.md-toc-link/.md-body/.md-head/.md-empty 样式；删除报告页的 pre.md 直出（pre.md 样式保留未删）。

**剩余问题**：md 语法是刻意的最小集（不支持嵌套列表、引用块、图片），summary.md 里如出现这些会按纯文本呈现；/api/v1/publications/summary.md 未部署，下载按钮当前隐藏。

### 2.6 UI-06 专业区归组与 API 健康来源

**原问题**：诊断/质量/告警/API健康/运行/数据库与普通页面混在一起；API 健康表里未注册来源直接打印 s.label（可能是原始 key 或空串），读者会以为那是正式名称，也容易把「未注册」读成「正常」。

**改法**：
- 归组见 §2.1（专业组 6 个入口）。
- app.js L752 apiSourceName(s)：label 为空 **或 health==="unregistered"** → 「来源未登记」，绝不编造中文名。
- L756 apiSourceCell(s)：未登记时输出「来源未登记」+ 小字「key: 原始 source_id」（title 说明这是原始 source_id）；已登记时输出 label + 同一行 key。
- L738 apiHealthBadge：unregistered 文案改为「来源未登记」；未命中的 health 值原样输出（不吞成「正常」）。
- L798 loadApiHealth()：接口清单首列改用 apiSourceCell；role_label 为空显示「—」；success_rate_pct / slow_rate_pct 为 null 时显示「—」且**不加** bad / warn 类（未知不等于 0%，也不等于健康）；异常与降级详情卡标题同样用 apiSourceName + key。
- 健康度口径说明（L884-890）保持原样并强调：HTTP 200 但业务解析失败不算成功，没有调用不写 0ms。

**组件增删**：新增 apiSourceName / apiSourceCell 两个渲染函数；文案从「未注册」统一为「来源未登记」；没有新增请求或按钮。

**剩余问题**：registry 未声明的源仍会进入统计（这是后端行为，按要求不动）；页面只能标注，不能合并或忽略。

## 3 被修改的函数 / 代码块与行号（app.js 4137 行版本）

| 位置 | 函数 / 区块 | 改动 |
| --- | --- | --- |
| L47 | numOk | 新增：数字有效性判定 |
| L48-51 | fmtInt / fmtNum / fmtPct / fmtPctPoint | 改：统一走 numOk，缺失输出 — |
| L53 | fmtCap | 改：首行 numOk 保护 |
| L108 | getCoverage | 保留，语义明确为只读 /coverage/status |
| L121 | getDatasets | 新增：只读 /meta/datasets，失败 null |
| L130 | coverageEvidenceText | 新增：qualified 判定与中文标签 |
| L138 | frozenValueText | 新增：冻结值三态文本 |
| L147 | statusBarHtml | 新增：概览状态栏 + details 7 列表格 |
| L214-216 | signPctDec / signPctPoint / signNum | 改：numOk 三元 |
| L463 | noData | 新增：统一空态 |
| L738 | apiHealthBadge | 改：unregistered → 来源未登记 |
| L752 | apiSourceName | 新增 |
| L756 | apiSourceCell | 新增 |
| L798 | loadApiHealth | 改：来源列 / 空值 / % 三处 |
| L1061-1063 | route 的 #nav a.active | 未改（分组后仍生效，记录备查） |
| L1071 | renderOverview | 改：接入两接口、首行状态栏、hero sub 去重 |
| L1234 | sortTh | 改：新增 core 参数 |
| L1272 | cmpBox | 改：新增 extra 参数 + data-col |
| L1348-1364 | rankColsPref / saveRankColsPref / toggleRankCols | 新增 |
| L1366 | buyableCell | 新增 |
| L1377 | rankTable | 重写：37 列 + 核心列标记 + opts.boardLabel |
| L1578 | renderRankings | 改：插入 #col-toggle |
| L1655 | decorateRankTable | 重写：首列 + 代码列 sticky |
| L1691 | loadRankings | 改：传入 boardLabel |
| L1855 | fundHero | 改：pick.rank null → — |
| L1904 | renderFundTab | 改：managers 空态 + 未知页签兜底 |
| L1952 / L1969 / L1995 | overviewMetrics / stageTable / riskTable | 改：metrics 空 → noData |
| L2027 | decisionBlock | 改：无 decision/pick → noData |
| L2063 | profileBlock | 改：全空 → noData |
| L2124 | factorsBlock | 改：无因子 → noData |
| L2156 | holdingsBlock | 改：无持仓 → noData |
| L2228 | feeScheduleTable | 改：无档位 → noData |
| L2312 / L2379 | ddSvg / navSvg | 改：点数不足 → noData |
| L2562 | tailCard | 改：无 tail → noData |
| L3342 / L3349 / L3391 | cmpChart / cmpAnnual | 改：旧 p.empty → noData（顺带修正） |
| L3562-3689 | mdInline / mdSplitRow / renderMarkdown / mdTocHtml / scrollToHeading / probeSummaryMd | 新增 |
| L3691 | renderReport | 重写：安全渲染 + TOC + 下载原文 |

样式侧（styles.css）：L73-88 导航分组；L438-461 状态栏；L463-464 折叠列；L467-513 Markdown 版式；L516-519 中宽导航收紧；L522-528 移动端。

## 4 验证结果

1. **语法**：node --check web/app.js → 通过（exit 0）。
2. **静态检查**：audit/2026-12-api-audit/stage613/check_ui613.mjs（零依赖 node ESM，34 项）→ **ALL 34 CHECKS PASSED**（exit 0）。覆盖：
   - summary_md 全文件仅 1 处取值（L3723），且该处经 renderMarkdown；mdInline 首行即 esc；renderMarkdown 函数体内无 innerHTML；链接只认 http(s) 且带 rel="noopener noreferrer" target="_blank"。
   - 三个文件无 20xx-xx-xx 形式硬编码日期。
   - 导航 15 入口 / 3 分组 / 三个组标题齐全；.nav-group 分隔与 overflow-x 存在。
   - 列开关函数与 localStorage 读写齐全；核心列 13 个 key 与 12 个中文表头齐全；#col-toggle 存在；cols-compact 样式存在。
   - noData 存在且被调用 16 次；无遗留 <p class="empty">。
   - 状态栏：两接口读取、位于概览首行、hero 不再拼覆盖、7 列表头、warnings、未验证/不合格文案齐全。
   - apiSourceCell/apiSourceName 存在，保留 key；下载链接存在且 404 时隐藏。
3. **列一致性**：rankTable 表头 37 个 data-col 与行体 37 个 td 逐 key 比对一致（cmp/ret_*/annual_1y/risk/buyable 由 cmpBox/cell/riskBadge/buyableCell 产出，已单独确认）。
4. **未做**：浏览器实测（容器未部署新前端，视觉验收需重新构建镜像后复跑）；本阶段按约束不重启容器。

## 5 未实现项 / 降级项与原因

1. **「12 个标签」对账**：任务写 12 个，代码 FUND_TABS（L1881）实际 10 个——overview 概览、decision 决策、performance 业绩、nav 净值明细、risk 风险、factors 因子、holdings 持仓、fees 费用、managers 经理、profile 档案。缺的 2 个在现有接口里找不到对应数据源（如公告、分红拆分），按「不新增无后端支撑的入口」的约束不新增；10 个页签已逐个对账，全部有明确空态。
2. **可申购列**：/api/v1/rankings 行不含 buyable_state / purchase_status，列照常显示但值为「未提供」（灰色 + title 说明），不猜「可申购/限购」。需后端补字段才能有真值。
3. **所在榜单列**：行数据里没有 board 字段，改为展示该次请求的 meta.board_label（同一榜单内所有行相同），语义是「这次查询属于哪个榜」。多榜聚合时该列不成立，需要后端给 per-row 榜单。
4. **/api/v1/meta/datasets 未部署**（8091 返回 404）：状态栏降级为「只显示覆盖证据 + 数据集清单接口未就绪」，等镜像更新后自动完整。
5. **/api/v1/publications/summary.md 未部署**（404）：下载按钮在 HEAD 探测失败后自动移除，不留死链。
6. **未在浏览器实测**：前端由容器镜像内的副本提供，宿主改动需重新构建/部署才可见；按要求本阶段只做代码与静态验证。

## 6 部署与验收建议（下一步）

1. 重新构建镜像并重启 fundana-api（本阶段明确不做），确认 /meta/datasets 与 /publications/summary.md 返回 200。
2. 视觉验收：1440 宽确认三段导航一行且标题可见；390 宽确认导航可横滚、页面无横向溢出、榜单首屏可见数据行；概览页确认状态栏只有一条且与 hero 不再重复日期。
3. 交互验收：榜单「全部列」开关刷新后保持；基金 10 个页签逐个查空态文案；报告页标题导航跳转与外链 target=_blank。

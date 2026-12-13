# F-103 真实披露义务核验 · Stage 6.17

> **只读取证**：业务日 2026-12-11，镜像 fundana:1.0.28，库 `file:/app/var/db/fundana.db?mode=ro`（`uri=True`），全部脚本以 `docker exec -i fundana-api python -` 方式执行；未写入、未迁移、未 `--force`、未部署。
> **三态标注**：本报告全部数字属于「生产生效口径的只读复算」——既非代码实现声明，也非隔离验证结论。
> **数据纪律**：所有数字来自实际查询（SQL 见 §2.2）；取不到的写 `null` 并在 §8 说明原因，不做推断填充。
> **口径警示**：「渠道无净值序列」不等于基金终止或未成立，本报告不把它当终止证据；宽限期一律取 `first_seen + 31`，不自行放宽（依据 `coverage_policy.py:564-573`，`new_fund_days=30` 加 1 天边界）。

## 0 结论速览

1. **集合来源全部落到代码与 SQL**：251 只 = `grace_new_fund` 191 + `unknown_lifecycle` 60，由 `universe.py:176-179` 与 `:174` 产生，且都被 `navcadence.py` 判为 `lifecycle_pending`；24 只未来成立日由 `universe.py:162-165` 单独判为 `estab_future_unverified`。
2. **交集为 0**：251∩24 = 0，并集 275。两者互斥——251 只的成立日全部 ≤ 业务日（或缺失），24 只全部 > 业务日，`estab > business_date` 与 `estab <= business_date` 天然不重叠。
3. **可核实性是本次最硬的缺口**：275 只里 `verified=0`。251 只中 191 只仅有供应商快照（jbgk 页面）作为成立日来源，60 只任何来源都没有成立日；24 只全部只有 jbgk 占位页。
4. **24 只没有一条公告证据**：`raw_object` 全库公告类 URL 计数为 0；24 只每只仅 2 个对象（`pingzhongdata/*.js` + `jbgk_*.html`），jbgk 页面「基金经理 / 净资产规模」全部是 `---` 占位符——这不是成立证据，是档案缺项。
5. **压力测试全部不达标**（固定条件压力，非预测）：(a) 251 全入到期 96.1739%、差 72；(b) 251∩未验证入到期同为 96.1739%、差 72（因 `verified=0`，两口径退化为同一式）；(c) 24 回 full 95.4930%、差 132。基准到期口径 99.0566%（余量 172）。
6. **宽限期不是「未成立」的挡箭牌**：191 只宽限内基金中有 **190 只存在同族份额在 2026-12-11 正常披露净值**——它们是有净值产品的增设份额，而非尚未运作的新基金。把「渠道无序列」当豁免，会漏掉这批真实的披露义务。
7. **口径差异必须写清**：冻结发布 gen102 的分母是 8718（`coverage_pct=95.7559`），1.0.28 现行代码把 24 只未来成立日由 `monitor` 改判 `unknown` 后分母变 8742；到期分母 8374 两口径一致。

## 1 取证环境与只读边界

| 项 | 值 |
|---|---|
| 业务日 / as_of | 2026-12-11 |
| 容器镜像 | fundana:1.0.28 |
| 容器 | fundana-api（只读挂载 `fundana-var:/app/var`）、fundana-scheduler |
| 数据库 URI | `file:/app/var/db/fundana.db?mode=ro (uri=True)` |
| SQLite | 3.46.1 |
| 执行方式 | `docker exec -e PYTHONIOENCODING=utf-8 -i fundana-api python - < f103_probe*.py` |
| 宿主解释器 | `.venv/Scripts/python.exe`（仅用于离线生成报告，不连库） |
| 写入操作 | 无。未 `--force`、未 migrate、未写 `fundana-var` |
| 三态 | 生产生效口径的只读复算（非代码实现声明、非隔离验证） |

只读边界的三条自证：①连接串带 `mode=ro`，写语句会被 SQLite 拒绝；②所有探针只做 `SELECT` / `PRAGMA`；③报告生成器只读本目录 JSON，不触碰容器与卷。

## 2 集合来源：表 / 列 / SQL / 判定口径

### 2.1 使用的表与关键列

| 表 | 关键列 | 用途 |
|---|---|---|
| `fund` | fcode, name, type_text, fund_status, estab_date, estab_source, estab_verified_at, first_seen_date, last_seen_date | 成立日、来源、核验标记、首见日 |
| `fund_nav_daily` | fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source, raw_sha256, date_evidence | 净值序列存在性、当日覆盖 |
| `fund_lifecycle` | fcode, status, effective_date, reason, source, raw_json | 清算/终止（445 只有记录，本集合无） |
| `fund_lifecycle_state` | fcode, lifecycle_state, disclosure_state, availability_state, estab_date, first_nav_date, last_nav_date, evidence | 生命周期判定落盘 |
| `src_jbgk_profile` | code, business_date, observed_at, estab_date, asset_scale, share_scale, raw_sha256 | 供应商档案快照（成立日来源之一） |
| `raw_object` | sha256, url, http_status, fetched_at, bytes_gz, content_type | 原始证据可回溯性、公告存在性 |
| `universe_scope_v2` | context_id, fcode, included, reason, pool, estab_date, first_nav_date, last_nav_date, nav_on_date | 冻结 context 的池子归属 |
| `publication` | publication_id, generation, nav_as_of, coverage_pct, coverage_basis | 冻结发布基线 |

### 2.2 SQL 原文（逐条，实际执行）

**no_series_pool_members**

~~~sql
SELECT f.fcode FROM fund f WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)
~~~

**future_estab**

~~~sql
SELECT fcode,estab_date,first_seen_date FROM fund WHERE estab_date > '2026-12-11' ORDER BY estab_date,fcode
~~~

**no_estab**

~~~sql
SELECT COUNT(*) FROM fund WHERE COALESCE(estab_date,'')=''
~~~

**estab_verified**

~~~sql
SELECT COUNT(*) FROM fund WHERE COALESCE(estab_verified_at,'')<>'' OR COALESCE(estab_source,'')<>''
~~~

**nav_rows_for_codes**

~~~sql
SELECT fcode,COUNT(*) FROM fund_nav_daily WHERE fcode IN (...) GROUP BY fcode
~~~

**jbgk_estab**

~~~sql
SELECT code,estab_date,business_date,raw_sha256 FROM src_jbgk_profile WHERE code IN (...) ORDER BY business_date
~~~

**lifecycle_state**

~~~sql
SELECT fcode,lifecycle_state,disclosure_state,availability_state,estab_date,evidence FROM fund_lifecycle_state WHERE fcode IN (...)
~~~

**raw_announcement_lookup**

~~~sql
SELECT sha256,url,fetched_at FROM raw_object WHERE url LIKE '%announce%' OR url LIKE '%notice%' OR url LIKE '%eid.csrc%'
~~~

**family_nav**

~~~sql
SELECT COUNT(*) FROM fund_share_class s JOIN fund_nav_daily n ON n.fcode=s.fcode WHERE s.family_id=? AND n.nav_date='2026-12-11'
~~~

### 2.3 判定口径（代码位置）

| 口径 | 代码位置 | 规则 |
|---|---|---|
| 池子分类 | `fundana/universe.py:136-188` | 按 fund_status / estab / 净值存在性 / 宽限期分池 |
| 成立日是否已核验 | `fundana/universe.py:123-133` | `estab_verified_at` 非空 或 `estab_source` 前缀 ∈ {official, announcement, verified} |
| 未来成立日 | `fundana/universe.py:162-165` | `estab > business_date` 且未核验 → `pool=unknown` / `reason=estab_future_unverified` |
| 成立日缺失 | `fundana/universe.py:174` | `estab` 为空且无净值 → `unknown_lifecycle` |
| 宽限期 | `fundana/universe.py:176-179` | `business_date - estab <= grace_days(90)` → `grace_new_fund` / `pool=pending` |
| 披露节奏 | `fundana/navcadence.py:101-202` | `n<5` 且 estab 在 90 天内 → `lifecycle_pending/within_grace`；否则 `first_seen<=30` → `lifecycle_pending/newly_discovered` |
| 到期判定 | `fundana/coverage_policy.py:253-310` | `due = in_pool and _is_due(cls, basis)`；`lifecycle_pending` 不计入 |
| 覆盖率口径 | `fundana/coverage_policy.py:468-648` | `DUE_MIN=0.97`、`FULL_MIN=0.88`；分子要求 `nav_on_date` 且 `evidence_kind != unproven` |
| 宽限到期日 | `fundana/coverage_policy.py:564-573` | `first_seen + new_fund_days + 1`（= first_seen+31） |

### 2.4 池子构成（业务日实测）

| 维度 | 构成 |
|---|---|
| monitor | 9219 |
| should_disclose（full 分母） | 8742 |
| due（到期分母） | 8374 |
| by_pool | {"monitor": 4, "should_disclose": 111, "screening": 8348, "unknown": 92, "pending": 191, "stale": 28, "lifecycle": 445} |
| by_reason | {"included": 8420, "lifecycle_liquidated": 445, "no_nav_never": 39, "stale_no_nav": 28, "unknown_lifecycle": 68, "grace_new_fund": 191, "estab_future_unverified": 24, "discovered_today": 4} |
| by_class | {"daily": {"n": 7810, "due": 7810, "due_covered": 7788, "expected_on_date": 7810, "nav_on_date": 7788, "not_due": 0, "verified": 7788, "unknown_or_unverified": 22, "no_series": 0, "due_calendar": 7810, "due_carryover": 0, "due_no_cadence": 0, "weekly_stale": 0}, "weekly": {"n": 475, "due": 466, "due_covered": 461, "expected_on_date": 466, "nav_on_date": 461, "not_due": 9, "verified": 461, "unknown_or_unverified": 5, "no_series": 0, "due_calendar": 466, "due_carryover": 0, "due_no_cadence": 0, "weekly_stale": 0}, "unknown_schedule": {"n": 72, "due": 72, "due_covered": 20, "expected_on_date": 0, "nav_on_date": 20, "not_due": 0, "verified": 0, "unknown_or_unverified": 52, "no_series": 47, "due_calendar": 0, "due_carryover": 0, "due_no_cadence": 0, "weekly_stale": 0}, "irregular": {"n": 26, "due": 26, "due_covered": 26, "expected_on_date": 0, "nav_on_date": 26, "not_due": 0, "verified": 26, "unknown_or_unverified": 0, "no_series": 0, "due_calendar": 0, "due_carryover": 0, "due_no_cadence": 0, "weekly_stale": 0}, "lifecycle_pending": {"n": 359, "due": 0, "due_covered": 0, "expected_on_date": 0, "nav_on_date": 53, "not_due": 359, "verified": 0, "unknown_or_unverified": 0, "no_series": 275, "due_calendar": 0, "due_carryover": 0, "due_no_cadence": 0, "weekly_stale": 0}} |
| due_basis_mix | {"calendar": 8276, "conservative_class": 98, "not_due_calendar": 9, "lifecycle_pending": 359} |
| evidence_mix | {"proven": 8292, "legacy": 450, "unproven": 0} |


## 3 251 与 24 的集合关系

| 集合 | 定义 | 大小 |
|---|---|---|
| 251（宽限 / 新发现未到期） | `pool_reason ∈ {grace_new_fund, unknown_lifecycle}` 且 `schedule_class=lifecycle_pending` 且 `due=false` | 251 |
| 24（未来成立日） | `estab_date > 2026-12-11` 且未核验 | 24 |
| 交集 | 两者共有 | 0 |
| 并集 | 两者合并 | 275 |
| 池内 no_series（含已到期 47 只） | obs=0 且 `last_nav_date` 为空 | 322 |
| 其中已进到期分母 | `no_nav_never` 39 + `unknown_lifecycle+unknown_schedule` 8 | 47 |

**差额**：并集 275 − 交集 0 = 275；池内 no_series 322 − 并集 275 = 47（已到期但当天无净值的部分，已计入分母）。

不重叠的原因是判定条件互斥：24 只满足 `estab > business_date`，251 只满足 `estab <= business_date` 或 `estab IS NULL`。SQL 交叉验证（`f103_probe6_main.py` 的 intersection 查询）返回 0 行。

分池拆解：

| pool|reason|class | 只数 | 落在 251 | 落在 24 |
|---|---|---|---|
| pending|grace_new_fund|lifecycle_pending | 191 | 191 | 0 |
| unknown|unknown_lifecycle|lifecycle_pending | 60 | 60 | 0 |
| should_disclose|no_nav_never|unknown_schedule | 39 | 0 | 0 |
| unknown|estab_future_unverified|lifecycle_pending | 24 | 0 | 24 |
| unknown|unknown_lifecycle|unknown_schedule | 8 | 0 | 0 |


## 4 251 只：字段、聚合与逐只

### 4.1 字段口径

| 字段 | 来源 | 口径说明 |
|---|---|---|
| fcode / name / type_text | `fund` | 基金代码、全称、类型文本 |
| estab_date | `fund.estab_date` | 成立日；本集合 60 只为 `null` |
| estab_source | `fund.estab_source` | 来源标记；本集合全部 `null`（无官方标记） |
| estab_verified_at | `fund.estab_verified_at` | 官方核验时间；全库非空数为 **0** |
| jbgk_estab | `src_jbgk_profile.estab_date`（页面解析） | 供应商档案里的成立日；`---` 表示页面本身是占位 |
| first_seen_date | `fund.first_seen_date` | 首次入库日，宽限起算点 |
| coverage_missing_type | `fund_lifecycle_state.availability_state` | 缺失类型（如 `NO_VENDOR_NAV_SERIES`） |
| due_after | `coverage_policy.py:564-573` 计算 | 宽限到期日 = first_seen+31 |
| 分类 | `universe` + `navcadence` | `grace_new_fund` / `unknown_lifecycle` / `estab_future_unverified` / `no_nav_never` 等 |
| 可核实状态 | 本报告判定（见下） | `verified` / `vendor_declared` / `unverifiable` + 原因码 |

可核实状态的判定规则（本报告显式定义，避免含糊）：

- `verified`：`estab_verified_at` 非空，或 `estab_source` 命中官方前缀，或存在可回溯的官方公告 raw 对象（sha256 在盘）。
- `vendor_declared`：仅由供应商档案（jbgk / 东财页面等）给出成立日，无官方核验。
- `unverifiable`：所有来源都没有成立日（`fund.estab_date` 为 null 且 jbgk 页面为 `---` 或无页面）。

### 4.2 聚合

| 维度 | 分布 |
|---|---|
| pool_reason | {"unknown_lifecycle": 60, "grace_new_fund": 191} |
| estab_date | {"null": 60, "2026-09-21": 1, "2026-11-30": 151, "2026-12-07": 39} |
| first_seen_date（前 8） | {"2026-12-08": 171, "2026-12-02": 44, "2026-12-01": 15, "2026-11-27": 6, "2026-11-23": 6, "2026-11-26": 2, "2026-11-16": 2, "2026-11-24": 2} |
| due_after（前 8） | {"2027-03-01": 151, "2027-03-08": 39, "2027-01-08": 26, "2027-01-01": 12, "2026-12-28": 6, "2026-12-24": 6, "2026-12-27": 2, "2026-12-17": 2} |
| type_text（前 8） | {"债券型-混合二级": 80, "债券型-长债": 59, "债券型-中短债": 47, "指数型-固收": 28, "债券型-混合一级": 26, "债券型-利率债": 10, "债券型-信用债": 1} |
| nav_rows=0 | 251 |
| fund_status=active | 251 |
| lifecycle_state=UNKNOWN | 251 |
| schedule_class=lifecycle_pending | 251 |
| due=false（未进到期分母） | 251 |
| 同族有净值（as_of 当日） | 191 |
| estab 落在交易日 | 191 |

按 `pool_reason` 拆开看，两批基金性质不同：

- `grace_new_fund`（191 只）：`estab` 在 90 天宽限内，**190 只存在同族份额在 2026-12-11 有净值** → 基金在运作，缺的是本份额的序列。
- `unknown_lifecycle`（60 只）：`estab` 缺失，**仅 1 只有同族净值**，且 36 只连 jbgk 页面都是 `---` → 档案层面就没有成立信息。

### 4.3 逐只（抽样 20 只，全量见附录 A）

| fcode | 名称 | estab | jbgk | first_seen | 到期日 | 分类 | 可核实 | 同族净值 |
|---|---|---|---|---|---|---|---|---|
| 027928 | 长城双月鑫60天滚动持有债券A | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 029418 | 中银稳进广利3个月持有债券C | null | --- | 2026-11-16 | 2026-12-17 | unknown_lifecycle | **none** | 0/2 |
| 029824 | 富国诚利增强债券C | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 029972 | 国寿安保尊安增强回报债券A | null | --- | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 030099 | 泰康安惠纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 030170 | 博时悦楚纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 030237 | 博时富瑞纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 030378 | 易方达悦丰稳健债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 030576 | 摩根双债增利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 030996 | 博时聚盈纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 1/2 |
| 031062 | 华富恒盛纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 031213 | 工银双利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 031305 | 嘉实中证同业存单AAA指数7天持有期T | 2026-11-30 | 2026-11-30 | 2026-12-01 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 031384 | 嘉实稳盛债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 031512 | 博时安悦短债T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 031619 | 招商信用增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 031760 | 招商安宁债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 031873 | 上银慧鼎利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 032042 | 华泰柏瑞丰盛纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 032224 | 平安利率债T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |


## 5 24 只未来成立记录（逐只）

交易日判定用仓库 `fundana.cn_calendar.is_trading_day`，**不自造节假日表**。关键限制：`cn_calendar` 只带 2025/2026 的 `HOLIDAYS`，2027 年无表 → 函数回退为「周一至周五即交易日」。因此 19 只 `2027-01-01` 的 `True` 是**回退值**，不能作为「元旦非交易日」的证据（真实情况 2027-01-01 是元旦，A 股休市）。逐只 `estab_calendar_note` 字段标了 `calendar_fallback_weekday_only`。

| fcode | 名称 | 成立日 | 星期 | 交易日(仓库) | 日历依据 | jbgk 成立日 | 基金经理 | 规模 | raw 对象 | 公告 hash |
|---|---|---|---|---|---|---|---|---|---|---|
| 031819 | 海富通瑞合纯债债券T | 2026-12-15 | Tue | True | ok | 2026-12-15 | --- | --- | 2 | **无** |
| 032212 | 海富通中短债债券T | 2026-12-15 | Tue | True | ok | 2026-12-15 | --- | --- | 2 | **无** |
| 031940 | 安信聚利增强债券T | 2026-12-21 | Mon | True | ok | 2026-12-21 | --- | --- | 2 | **无** |
| 031407 | 博道和祥多元稳健债券T | 2026-12-31 | Thu | True | ok | 2026-12-31 | --- | --- | 2 | **无** |
| 031846 | 国金惠盈纯债T | 2026-12-31 | Thu | True | ok | 2026-12-31 | --- | --- | 2 | **无** |
| 031128 | 大摩优质信价纯债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031215 | 金鹰元丰债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031234 | 东海祥苏短债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031238 | 大摩灵动优选债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031279 | 金鹰添瑞中短债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031391 | 金鹰恒润债券发起式T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031402 | 大摩添悦债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031449 | 金鹰添祥中短债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031748 | 安信尊享纯债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031759 | 安信尊享添益债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031770 | 安信鑫日享中短债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031780 | 安信恒鑫增强债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031820 | 安信目标收益债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031887 | 安信长鑫增强债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031928 | 安信永鑫增强债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031952 | 安信尊享添利利率债T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031972 | 安信中证同业存单AAA指数7天持有T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 031992 | 安信宝利债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |
| 032168 | 中信建投景荣债券T | 2027-01-01 | Fri | True | calendar_fallback_weekday_only | 2027-01-01 | --- | --- | 2 | **无** |

**公告核验结论**：24 只全部**无**任何官方公告 hash。`raw_object` 全库公告类 URL 计数为 0；`eid.csrc.gov.cn` 仅 40 个对象，且全部服务于 445 只清算基金的 `fund_lifecycle`，本集合无一条。每只的 2 个 raw 对象是 `pingzhongdata/<code>.js`（2026-12-10）与 `jbgk_<code>.html`（2026-12-11），48/48 在盘可回溯。

**这批日期更像「份额生效日」而不是「基金成立日」**：24 只中有 **22 只存在同族份额在 2026-12-11 正常披露净值**（例如 031279 同族 4/5 有净值）。同一基金不可能既成立于 2027 年、又在 2026-12-11 披露净值——所以这些日期指向的是新设份额的生效日，或被供应商写成了占位值。这直接影响判定：若确为份额生效日，该份额对应的基金早已运作，`estab_future_unverified` 的保守处理方向安全（不进到期分母），但理由写错了。

jbgk 页面本身是**占位页**：基金经理 `---`、净资产规模 `---`、`src_jbgk_profile.asset_scale='---'`。也就是说，24 只的成立日来源与 251 只中的 191 只同源——都是供应商快照，且这批连经理与规模都没填。

## 6 固定条件压力测试

**这是固定条件压力，不是预测**：分子一律取冻结复算的当日覆盖数（8348 / 8295），不假设任何补数；分母只按「哪些集合转入到期义务」变化。需要数 = `ceil(分母 × 0.97)`。

| 口径 | 分母 | 分子 | 覆盖率 | 需覆盖 | 距 97% 差额 | 达标 |
|---|---|---|---|---|---|---|
| (a) 251 只全部转入到期义务 | 8625 | 8295 | 96.1739% | 8367 | 缺 72 | **否** |
| (b) 251 只中未验证者转入到期义务 | 8625 | 8295 | 96.1739% | 8367 | 缺 72 | **否** |
| (c) 24 只未来成立记录回补进 full 分母 | 8742 | 8348 | 95.4930% | 8480 | 缺 132 | **否** |
| (c') 冻结发布口径 full（8718 分母） | 8718 | 8348 | 95.7559% | 8457 | 缺 109 | **否** |

注：(c) 的 97% 只是拿同一把尺子对照；full 线自身门禁是 88%。

基准（当前生效口径）：到期 8295/8374 = 99.0566%，余量 172；full 8348/8742 = 95.4930%。

冻结发布 gen102 记录的分母是 8718（`coverage_pct=95.7559`）。差异来源：1.0.28 现行代码把 24 只未来成立日由 `monitor` 改判为 `unknown` 并纳入 `should_disclose`（8718+24=8742）；到期分母 8374 两口径相同，所以压力 (a)(b) 不受该差异影响。

三个口径的含义差别要看清：

- (a) 是**最坏上界**：把 251 只全部视为负有当日披露义务，跌破 97%，差 72。
- (b) 是**「已验证者才算豁免」**的中间口径。实测 251 只 `verified=0`，所以 (b) 与 (a) 完全相同——这不是巧合，而是说明当前没有任何一只可以用「已核验」换取豁免。
- (c) 反过来问：若 24 只被官方证明是未来成立、应予剔除，full 也只到 95.4930%，仍差 132——**24 只不是 full 不达标的原因**，把它们清出去并不能让 full 达标。

## 7 可核实性分布与优先推进清单

### 7.1 分布

| 集合 | verified | vendor_declared | unverifiable | 合计 |
|---|---|---|---|---|
| 251 | 0 | 191 | 60 | 251 |
| 24 | 0 | 24 | 0 | 24 |
| **并集 275** | 0 | 215 | 60 | 275 |

原因码分布：251 → {"NO_ESTAB_DATE_ANY_SOURCE": 60, "ESTAB_ONLY_VENDOR_JBGK": 191}；24 → {"ESTAB_ONLY_VENDOR_JBGK": 24}。

翻译成人话：**275 只里没有一只有官方来源**。215 只的成立日只有供应商页面支撑，60 只连供应商页面都是空的。即「有官方来源」= 0 只，「仅供应商」= 215 只，「完全无来源」= 60 只。

### 7.2 优先推进清单（40 只，按优先级）

排序规则：24 只未来成立记录优先（一次核验可决定 24 只去留）→ 宽限内且到期日最早的 → 其余宽限内 → 无成立日的。

动作代号：**A1** 按代码在 CSRC EID 检索成立 / 份额生效公告；**A2** 核验份额增设公告与份额生效日；**A3** 用基金全称补档案（代码检索不到时）；**A4** 登记 `vendor_placeholder` 并保持保守计入；**A5** 用同族净值序列做旁证。

| # | fcode | 名称 | 集合 | estab | 宽限到期日 | 可核实 | 同族净值 | 动作 |
|---|---|---|---|---|---|---|---|---|
| 1 | 031819 | 海富通瑞合纯债债券T | 24 | 2026-12-15 | 未到期（estab 未到） | vendor | 0/1 | A1,A4,A5 |
| 2 | 032212 | 海富通中短债债券T | 24 | 2026-12-15 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 3 | 031940 | 安信聚利增强债券T | 24 | 2026-12-21 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 4 | 031407 | 博道和祥多元稳健债券T | 24 | 2026-12-31 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 5 | 031846 | 国金惠盈纯债T | 24 | 2026-12-31 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 6 | 031128 | 大摩优质信价纯债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 7 | 031215 | 金鹰元丰债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 8 | 031234 | 东海祥苏短债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 9 | 031238 | 大摩灵动优选债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 10 | 031279 | 金鹰添瑞中短债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 4/5 | A1,A4,A5 |
| 11 | 031391 | 金鹰恒润债券发起式T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 12 | 031402 | 大摩添悦债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 13 | 031449 | 金鹰添祥中短债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 3/4 | A1,A4,A5 |
| 14 | 031748 | 安信尊享纯债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 1/2 | A1,A4,A5 |
| 15 | 031759 | 安信尊享添益债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 16 | 031770 | 安信鑫日享中短债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 17 | 031780 | 安信恒鑫增强债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 18 | 031820 | 安信目标收益债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 19 | 031887 | 安信长鑫增强债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 4/5 | A1,A4,A5 |
| 20 | 031928 | 安信永鑫增强债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 21 | 031952 | 安信尊享添利利率债T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 22 | 031972 | 安信中证同业存单AAA指数7天持有T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 1/2 | A1,A4,A5 |
| 23 | 031992 | 安信宝利债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 0/1 | A1,A4,A5 |
| 24 | 032168 | 中信建投景荣债券T | 24 | 2027-01-01 | 未到期（estab 未到） | vendor | 2/3 | A1,A4,A5 |
| 25 | 029228 | 招商定期宝六个月期理财债券A | 251 | 2026-09-21 | 2026-12-21 | vendor | 1/2 | A2,A1,A5 |
| 26 | 029943 | 招商鑫诚短债T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 27 | 030076 | 摩根丰瑞债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 28 | 030078 | 摩根中证同业存单AAA指数7天持有期T | 251 | 2026-11-30 | 2027-03-01 | vendor | 1/2 | A2,A1,A5 |
| 29 | 030097 | 招商鑫悦中短债T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 30 | 030099 | 泰康安惠纯债债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 31 | 030112 | 大成景泰纯债债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 32 | 030114 | 大成中债1-3年国开债指数T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 33 | 030125 | 鹏扬淳合债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 2/3 | A2,A1,A5 |
| 34 | 030131 | 鹏扬丰利一年持有债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 35 | 030187 | 招商安庆债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 2/3 | A2,A1,A5 |
| 36 | 030188 | 招商享诚增强债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 2/3 | A2,A1,A5 |
| 37 | 030212 | 招商鑫利中短债债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 2/3 | A2,A1,A5 |
| 38 | 030217 | 招商安阳债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 39 | 030221 | 招商招悦纯债T | 251 | 2026-11-30 | 2027-03-01 | vendor | 3/4 | A2,A1,A5 |
| 40 | 030226 | 招商产业债券T | 251 | 2026-11-30 | 2027-03-01 | vendor | 2/3 | A2,A1,A5 |

### 7.3 每类所需证据

| 类别 | 下一步具体动作 | 所需证据类型 | 判定标准 |
|---|---|---|---|
| 24 只未来成立日 | EID 检索《基金合同生效公告》/《份额发售公告》；检索不到则登记 `vendor_placeholder` 并保持 `unknown_lifecycle` | CSRC EID 成立公告 PDF（sha256 落 `raw_object`）、基金合同生效公告、同族份额净值序列 | 公告日期 = 库内 `estab_date` 且可回溯 sha256 → `verified` |
| 191 只宽限内（同族有净值） | 核验《增设份额公告》/ 招募说明书的份额生效日；确认本份额是否已开放申赎 | CSRC EID 份额增设公告、招募说明书（份额类别生效日） | 份额生效日 ≤ 业务日 → 应进到期义务，不能留在宽限 |
| 60 只无成立日 | 先用基金全称在 EID 检索补档案；补齐前保持 `unknown_lifecycle`（不进 grace） | CSRC EID 成立公告 PDF、基金全称 / 管理人档案、招募说明书 | 取到官方成立日 → 重算 `due_after` |


## 8 局限与未取得项（null 的原因）

| 项 | 状态 | 原因 |
|---|---|---|
| `fund.estab_verified_at` 非空数 | 0 | 全库无任何基金走过官方核验流程，`estab_source` 也全为空 |
| 官方公告 raw 对象 | 0 | `raw_object` 无公告类 URL；EID 抓取只覆盖清算公告（445 只） |
| 24 只成立日官方证据 | null | raw 里 48/48 只有供应商页面，无公告 hash |
| 2027 年交易日判定 | 回退值 | `cn_calendar` 仅 2025/2026 `HOLIDAYS`，2027 回退为工作日口径，不作证据 |
| 60 只成立日 | null | `fund.estab_date` 为空且 jbgk 页面为 `---` 或无页面，无任何来源 |
| raw 实物覆盖率 | 4810/95873 | `raw_object` 有 95,873 行，磁盘仅 4,810 个 `.gz`，多数对象未保留（历史清理） |
| 24 只是否真实存在 | null | 仅能证明「供应商快照这么写」，不能证明基金已成立或已发行 |

**方法学声明**：本报告不把「渠道无序列」当终止证据，也不把 jbgk 占位页当成立证据；宽限一律 `first_seen+31`，未做任何自行放宽。三口径压力是固定条件推演，不构成对未来的预测。

## 附录 A · 251 只全量明细

| # | fcode | 名称 | estab | jbgk | first_seen | 到期日 | 分类 | 可核实 | 同族 |
|---|---|---|---|---|---|---|---|---|---|
| 1 | 027928 | 长城双月鑫60天滚动持有债券A | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 2 | 027929 | 长城双月鑫60天滚动持有债券C | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 3 | 027961 | 鹏安安和利率债A | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 4 | 027962 | 鹏安安和利率债C | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 5 | 028323 | 东吴丰安90天持有债券A | null | --- | 2026-11-26 | 2026-12-27 | unknown_lifecycle | **none** | 0/2 |
| 6 | 028324 | 东吴丰安90天持有债券C | null | --- | 2026-11-26 | 2026-12-27 | unknown_lifecycle | **none** | 0/2 |
| 7 | 029162 | 融通和瑞债券A | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 8 | 029163 | 融通和瑞债券C | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 9 | 029184 | 路博迈绿色领航债券A | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 10 | 029185 | 路博迈绿色领航债券C | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 11 | 029228 | 招商定期宝六个月期理财债券A | 2026-09-21 | null | 2026-10-31 | 2026-12-21 | grace_new_fund | vendor | 1/2 |
| 12 | 029417 | 中银稳进广利3个月持有债券A | null | --- | 2026-11-16 | 2026-12-17 | unknown_lifecycle | **none** | 0/2 |
| 13 | 029418 | 中银稳进广利3个月持有债券C | null | --- | 2026-11-16 | 2026-12-17 | unknown_lifecycle | **none** | 0/2 |
| 14 | 029551 | 景顺长城景颐逸利六个月持有债券A | null | --- | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 15 | 029552 | 景顺长城景颐逸利六个月持有债券C | null | --- | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 16 | 029618 | 宝盈裕丰增利债券A | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 17 | 029619 | 宝盈裕丰增利债券C | null | --- | 2026-11-27 | 2026-12-28 | unknown_lifecycle | **none** | 0/2 |
| 18 | 029664 | 中航祥福债券A | null | --- | 2026-11-24 | 2026-12-25 | unknown_lifecycle | **none** | 0/2 |
| 19 | 029665 | 中航祥福债券C | null | --- | 2026-11-24 | 2026-12-25 | unknown_lifecycle | **none** | 0/2 |
| 20 | 029673 | 圆信永丰中债AAA科技创新债券指数A | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 21 | 029674 | 圆信永丰中债AAA科技创新债券指数C | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 22 | 029745 | 浙商丰汇债券A | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 23 | 029746 | 浙商丰汇债券C | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 24 | 029823 | 富国诚利增强债券A | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 25 | 029824 | 富国诚利增强债券C | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 26 | 029860 | 大成元腾优利债券A | null | --- | 2026-11-17 | 2026-12-18 | unknown_lifecycle | **none** | 0/2 |
| 27 | 029861 | 大成元腾优利债券C | null | --- | 2026-11-17 | 2026-12-18 | unknown_lifecycle | **none** | 0/2 |
| 28 | 029864 | 兴全嘉和债券A | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 29 | 029865 | 兴全嘉和债券C | null | --- | 2026-11-23 | 2026-12-24 | unknown_lifecycle | **none** | 0/2 |
| 30 | 029872 | 博时稳健合利债券A | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 31 | 029873 | 博时稳健合利债券C | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 32 | 029876 | 国联安丰和债券A | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 33 | 029877 | 国联安丰和债券C | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 34 | 029941 | 中信保诚添利债券A | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 35 | 029942 | 中信保诚添利债券C | null | --- | 2026-12-01 | 2027-01-01 | unknown_lifecycle | **none** | 0/2 |
| 36 | 029943 | 招商鑫诚短债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 37 | 029972 | 国寿安保尊安增强回报债券A | null | --- | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 38 | 029973 | 国寿安保尊安增强回报债券C | null | --- | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 39 | 030029 | 博时转债增强债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 40 | 030030 | 博时中债1-3年国开行T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 41 | 030069 | 博时裕景纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 42 | 030070 | 博时裕腾纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 43 | 030071 | 博时裕新纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 44 | 030072 | 博时恒耀债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 45 | 030075 | 博时中债0-3年国开行债券ETF联接T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 46 | 030076 | 摩根丰瑞债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 47 | 030078 | 摩根中证同业存单AAA指数7天持有期T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 48 | 030097 | 招商鑫悦中短债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 49 | 030099 | 泰康安惠纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 50 | 030101 | 博时裕泰纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 1/2 |
| 51 | 030105 | 博时富鑫纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 52 | 030112 | 大成景泰纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 53 | 030114 | 大成中债1-3年国开债指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 54 | 030125 | 鹏扬淳合债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 55 | 030131 | 鹏扬丰利一年持有债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 56 | 030143 | 博时富乐纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 57 | 030144 | 博时中高等级信用债T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 58 | 030145 | 博时中债3-5年国开行T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 59 | 030163 | 博时裕荣纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 60 | 030166 | 博时裕弘纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 61 | 030170 | 博时悦楚纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 62 | 030177 | 博时裕乾纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 63 | 030187 | 招商安庆债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 64 | 030188 | 招商享诚增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 65 | 030212 | 招商鑫利中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 66 | 030217 | 招商安阳债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 67 | 030221 | 招商招悦纯债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 68 | 030226 | 招商产业债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 69 | 030227 | 易方达裕鑫债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 70 | 030228 | 摩根瑞锦纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 71 | 030230 | 博时富信纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 72 | 030233 | 浦银普益T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 73 | 030237 | 博时富瑞纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 74 | 030238 | 易方达丰华债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 75 | 030240 | 鹏扬淳开债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 76 | 030244 | 鹏扬浦利中短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 77 | 030250 | 鹏扬稳鑫120天滚动持有债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 78 | 030270 | 博时中债3-5政金债指数T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 79 | 030279 | 博时裕昂纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 80 | 030286 | 易方达双债增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 81 | 030287 | 景顺长城中债0-3年国开行债券指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 82 | 030293 | 浦银稳健增利债券(LOF)T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 83 | 030349 | 博时锦源利率债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 84 | 030369 | 易方达增强回报债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 85 | 030378 | 易方达悦丰稳健债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 86 | 030379 | 易方达安源中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 87 | 030400 | 易方达纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 88 | 030404 | 博时富祥纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 89 | 030407 | 景顺长城景泰臻利纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 90 | 030440 | 易方达安和中短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 91 | 030483 | 摩根瑞享纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 92 | 030511 | 易方达中债新综指发起式(LOF)T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 93 | 030517 | 易方达岁丰添利债券(LOF)T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 94 | 030527 | 易方达富惠纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 95 | 030536 | 易方达安心回报债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 96 | 030572 | 易方达中债1-3年政金债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 97 | 030576 | 摩根双债增利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 98 | 030584 | 易方达稳健收益债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 99 | 030655 | 大成景安短融债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 100 | 030662 | 大成景优中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 101 | 030667 | 大成彭博农发行债券1-3年指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 102 | 030672 | 大成元丰多利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 103 | 030677 | 大成景悦中短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 104 | 030860 | 景顺长城中短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 105 | 030917 | 华安鼎益债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 106 | 030971 | 博时稳健回报债券(LOF)T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 107 | 030973 | 博时中债7-10政金债指数T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 108 | 030975 | 泰康信用精选债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 109 | 030996 | 博时聚盈纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 1/2 |
| 110 | 030998 | 博时聚源纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 111 | 031004 | 博时信用优选债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 112 | 031010 | 博时稳健增利债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 113 | 031015 | 博时富发纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 114 | 031029 | 博时富腾纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 115 | 031032 | 招商鑫嘉中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 116 | 031035 | 博时恒乐债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 117 | 031040 | 博时中债1-3政金债指数T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 118 | 031048 | 招商安本增利债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 119 | 031053 | 招商安泰债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 120 | 031054 | 博时信用债纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 121 | 031062 | 华富恒盛纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 122 | 031068 | 招商招祥纯债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 123 | 031106 | 招商双债增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 0/1 |
| 124 | 031107 | 招商信用添利债券(LOF)T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 125 | 031114 | 嘉实短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 126 | 031115 | 同泰泰享中短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 127 | 031126 | 博时富源纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 128 | 031156 | 华商利欣回报债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 129 | 031158 | 嘉实中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 130 | 031168 | 博时天颐债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 131 | 031180 | 华商信用增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 132 | 031182 | 嘉实中债3-5年国开债指数T | 2026-11-30 | 2026-11-30 | 2026-12-01 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 133 | 031213 | 工银双利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 134 | 031226 | 华富恒欣纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 135 | 031268 | 工银中高等级信用债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 136 | 031272 | 博时安盈债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 137 | 031273 | 嘉实稳荣债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 138 | 031275 | 鹏扬双利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 139 | 031283 | 嘉实汇鑫中短债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 140 | 031288 | 工银可转债优选债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 141 | 031291 | 浦银双债增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 142 | 031292 | 博时恒泰债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 143 | 031294 | 嘉实超短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 144 | 031299 | 嘉实稳祥纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 145 | 031305 | 嘉实中证同业存单AAA指数7天持有期T | 2026-11-30 | 2026-11-30 | 2026-12-01 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 146 | 031307 | 浦银优化收益债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 147 | 031310 | 招商招华纯债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 148 | 031314 | 嘉实纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 149 | 031324 | 嘉实稳华纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 150 | 031326 | 嘉实稳宏债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 151 | 031328 | 嘉实中债1-3政金债指数T | 2026-11-30 | 2026-11-30 | 2026-12-01 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 152 | 031355 | 嘉实汇达中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 153 | 031359 | 嘉实信用债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 154 | 031373 | 嘉实多利收益债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 155 | 031379 | 同泰恒盛债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 156 | 031380 | 嘉实稳固收益债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 157 | 031384 | 嘉实稳盛债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 158 | 031387 | 嘉实致盈债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 159 | 031399 | 鹏扬中债3-5年国开债指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 160 | 031405 | 长城短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 161 | 031415 | 鹏扬汇利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 162 | 031417 | 嘉实稳宁纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 163 | 031423 | 长城久稳债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 164 | 031436 | 摩根纯债丰利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 165 | 031476 | 工银添利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 166 | 031486 | 长城中债5-10年国开债指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 167 | 031494 | 鹏扬淳享债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 168 | 031498 | 大成景旭纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 169 | 031512 | 博时安悦短债T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 3/4 |
| 170 | 031518 | 鹏扬淳明债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 171 | 031541 | 鹏扬泓利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 172 | 031545 | 招商安和债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 173 | 031558 | 博时富添纯债债券T | 2026-12-07 | 2026-12-07 | 2026-12-08 | 2027-03-08 | grace_new_fund | vendor | 2/3 |
| 174 | 031563 | 鹏扬季季鑫90天滚动持有债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 175 | 031569 | 招商招坤纯债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 176 | 031574 | 泰康稳健增利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 177 | 031577 | 招商安华债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 178 | 031608 | 景顺长城景颐丰利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 179 | 031616 | 招商添盈纯债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 180 | 031617 | 招商鑫福中短债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 181 | 031619 | 招商信用增强债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 182 | 031633 | 景顺长城景颐双利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 183 | 031638 | 景顺长城30天滚动持有短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 184 | 031645 | 景顺长城景盛双息收益债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 185 | 031661 | 景顺长城景泰纯利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 186 | 031675 | 景顺长城睿丰短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 187 | 031697 | 工银瑞福纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 188 | 031701 | 工银添慧债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 189 | 031705 | 信澳稳鑫债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 190 | 031715 | 工银开元利率债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/4 |
| 191 | 031730 | 浦银中短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 192 | 031745 | 工银添福债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 193 | 031760 | 招商安宁债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 194 | 031789 | 工银纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 195 | 031794 | 招商招盛纯债T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 196 | 031797 | 浦银稳健双利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 197 | 031800 | 工银瑞享纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 198 | 031816 | 浦银稳健丰利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 199 | 031848 | 上银政策性金融债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 200 | 031851 | 平安添润债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 201 | 031854 | 银河沃丰债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 202 | 031855 | 银河领先债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 203 | 031858 | 上银可转债精选债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 204 | 031859 | 上银聚泽益债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 205 | 031873 | 上银慧鼎利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 206 | 031895 | 华泰柏瑞鸿利中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 207 | 031911 | 平安惠利纯债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 208 | 031914 | 景顺长城四季金利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 209 | 031951 | 平安中证同业存单AAA指数7天持有期T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 1/2 |
| 210 | 031977 | 华泰柏瑞集利债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 211 | 031990 | 南方中债1-5年国开行债券指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 5/6 |
| 212 | 032012 | 南方中债7-10年国开行债券指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 5/6 |
| 213 | 032014 | 平安元丰中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 214 | 032015 | 南方中债1-3年国开行债券指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 5/6 |
| 215 | 032019 | 南方中债0-2年国开行债券指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 5/6 |
| 216 | 032030 | 鹏扬利鑫60天滚动持有债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 217 | 032042 | 华泰柏瑞丰盛纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-02 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 218 | 032043 | 南方中债0-3年农发行债券指数T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 219 | 032110 | 华富恒稳纯债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 220 | 032132 | 上银慧永利中短期债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 221 | 032178 | 平安惠泰纯债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 222 | 032191 | 信澳水星聚利中短债债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 223 | 032198 | 平安添利债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 224 | 032201 | 鹏扬利沣短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 225 | 032203 | 华宝宝康债券T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 3/4 |
| 226 | 032210 | 国泰海通君得利短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 2/3 |
| 227 | 032211 | 平安短债T | 2026-11-30 | 2026-11-30 | 2026-12-08 | 2027-03-01 | grace_new_fund | vendor | 4/5 |
| 228 | 032220 | 鹏扬利泽债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 229 | 032224 | 平安利率债T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 230 | 032227 | 华泰柏瑞稳健收益债券T | null | null | 2026-12-02 | 2027-01-02 | unknown_lifecycle | **none** | 0/1 |
| 231 | 032228 | 鹏扬添利增强T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 232 | 032234 | 鹏扬稳利债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 233 | 032241 | 博时稳定价值债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 234 | 032242 | 中信建投景和中短债T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 235 | 032244 | 鹏扬中证同业存单AAA指数7天持有T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 236 | 032251 | 鹏扬永利90天持有债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 237 | 032281 | 上银中债1-3年农发行债券指数T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 238 | 032282 | 上银慧添利债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 239 | 032321 | 平安惠铭纯债T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 1/2 |
| 240 | 032325 | 上银慧安添益债券A | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 241 | 032326 | 上银慧安添益债券C | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/2 |
| 242 | 032354 | 东方臻裕债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 243 | 032376 | 上银中债5-10年国开行债券指数T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 244 | 032387 | 海富通利率债债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 245 | 032402 | 中信建投稳祥T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 246 | 032417 | 华泰柏瑞稳本增利债券T | null | null | 2026-12-02 | 2027-01-02 | unknown_lifecycle | **none** | 0/1 |
| 247 | 032418 | 海富通稳固收益债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 248 | 032429 | 平安中短债债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 249 | 032430 | 东方臻宝纯债债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 250 | 032437 | 海富通瑞丰债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |
| 251 | 032444 | 海富通纯债债券T | null | null | 2026-12-08 | 2027-01-08 | unknown_lifecycle | **none** | 0/1 |

## 附录 B · 探针脚本与产物

| 文件 | 作用 |
|---|---|
| `f103_probe0_schema.py` | 表清单与列定义 |
| `f103_probe1_pool.py` | 复现 universe / coverage 池子 |
| `f103_probe2_tables.py` | 关键表结构与行数 |
| `f103_probe3_raw.py` | `raw_object` / 磁盘实物探查 |
| `f103_probe4_share.py` | 份额族（family）关系 |
| `f103_probe5_facts.py` | 纯 SQL 事实核对 |
| `f103_probe6_main.py` | 主取证 → `f103_raw.json` |
| `f103_probe10_evidence.py` / `f103_probe11_all.py` | 逐只 raw 证据 → `f103_evidence_275.json` |
| `f103_probe13_pool_stats.py` | 池子构成 → `f103_pool_stats.json` |
| `f103_probe12_report.py` | 结构化交付 → `f103_obligation.json` |
| `f103_probe14_md.py` | 本报告 → `f103_obligation.md` |

产物：`f103_obligation.json`（结构化，含 251+24 逐只记录与 SQL 原文）、`f103_obligation.md`（本文件）；中间件 `f103_raw.json`、`f103_evidence_275.json`、`f103_pool_stats.json`。

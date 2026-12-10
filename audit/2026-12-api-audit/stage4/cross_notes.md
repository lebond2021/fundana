# 跨源 / 同源净值校验审计（stage4）

| 项 | 值 |
|---|---|
| 仓库 | C:/Users/nick/Documents/fund/fund（git 5bef373） |
| 生产库 | /app/var/db/fundana.db（sqlite 3.46.1，`mode=ro` 只读连接） |
| schema | 0045（0044_run_context_and_cross_semantics / 0045_run_context_screen_link，2026-12-08T13:24:19） |
| 审计时点 | 2026-12-08；MAX(business_date)=2026-12-08；最新 checked_at=2026-12-08T13:25:07 |
| 约束 | 全程只 SELECT；未改业务代码、未写生产库、未重启容器 |
| 统计脚本 | fund/audit/2026-12-api-audit/stage4/cross_stats.py（输出 cross_stats.out） |

口径（全部统计共用，保证可复现）：

- **新语义行**：`pair_kind IS NOT NULL`（2026-12-08 13:25 那轮 check_daily 之后写入）。
- **旧语义 legacy 行**：`pair_kind IS NULL`（含 basis 为 NULL 的全部历史行）。
- **单位净值行**：`field='unit_nav'`。`nav_date` 行只做同日对齐率，不进任何数值分母。
- **30 天窗口**：`business_date >= date(MAX(business_date),'-29 days')` = 2026-11-09。
- **可比**：`status IN ('pass','soft','mismatch')` 且 basis 有效为 `same_day`（旧行 basis 为空，按 `cross.py:520-521` 的回退规则视作 same_day）。
- 一致率 = pass / 可比；日期异常率 = (date_shift+stale+undetermined) / unit_nav 总行；覆盖率 = basis='same_day' 行 / unit_nav 总行；无法验证 = (missing+missing_a+missing_b+undetermined) / unit_nav 总行。

---

## 一、结论表

| # | 问题 | 结论 | 证据 |
|---|---|---|---|
| 1 | 降级时 pair_kind 按配置源还是实际源 | **都不按**。pair_kind 是字面量 `"cross_source"`（372/382），与源无关；`source_b` 记实际返回源（350），`source_a` 也是字面量 `"em_pzd"`（367）。dj_nav→em_lsjz 时仍标跨源，而两者同属东财 | cross.py:340-355、367、372、382；source_registry.yaml:39、93 |
| 2 | 同源能否被计入 cross_source | **能，三条路径**：check_sample 硬编码（372/382）、check_period_returns 硬编码（435）、summarize 对旧 NULL 行的 `pair_kind_of` 回退（515）。check_daily 不产生 cross_source | cross.py:372、382、435、515、461-468 |
| 3 | check_sample 是否硬编码 pair_kind | **是**，372/382 直接写 `"cross_source"`。错在：① dj_nav 403 降级 em_lsjz（同供应商）；② source_a 硬编码 "em_pzd" 而值取自本地库；③ 无 `a==b` 保护（`pair_kind_of` 有，check_sample 没有） | cross.py:340-350、364-373、465-467 |
| 4 | basis=NULL 旧行在 summarize 里如何归类 | 回退成 `same_day` 并**进 mismatch 分母**（520-522）。已实证：summarize('2026-12-04') 把 7,964 行旧行算进可比 | cross.py:515、520-522、531-533 |
| 5 | 重复补跑是否累计 | `INSERT OR REPLACE`（96）+ check_daily 先 DELETE 当日同源对（256-257）→ 同键幂等；check_sample **无 DELETE**，换源会产生第二条不同 check_id 的行并双计；旧行永不清理 | cross.py:88-90、93-106、255-257、384 |
| 6 | date_shift/stale/undetermined/missing 是否进 mismatch 分母 | **否**。三者只进 DATE_BUCKETS 与 date_ratio 自己的分母（529-530、543、559）；**missing 连 DATE_BUCKETS 都不进**，对门禁完全不可见 | cross.py:456-458、522、529-530、543；gate.py:527-536 |
| 7 | soft 如何参与 gate；0.40 是否掩盖异常 | 只 warn 不 block（312-331）。真实 soft 占比 38.16%，距 0.40 仅 1.85pp；且 3,130/3,136 条 soft 的值等于最新净值、date_a 却是 12-04——**是日期错位被 soft 接住**，改判后日期异常 37.56% ≫ 5% 应 block | gate.py:312-331、524；SQL-5/6 |
| 8 | R1/R4/legacy/soft/mismatch 执行链 | 先 R0（legacy 容差）判 ok/mismatch，再在 ok 内用 R1（严格档）分 pass/soft；**R1 失败落 soft，永不落 mismatch**；check_daily 的 date_shift 改判只在 `status=='mismatch'` 分支可达（197），soft 分支 195-196 提前短路 | cross.py:53-76、189-205 |
| 9 | require_cross_source=false 时跨源 0 行 | **只 warn，照常发布**。550-554 的 severity 恒为 "block"，但 status 由开关决定 → "warn"；1085/1087 只有 status=="block" 才 blocked；commit.py:46 只拦 blocked | gate.py:550-554、1085-1087；commit.py:42-48 |
| 10 | 旧行如何标记 legacy | **库里没有专用字段**。唯一可靠判据是 `pair_kind IS NULL AND basis IS NULL`（382,647 行 / 338 个交易日 / 2024-08-09..2026-12-04）；tolerance 标签与 status 词表只能作旁证 | SQL-7、SQL-8 |

### 两个越界发现（不在 10 问内，但决定上面一半结论的可信度）

**A. 门禁读的日期与 check_daily 写的日期不是同一天。**

| 口径 | business_date | total | comparable | soft | mismatch | date_issue | nav_rows |
|---|---|---|---|---|---|---|---|
| 门禁 validation_hard_block（实际生效） | 2026-12-07 | 24 | 24 | 0 | 0 | 0 | 12 |
| 报告 summarize() 默认最新日 | 2026-12-08 | 17,062 | 8,219 | 3,136 | 2 | 139 | 8,703 |

check_daily 写 `business_date = 传入的 business_date`（12-08），gate 却用 `screen_run.nav_as_of`（12-07）去 summarize（gate.py:486-491）。结果：12-08 的 8,703 行同源 unit_nav（含 soft 3,136、mismatch 2、date_shift 80）**一条都没进门禁**；门禁看到的 24 行全部是 12-07 的跨源抽样（em_pzd/dj_nav，pass 24）。同一份发布里，"同源"证据是空的，却打了 pass，文案还写「同源同日可比 24 行」——这 24 行其实是跨源行（gate.py:511-515 把所有 comparable 都叫"同源"）。

**B. soft 桶里装的是日期错位，不是四舍五入。**

12-08 的 3,136 条 soft：`date_a` 全部 = 2026-12-04；其中 3,130 条的 `value_a` 精确等于该基金 12-07 的最新净值，`value_b` 是 12-04 的净值——delta 就是这两个交易日的涨跌。它们本该是 `date_shift`，但 `cross.py:195-196` 在 `status=='soft'` 时直接 `soft += 1`，197-205 的日期改判只在 `status=='mismatch'` 时可达，**soft 永远没有机会被改判**。

若把这 3,130 行改判 date_shift：date_issue = 139 + 3,130 = 3,269，占 8,703 行的 **37.56%**，远超 `date_shift_ratio_max=0.05`，validation_date_alignment 本应 block。现在它是 pass（1.60%）。

---

## 二、逐条证据

### Q1 降级时 pair_kind 按哪个源判定

降级逻辑只有一处，在 `cross.py:340-355`：

```python
for sid in ("dj_nav", "em_lsjz"):          # 340 顺序硬编码，不看配置顺序
    if sid not in cfg.sources:             # 341 只判"是否启用"
        continue
    res = fetcher.get(sid, code)           # 343
    if not res.business_ok:                # 344
        continue                           # 345 403/网络失败 -> 换下一个
    try:
        series = _parse_dj(res.text) if sid == "dj_nav" else _parse_lsjz(res.text)
    except (ValueError, json.JSONDecodeError):
        continue                           # 349 解析失败也降级
    source_b = sid                         # 350 记的是**实际返回数据的源**
    break
```

写入时（366-373）：

```python
rows.append({"check_id": _check_id(code, "unit_nav", d, "em_pzd", source_b),  # 366
             "source_a": "em_pzd", "source_b": source_b,                       # 367
             ...
             "pair_kind": "cross_source", "basis": "same_day",                 # 372
             "date_a": d, "date_b": d})
```

结论：

- `pair_kind` 既不是"配置里的源"也不是"实际返回的源"，它是**常量**。判断 pair_kind 的代码路径根本不存在。
- `source_b` 是实际源（350），这点是对的；`source_a` 是字面量 `"em_pzd"`，而 `value_a` 来自本地 `fund_nav_daily`（356-358），其真实采集源可能是 em_pzd 也可能是 em_nav_snapshot——a 侧标签本身就是假设。
- 误判后果一（伪独立）：dj_nav 403 → em_lsjz 顶上。`source_registry.yaml:39` 是 `fund.eastmoney.com/pingzhongdata`，`:93` 是 `api.fund.eastmoney.com/f10/lsjz`，同一供应商的两个接口，记成 cross_source 就是"自己跟自己交叉验证"。库里有 400 条 em_pzd/em_lsjz 的 unit_nav 旧行（SQL-7 第二段），说明这条降级路径真实发生过。
- 误判后果二（静默漏判）：若 dj_nav 与 em_lsjz 都失败，352-354 只 `degraded += 1; continue`，**不写任何行**。这只基金当天既没有 missing 也没有 undetermined，直接从跨源样本里消失。配合 `require_cross_source=false`（见 Q9），这类消失不会触发任何告警。
- 第三条漏判：`d not in series`（361-362）时也 `continue`——本地有、第二源没有的日期不落 missing 行。跨源可比集是**两侧交集**，天然自选样本，覆盖率数字不能当缺失率读。

### Q2 所有能产生 pair_kind='cross_source' 的路径

| # | 位置 | 触发条件 | 影响面 | 是否可能同源 |
|---|---|---|---|---|
| 1 | cross.py:372（unit_nav）、382（growth_pct） | check_sample 抽样深检 | 新语义 cross 720 行（12-08 前 60 天）；30d 窗口 240 行 | **是**：dj_nav 403 降级 em_lsjz |
| 2 | cross.py:435（return_1y） | check_period_returns | 被 summarize 的 `field!='return_1y'`（496-500）与 cross_source_summary 的 `field IN ('unit_nav','growth_pct')`（573）双重排除，**门禁与报告都看不到**，只在原始表里。当前库该路径 0 行（新语义 1,416 条 cross = unit_nav 720 + growth_pct 696） | 是：`fundana_metric` 是内部复算，不是第二供应商 |
| 3 | cross.py:515 `pair_kind_of` 回退 | 只对 `pair_kind IS NULL` 的旧行，在内存里合成，不回写 | 影响 `by_pair_kind` 展示（如 12-04 的 24 行）；**不影响** gate 的 cross_source_summary（581 用原始列过滤） | 是：a!=b 即判 cross，含 em_pzd/em_lsjz |

check_daily 的全部写入点（222、233、252）都是 `"same_source"`，不会产生 cross_source。

同源被算成 cross 的实证：legacy unit_nav 的 cross_source 共 9,925 行 = em_pzd/dj_nav 9,525 + **em_pzd/em_lsjz 400**（SQL-7 第二段）。后 400 行按 `pair_kind_of` 全部落进 cross_source，也进了 Q4 的分母。

### Q3 check_sample 硬编码的错法

- 硬编码点：372、382。没有"两个 sid 是否同一供应商"的判断，也没有 `source_a == source_b` 的兜底——`pair_kind_of` 在 465-467 有这条兜底，check_sample 没有。
- 错法一：dj_nav 403 → em_lsjz。见 Q1，同供应商。
- 错法二：source_a 恒为 `"em_pzd"`（367），但 `value_a` 取自本地 `fund_nav_daily`（356-358）。若某段历史是 em_nav_snapshot 灌的，a 侧标签就是错的，跨源配对变成"em_nav_snapshot vs dj_nav"却记成"em_pzd vs dj_nav"。
- 错法三：可比集取交集（361-362），第二源缺的日期不落 missing，于是 `cross_source_summary` 的 `ratio` 分母只含"两边都有"的日期，天然偏高。
- 正确写法（供后续修复参考，本次未改代码）：372/382 改成 `pair_kind_of("em_pzd", source_b)`，并在 350 后加一条"source_b 与 source_a 同供应商 → same_source 或直接 skip"的判定；source_a 应取该行 `fund_nav_daily` 的实际 provenance 而不是常量。

### Q4 basis=NULL 旧行如何归类

`cross.py:515-522`：

```python
515:  pk = r["pair_kind"] or pair_kind_of(r["source_a"], r["source_b"])
517:  # 迁移前的旧行 basis 为空：数值行有 pass/mismatch 就按同日可比算，日期行不算。
520:  basis = r["basis"] or ("same_day" if (field != "nav_date"
521:                                        and status in COMPARABLE_STATUSES) else "")
522:  if field != "nav_date" and basis == "same_day" and status in COMPARABLE_STATUSES:
523:      comp.setdefault(pk, [0, 0, 0])
524:      comp[pk][0] += n
```

即：旧行只要 `status ∈ {pass, soft, mismatch}` 且不是 nav_date 行，就被当成 same_day 计入 `comp`，进而进 `mismatch_ratio`（546）与 `soft_ratio`（550）的分母。`DATE_BUCKETS`（456）= `(date_shift, stale, undetermined, soft_lag, date_lag)` 覆盖了旧词表里的 `date_lag`，所以旧行的日期异常只进 buckets、不进 comp——这点是对的。

实证（summarize('2026-12-04')；该日以旧行为主，另有 24 行 12-07 写入的 cross_source）：

| 指标 | 值 |
|---|---|
| total | 16,294 |
| comparable | 7,988 |
| mismatch | 10 |
| mismatch_ratio | 0.0012519 |
| by_status | pass 15,963、soft_lag 92、date_lag 111、mismatch 10、missing 110、missing_b 8 |
| by_pair_kind | same_source pass 15,939；cross_source pass 24 |

结论：**会**。只要 gate 的 `run_nav_as_of` 落在有旧行的日期（2026-12-04 及以前），7,964 行旧行就会以回退 same_day 的身份进分母，与新语义 cross 行混算。当前 12-07 恰好没有旧行（12-04 之后旧写入已停），所以这次没混；这是运气，不是设计。

### Q5 _persist 的写入语义与重复补跑

`cross.py:88-90、93-106`：

```python
88:  def _check_id(fcode, field, business_date, source_a, source_b):
89:      raw = "|".join(str(x) for x in (fcode, field, business_date, source_a, source_b))
90:      return hashlib.sha1(raw.encode("utf-8")).hexdigest()
...
96:  conn.executemany("INSERT OR REPLACE INTO nav_cross_check (...18 列...) VALUES (...)", rows)
```

- check_daily：255-257 先 `DELETE FROM nav_cross_check WHERE business_date=? AND source_a='em_status_snapshot' AND source_b='em_nav_snapshot'`，再 `_persist`。同日重跑 → 先删后插，**幂等**，不会累计。
- check_sample：**没有 DELETE**。check_id 含 `source_b`（88-90），所以同一 `(fcode, business_date, field)` 在 source_b 从 dj_nav 变成 em_lsjz 时会得到两个不同 check_id，**两行并存、双计**。降级当天正是这种情形。
- 旧行永不清理：库里 382,647 行 `pair_kind IS NULL` 从 2024-08-09 一直留到 2026-12-04。
- 当前库中同 `(fcode,business_date,field)` 多 source_b 的组 = **0**（SQL-9）。这是"60 天窗口内没发生换源"，不是"不会发生"。

### Q6 日期异常与 missing 是否进 mismatch 分母

不进。三条依据：

1. `COMPARABLE_STATUSES`（456）= `{pass, soft, mismatch}`；`DATE_BUCKETS`（458）= `(date_shift, stale, undetermined, soft_lag, date_lag)`。两者不相交。
2. 522 行进 `comp` 需要 `basis=='same_day'` 且 `status∈COMPARABLE_STATUSES`。date_shift 的 basis 是 `shifted`/`same_day_label_conflict`，stale 是 `stale`，undetermined 是 `no_snapshot_date`/`no_nav`——都不满足。
3. `mismatch_ratio = mismatch / comparable`（546）；date_issue 单独算（543）并单独有预算（gate.py:527-536，分母 `nav_rows`=8,703，不是 comparable=8,219）。

**missing 是例外中的例外**：它既不在 comp（522 排除），也不在 DATE_BUCKETS（456-458 无 missing）。`missing 343 + missing_a 2` 对门禁的任何一条 check 都不可见，只体现在 total 与覆盖率的缺口里。`total==0` 才会触发 496-500 的判空，而 total 含 missing，所以"全是 missing"的一天会被判成"有校验记录、comparable 为 0、ratio 为 0 → pass"。

### Q7 soft 如何参与 gate，0.40 是否掩盖真实异常

`gate.py:312-331`：

```python
319:  soft_max = float(gcfg.get("soft_ratio_warn", 0.05))
320:  ratio = summary.get("soft_ratio")
324:  if ratio is not None and ratio > soft_max:
325:      return _check("validation_tolerance_soft", "block", "warn", ...)
```

- 语义：severity 恒为 `"block"`，status 恒为 `"warn"`——**永远不阻塞**，只在 `warnings` 里留一行。`soft_ratio_warn` 是告警线，不是阻断线。
- 分母是 `comparable`（550），不是 unit_nav 总行。12-08 真实值 `3,136/8,219 = 38.16%`，距 0.40 只有 **1.85pp**；配置注释里的"35%"用的是 `3,136/8,939`（35.08%）或 `3,136/8,703`（36.03%），与 gate 分母不同口径，容易让人误以为还有 5pp 余量。
- 分布（12-08，n=3,136）：

| 分位 | delta_abs | delta_rel |
|---|---|---|
| min | 0.0009 | 0.000649 |
| p25 | 0.0014 | 0.001305 |
| median | 0.0019 | 0.001705 |
| p75 | 0.0030 | 0.002615 |
| p90 | 0.0051 | 0.004277 |
| p99 | 0.0106 | 0.008308 |
| max | 0.2988 | 0.009999 |

| delta_abs 区间 | 行数 |
|---|---|
| (0.0008, 0.001] | 1 |
| (0.001, 0.0015] | 878 |
| (0.0015, 0.002] | 762 |
| > 0.002 | 1,495 |
| > 0.01 | 44 |
| > 0.05 | 1 |

- 严格档命中情况：`delta_abs <= 0.0005` 的 **0 行**；`delta_rel<=0.001 且 delta_abs<=0.002` 的 **0 行**；仅 `delta_abs<=0.002` 有 1,641 行。也就是说 3,136 条 soft 里 **3,135 条是靠 R0 的 `rel<=0.01` 才进得来**，R1 全不满足——中位数 0.0019 是最小价格单位 0.0001 的 19 倍，47.7% 超过 strict cap 0.002，最大 0.2988（单日涨 30%）。这不是四舍五入。
- 但比"数值大"更严重的是**语义错**：3,130 条 soft 的 value_a 等于 12-07 最新净值、date_a 却写 12-04（SQL-5/6）。它们不是"容差内的中间带"，是"日期标错、值取自隔壁交易日"。0.40 这条线真正掩盖的是这个：**它给了日期错位一个合法的桶**，让 37.56% 的日期异常被记成 38.16% 的容差噪声，两者都刚好卡在预算内（date 1.60% < 5%，soft 38.16% < 40%）。

### Q8 compare() 完整分支表与 R1/R4/legacy 执行链

`compare()`（53-76）分支：

| 序 | 条件 | status | 说明 | 行号 |
|---|---|---|---|---|
| 0 | `a is None and b is None` | missing | | 60-61 |
| 0 | `a is None` | missing_a | | 62-63 |
| 0 | `b is None` | missing_b | | 64-65 |
| R0 | `delta <= abs_tol or rel <= rel_tol` | → 进 R1 | legacy 容差 | 66-68 |
| R0 | 不满足 | **mismatch** | 直接出局，不再看 R1 | 69-70 |
| R1 | `strict is None`（nav_strict_enabled=false） | pass | | 76 |
| R1 | `delta<=s_abs or (rel<=s_rel and delta<=s_cap)` | pass | | 73-74 |
| R1 | 否则 | **soft** | 在 R0 内、R1 外 | 75 |

关键点：**R1 不是前置严格档，是 R0 的子集判定**。R1 失败只会落 soft，不会落 mismatch；mismatch 集合与只跑 R0 时逐行相同（这也是 178 行注释"mismatch 集合与旧规则逐行相同"的含义）。所以"R1 严格档先判、失败后落到 legacy 判 pass→soft 还是 mismatch"这个描述与代码不符：实际是 R0 先筛掉 mismatch，R1 只在剩下的里面二分 pass/soft。

check_daily 的日期语义分支（189-219）：

| 外层条件 | compare 结果 | 后续判定 | 最终 status / basis | 行号 |
|---|---|---|---|---|
| `a_nav is None` | missing/missing_a/missing_b | 无 | 原样 / `value_only` | 185-188 |
| `has_exact` | pass | 无 | pass / `same_day` | 193-194 |
| `has_exact` | **soft** | **短路，不判日期** | soft / `same_day` | 195-196 |
| `has_exact` | mismatch | `latest_d > sd` 且值与最新净值 R0 内 pass | date_shift / `same_day_label_conflict` | 197-205 |
| `has_exact` | mismatch | 否则 | mismatch / `same_day` | 69-70 返回 |
| 无 exact，`sd is None` | — | — | undetermined / `no_snapshot_date` | 206-207 |
| 无 exact，值=最新净值 | — | — | date_shift / `shifted` | 208-213 |
| 无 exact，`latest_d > sd` | — | — | stale / `stale` | 214-217 |
| 其余 | — | — | undetermined / `no_nav` | 218-219 |

这张表就是发现 B 的根：**soft 行永远不会进 197 行**，哪怕它的 value_a 精确等于 12-07 净值、date_a 是 12-04。

### Q9 require_cross_source=false 时跨源 0 行

`gate.py:550-554`：

```python
550:  if cross.get("comparable", 0) == 0:
551:      checks.append(_check("validation_cross_source", "block",
552:                           "block" if require_cross_source else "warn",
553:                           "缺少跨供应商校验证据（最近 %s 起无抽样深检）" % (run_nav_as_of or "?"),
554:                           {"cross": cross}))
```

- 第一参数是 severity（恒 `"block"`），第二参数才是 status。开关 false → status=`"warn"`。
- `1085-1087`：`blocks = [c for c in checks if c["status"]=="block"]`；有 blocks → `"blocked"`，无 → `"warning"`。
- `commit.py:42-48`：只有 `gate.status=="blocked"` 抛 `PublicationBlocked`；`"warning"` 照常发布。
- `1089-1095` 的降级只在 `mode=="warn"` 时生效，当前 `mode=strict`，走不到。
- 实证：12-07 那轮 validation_cross_source 是 pass（comparable 144、6 个交易日、dj_nav），所以本次连 warn 都没触发。若换成 0 行，结果也只是 warning 一行，发布不受影响。

### Q10 历史旧语义行如何标记 legacy

库里**没有** semantics_version / migrated_at 之类字段。可用的判别信号只有：

| 信号 | 新语义行 | 旧语义行 | 可靠性 |
|---|---|---|---|
| `pair_kind IS NULL` | 0 行 | 382,647 行 | **唯一可靠主键** |
| `basis IS NULL` | 0 行 | 382,647 行（100%） | 与新语义完全互补 |
| `checked_at` | 2026-12-08T13:25:04~07 | ≤ 2026-12-04T21:30:13+08:00 | 强（中间无写入） |
| `tolerance` 标签 | 含 `pass_abs/pass_rel/pass_cap` | `nav_abs 0.001 / nav_rel 0.010` 或 `exact` 或 `ret_abs 0.50pp / ret_rel 0.050` | 中（`exact` 标签两边都有） |
| `status` 词表 | 有 `soft`、`date_shift`、`stale`、`undetermined` | 有 `date_lag`、`soft_lag`，无 `soft`/`date_shift` | 强 |

规模：382,647 行 / 338 个 business_date / 2024-08-09..2026-12-04（SQL-7）。构成：

| source_a / source_b | field | 行数 |
|---|---|---|
| em_status_snapshot / em_nav_snapshot | unit_nav | 178,532 |
| em_status_snapshot / em_nav_snapshot | nav_date | 177,023 |
| em_pzd / dj_nav | unit_nav | 9,525 |
| em_pzd / dj_nav | growth_pct | 9,520 |
| em_pzd_syl / fundana_metric | return_1y | 7,247 |
| em_pzd / em_lsjz | unit_nav | 400 |
| em_pzd / em_lsjz | growth_pct | 400 |

报告里应当怎么写（本次已按此执行）：把两段数据**分表呈现、不合并比率**，并在表头注明"旧段 basis 字面 100% NULL，其 same_day 身份来自 summarize 的回退规则，不是库里的值"；任何跨段趋势图必须断开或标注语义断点（2026-12-08 13:25）；不要把 382,647 行计入"当前校验能力"的分母。

---

## 三、五项统计

两个数据段 × 两个窗口。旧段 basis 字面全 NULL，其"可比"按 `cross.py:520-521` 回退认定。

| 指标 | 新语义 30d | 新语义 全量 | 旧 legacy 30d | 旧 legacy 全量 |
|---|---|---|---|---|
| unit_nav 总行 | 8,943 | 9,423 | 138,105 | 188,457 |
| 同源可比行 | 8,219 | 8,219 | 135,026 | 167,107 |
| 同源 pass | 5,081 | 5,081 | 134,993 | 166,913 |
| **同源一致率** | **61.82%** | **61.82%** | **99.98%** | **99.88%** |
| 跨源可比行 | 240 | 720 | 0 | 9,925 |
| 跨源 pass | 240 | 720 | — | 9,925 |
| **独立跨源一致率** | **100.00%** | **100.00%** | 无样本 | **100.00%** |
| date_issue（shift+stale+undet） | 139 | 139 | 0（旧词表无此三态） | 0 |
| **日期异常率** | **1.55%** | **1.48%** | 字面 0（date_lag 1,824 = 1.32%） | 字面 0（date_lag 1,832 = 0.97%） |
| same_day 行 | 8,459 | 8,939 | 135,026 | 177,032 |
| **可比覆盖率** | **94.59%** | **94.86%** | **97.77%** | **93.94%** |
| 无法验证行 | 403 | 403 | 1,255 | 1,585 |
| **无法验证比例** | **4.51%** | **4.28%** | **0.91%** | **0.84%** |

明细：

| 项 | 新语义 30d | 新语义 全量 | 旧 30d | 旧 全量 |
|---|---|---|---|---|
| status 分布 | pass 5,321（含 cross 240）、soft 3,136、missing 343、date_shift 80、undetermined 58、mismatch 2、missing_a 2、stale 1 | pass 5,801（含 cross 720）、soft 3,136、missing 343、date_shift 80、undetermined 58、mismatch 2、missing_a 2、stale 1 | pass 134,993、date_lag 1,824、mismatch 33、missing 1,163、missing_b 90、missing_a 2 | pass 176,838、soft_lag 8,008、date_lag 1,832、missing 1,465、mismatch 194、missing_b 108、missing_a 12 |
| basis 字面 NULL | 0 | 0 | 100% | 100% |
| 新语义 total 构成 | 8,703 same_source + 240 cross | 8,703 same_source + 720 cross | — | — |

读数注意：

1. **新语义的同源一致率 61.82% 不能与旧段的 99.88% 直接比**。旧段同源是"状态快照 vs 净值快照"两条内部链路，旧容差下 mismatch 只有 194/167,107；新段是同一对源，但加了 R1 严格档——soft 3,136 全部是新段才有的中间带，它们把 pass 从 8,217 压到 5,081。**差异来自口径（R1 上线），不是数据质量下降**。
2. **跨源 100% 是抽样自选的产物**，不是"跨源没问题"：30d 只有 240 行、覆盖 60 天里被抽中的 12 只基金（`daily.py:236-246`，`daily_cross_sample` 默认 12），且可比集是两侧交集（361-362），缺的日期不落 missing。
3. **旧段"日期异常率"是字面 0，但 date_lag 有 1,832 行**。旧词表用 `date_lag` 表示日期错位，新词表拆成 `date_shift/stale/undetermined`。跨段比较必须用 `date_lag + date_shift + stale + undetermined`，否则会得出"旧数据日期全对"的错误结论。
4. **无法验证比例新段 4.28% vs 旧段 0.84%**：新段多出的 343 条 missing 是 a 侧状态快照没有净值（185-188，basis=`value_only`）造成的（另有 undetermined 58 走 206-219），旧段同日 missing 只有 1,465/188,457。这与 12-08 当天数据源可用性有关，不能外推。

---

## 四、SQL 原文

全部只读，`file:/app/var/db/fundana.db?mode=ro`。

**SQL-1 总量与语义分段**

```sql
SELECT CASE WHEN pair_kind IS NULL THEN 'legacy' ELSE pair_kind END AS seg,
       COUNT(*) n
FROM nav_cross_check
GROUP BY 1 ORDER BY 2 DESC;
-- legacy 382647 / same_source 17062 / cross_source 1416
```

**SQL-2 门禁日期 vs check_daily 写入日期**

```sql
SELECT business_date, pair_kind, field, COUNT(*) n
FROM nav_cross_check
WHERE field IN ('unit_nav','growth_pct')
  AND business_date IN ('2026-12-07','2026-12-08')
GROUP BY 1,2,3 ORDER BY 1,2,3;
-- 2026-12-07 cross_source unit_nav 12 / growth_pct 12
-- 2026-12-08 same_source unit_nav 8703 / nav_date 8359

SELECT run_id, business_date, nav_as_of, metric_as_of
FROM screen_run WHERE run_id='20261208T132728-screen-4553f3';
-- business_date 2026-12-08, nav_as_of 2026-12-07
```

**SQL-3 单日状态分布**

```sql
SELECT field, status, COUNT(*) n
FROM nav_cross_check
WHERE business_date='2026-12-08'
GROUP BY 1,2 ORDER BY 1,3 DESC;
```

**SQL-4 五项统计（参数化，脚本 cross_stats.py:26-43 的实际语句）**

```sql
-- 同源/跨源一致率（新语义；旧语义把 pk 换成 pair_kind_of 的 CASE）
SELECT COUNT(*) comp,
       SUM(CASE WHEN status='pass'     THEN 1 ELSE 0 END) pass,
       SUM(CASE WHEN status='soft'     THEN 1 ELSE 0 END) soft,
       SUM(CASE WHEN status='mismatch' THEN 1 ELSE 0 END) mis
FROM nav_cross_check
WHERE field='unit_nav' AND pair_kind IS NOT NULL
  AND business_date >= :cut30            -- 全量时去掉这一行
  AND pair_kind = :kind                  -- same_source / cross_source
  AND COALESCE(basis,'') = 'same_day'
  AND status IN ('pass','soft','mismatch');

-- 覆盖率
SELECT COUNT(*) FROM nav_cross_check
WHERE field='unit_nav' AND pair_kind IS NOT NULL
  AND business_date >= :cut30
  AND COALESCE(basis,'') = 'same_day';
```

旧语义的等价条件（cross_stats.py:21-22）：

```sql
-- pk
(CASE WHEN (source_a='em_status_snapshot' AND source_b='em_nav_snapshot')
        OR source_a=source_b THEN 'same_source' ELSE 'cross_source' END)
-- basis
(CASE WHEN basis IS NULL AND status IN ('pass','soft','mismatch')
      THEN 'same_day' ELSE COALESCE(basis,'') END)
```

**SQL-5 soft 的 delta 分布**

```sql
SELECT delta_abs, delta_rel FROM nav_cross_check
WHERE business_date='2026-12-08' AND field='unit_nav' AND status='soft';
```

**SQL-6 soft 是否等于最新净值（发现 B 的核心）**

```sql
WITH latest AS (
  SELECT fcode, MAX(nav_date) d FROM fund_nav_daily GROUP BY fcode
)
SELECT x.status, COUNT(*) n,
       SUM(CASE WHEN ABS(x.value_a - n.unit_nav) < 1e-9 THEN 1 ELSE 0 END) eq_latest,
       SUM(CASE WHEN ABS(x.value_a - n.unit_nav) < 1e-9 AND x.date_a <> l.d
                THEN 1 ELSE 0 END) shifted_like
FROM nav_cross_check x
JOIN latest l ON l.fcode = x.fcode
JOIN fund_nav_daily n ON n.fcode = l.fcode AND n.nav_date = l.d
WHERE x.business_date='2026-12-08' AND x.field='unit_nav'
GROUP BY x.status;
-- pass       5081 / 5074 / 4563
-- soft       3136 / 3130 / 3130
-- date_shift   80 /   80 /   80
-- undetermined 58 /    1 /    0   （55 行可连接，3 行 fcode 不在 fund_nav_daily）
-- mismatch/missing/missing_a/stale 均 0
```

**SQL-7 旧语义规模与构成**

```sql
SELECT COUNT(*) rows, COUNT(DISTINCT business_date) days,
       MIN(business_date) min_d, MAX(business_date) max_d, MAX(checked_at) last_ck
FROM nav_cross_check WHERE pair_kind IS NULL;
-- 382647 / 338 / 2024-08-09 / 2026-12-04 / 2026-12-04T21:30:13+08:00

SELECT source_a, source_b, field, COUNT(*) n
FROM nav_cross_check WHERE pair_kind IS NULL
GROUP BY 1,2,3 ORDER BY 4 DESC;
```

**SQL-8 旧语义单日（12-04）构成，用于验证 Q4 混入**

```sql
SELECT field, status, COUNT(*) n
FROM nav_cross_check WHERE business_date='2026-12-04'
GROUP BY 1,2 ORDER BY 1,3 DESC;
```

**SQL-9 跨源重复行检查**

```sql
SELECT COUNT(*) dup_groups, COALESCE(SUM(n),0) dup_rows FROM (
  SELECT fcode, business_date, field, COUNT(DISTINCT source_b) n
  FROM nav_cross_check WHERE pair_kind='cross_source'
  GROUP BY 1,2,3 HAVING COUNT(DISTINCT source_b) > 1
);
-- 0 / 0
```

**SQL-10 门禁证据落库**

```sql
SELECT run_id, status, blocks_json, warnings_json
FROM publication_gate
WHERE run_id='20261208T132728-screen-4553f3';
```

---

## 五、复现

统计（只读，脚本在 stage4/ 下）：

```bash
cd C:/Users/nick/Documents/fund
docker compose exec -T api python - < fund/audit/2026-12-api-audit/stage4/cross_stats.py | tee fund/audit/2026-12-api-audit/stage4/cross_stats.out
```

单条 SQL：

```bash
cd C:/Users/nick/Documents/fund
docker compose exec -T api python - <<'PY'
import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
for r in c.execute("SELECT field,status,COUNT(*) FROM nav_cross_check "
                   "WHERE business_date='2026-12-08' GROUP BY 1,2"):
    print(r)
PY
```

口径自检（应与本文数字一致）：MAXD=2026-12-08、CUT30=2026-11-09、新段 total 9,423（30d 8,943）、旧段 total 188,457（30d 138,105）。

---

## 六、局限与建议

局限：

1. 只读快照，未做写路径实验；`INSERT OR REPLACE` 的幂等性来自代码阅读与 `check_id` 构成，不是实测。
2. 30 天窗口按 `MAX(business_date)-29` 定义；若后续补跑 12-09 之后的数据，窗口会滑动，数字需重跑。
3. 旧段 basis 字面 100% NULL，"same_day"是回退认定的，不是库里的值；旧段所有比率都带这层推定。
4. `shifted_like` 依赖 `fund_nav_daily` 与 `nav_cross_check` 的 fcode 可连接；未连接上的行（undetermined 58 中的 3 行）未计入该口径。
5. 未审计 `check_period_returns` 的 return_1y 语义（被 summarize 与 cross_source_summary 双重排除，不影响门禁）。

建议（按影响排序，本次未执行任何改动）：

1. **统一日期口径**：gate.py:491 改用 `summary.business_date` 或 `MAX(business_date)`，而不是 `screen_run.nav_as_of`；否则 check_daily 每天写的行永远晚一天进门禁。这是最高优先级——它让 12-08 全部 17,062 行证据失效。
2. **把 soft 的日期判定前置**：cross.py:195-196 在 `soft += 1` 之前，先跑 197-205 的"值等于最新净值且 date_a≠latest_d"判定；命中则记 `date_shift`（可保留 soft 标记在 detail 里）。按 12-08 数据，这会把 3,130 行从 soft 移到 date_shift，日期异常率 1.60% → 37.56%，触发 validation_date_alignment block——这正是应该发生的。
3. **check_sample 用 pair_kind_of**：372/382 改成 `pair_kind_of("em_pzd", source_b)`，并对 em_lsjz 降级单独记 `detail_json.degraded_from="dj_nav"`；source_a 取实际 provenance。
4. **cross_source_summary 排除同供应商**：在 SQL 里加 `AND NOT (source_a LIKE 'em_%' AND source_b LIKE 'em_%')`，或按 source_registry 的 vendor 字段 join。
5. **legacy 标记**：加 `semantics_version` 列或一次性 backfill `pair_kind/basis`；在 backfill 前，报告与门禁都应显式按 `pair_kind IS NULL` 分段。
6. **missing 单独预算**：missing 现在对门禁完全不可见；建议并入"无法验证比例"并给一条 warn/block 线（新段 4.28%，旧段 0.84%，差 5 倍，值得看）。
7. **文案**：gate.py:511-515 的"同源同日可比"应改为"同日可比（同源+跨源）"，或按 `summary["same_source"]/["cross_source"]` 分列。

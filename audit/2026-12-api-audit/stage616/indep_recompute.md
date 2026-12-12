# Fundana 指标独立复算（Stage 6.16 §5.3）

**结论：独立复算通过。** 生产库 fund_metric（契约 `fundana-risk-2026.12.1`，批次 computed_at=2026-12-12T22:53-22:55 全量重算，as_of=2026-12-11）的 8,448 只基金 × 9 个持有期 = 76032 行，逐行复算并比对 35 个字段：**失败 0 行**，最大绝对偏差 2.22e-12（raw_calmar，浮点末位），全部在预登记容差内。

## 1 方法与取数
- 表：`fund_metric`（指标，与 `fund_nav_daily` 联接导出）；只读 URI `file:/app/var/db/fundana.db?mode=ro`，容器 `docker exec -i fundana-api python - < script` 导出 JSON，本机计算，未复制 8.9GB 库。
- 批次：只比 `computed_at` 以 `2026-12-12T22:5` 开头的 75780 行；12-10 的 252 行为过期批次（仅 1 行数值漂移：020077，清盘后无新净值），按容差文件排除并单列。
- 实现：`indep/indep_engine.py`，纯标准库（本机 .venv 无 numpy/pandas），**不 import fundana.metrics.* / fundana.navfusion**；窗口、收益还原、风险数学全部按定义重写。
- 校验：nav_sig（全历史净值签名）8448/8448 只一致；n_obs/start_date/end_date 不一致 0/0/0。

## 2 样本
- A 组（primary，`daily_growth_pct`）：8448 只 / 75780 行（全量，无抽样；type_group 全为 bond，含全部 primary 债券型即全库）。
- B 组（代理口径）：**83 只**（accum_proxy 82 + price_return_proxy 1）/ 410 行。任务书「47 只」的前提已过期。
- C 组（return_basis=none）：893 行 / 517 只，指标全 NULL。

## 3 公式（与生产契约同定义）
- years = span/365.25；annual = (Π(1+r))^(1/years) − 1；freq = max(1, min(252, n/years))；vol = sample_std(ddof=1)×sqrt(freq)。
- Sharpe = (annual − rf)/vol，rf=0.0164，封顶 ±5；Sortino = (annual − MAR)/downside_dev，MAR=0，downside_dev = sqrt(mean(min(r−mar_per,0)^2))×sqrt(freq)，封顶 ±10；Calmar = annual/mdd（peak 含 1.0），封顶 ±20；mdd 为窗口内最大回撤。
- 收益还原：growth 覆盖 ≥max(1,int(0.9n)) 用 growth；acc ≥max(2,int(0.9n)) 用 Δacc（分红日修正）；否则 unit（价格代理）；伪零/拆分按定义重建，首行作 anchor 丢弃。

## 4 容差与实际偏差
- 预登记：`indep/TOLERANCE.md`（sha256 bf9531c9f2eb9c5b…，比对前写定，之后未改）；浮点 1e-9（比例类 1e-7），整数/字符串精确。

| 指标 | 比对行 | PASS | FAIL | 最大绝对偏差 | 最大相对偏差 | 容差 | 判定 |
|---|---|---|---|---|---|---|---|
| `total_return_pct` | 75780 | 75780 | 0 | 0 | 0 | 1e-7 | PASS |
| `annual_dec` | 75780 | 75780 | 0 | 2.22e-16 | 9.23e-14 | 1e-9 | PASS_within_tolerance |
| `vol_dec` | 75780 | 75780 | 0 | 2.78e-17 | 2.34e-16 | 1e-9 | PASS_within_tolerance |
| `mdd_dec` | 75780 | 75780 | 0 | 0 | 0 | 1e-9 | PASS |
| `sharpe` | 75780 | 75780 | 0 | 5.86e-14 | 1.10e-13 | 1e-9 | PASS_within_tolerance |
| `sortino` | 75780 | 75780 | 0 | 2.26e-13 | 9.23e-14 | 1e-9 | PASS_within_tolerance |
| `calmar_dec` | 75780 | 75780 | 0 | 5.55e-13 | 9.23e-14 | 1e-9 | PASS_within_tolerance |

- 26/35 字段逐位相同；非零差全在浮点末位（annual 2.2e-16、vol 2.8e-17、sharpe 5.9e-14、sortino 2.3e-13、calmar 5.6e-13、raw_calmar 2.2e-12）。

## 5 Sharpe：旧「median 乘积」纠错
| 周期 | 基金数 | 旧法 median(annual)/median(vol) | 正确：横截面中位数 | 均值 | 等权组合 | 旧/正确 |
|---|---|---|---|---|---|---|
| 7d | 7747 | 20.326 | 5.000 | 3.734 | 5.000 | 4.07× |
| 30d | 7503 | 0.602 | -0.960 | -0.644 | -1.827 | -0.63× |
| 90d | 7802 | 1.453 | -0.058 | 0.010 | -1.442 | -25.06× |
| 180d | 7604 | 2.033 | 0.240 | 0.219 | -0.985 | 8.48× |
| 365d | 7373 | 3.091 | 1.120 | 0.883 | 0.166 | 2.76× |
| 730d | 6554 | 2.210 | 0.466 | 0.466 | 1.499 | 4.74× |
| 1095d | 5081 | 2.989 | 1.360 | 1.293 | 1.646 | 2.20× |
| 1460d | 4287 | 3.208 | 1.560 | 1.520 | 1.576 | 2.06× |
| 1825d | 3431 | 2.905 | 1.350 | 1.250 | 1.600 | 2.15× |

365d：旧法 3.091 vs 正确 1.120（高估 2.76×），组合 0.166；7d：20.33 vs 5.00（封顶饱和，81.94% 触顶）。原因：median(a/v)≠median(a)/median(v)，且分量比值可绕过 ±5 封顶；跨周期相乘（0.0997）量纲错误。

## 6 Calmar n=0 根因
| 假设 | 实际计数 | 结论 |
|---|---|---|
| 样本 | 当前批次非空 51521/76032 行，最少周期 7d 也有 3074 只 | 全库不成立 |
| 窗口 | fund_metric_daily 无 7d/1460d（16 个 as_of）；snapshot 只有 365/1095/1825 | 成立（历史表真空） |
| NULL | 当前 24511 行 NULL（32.24%）：mdd=0 6002、mdd NULL 18509、years NULL 1190 | 成立且常态 |

字面 n=0 只在两处：① scope `bond_cash_enhanced`（`calmar_min` 全表仅 4 行 enter 为 NULL，全属该 scope，n=9；现存 6 只成员 000237、000889、007607、166021、166904、519123 全部清盘、fund_metric 0 行）；② `fundana/screen/engine.py:686-692 _floor_peer()` 写死 `{"n":0,"fallback":true}`（同类<30 触发，运行史 126 个增强债分组最小 n=100，从未触发）。forward_observation 无 calmar 列。

## 7 B 组口径
- 有生产值 43 只，其中 **不可比 43 只**（partial_growth 42 + no_growth 1）、可比 0 只；另 40 只生产 total 全 NULL（窗口致命）。
- 生产 total 与独立 Δacc 链差 ≤1e-9（代理算术正确）；与 growth 链最大 9.346pp、中位 0.427pp；acc 与 unit 链最大 13.979pp（25 行含分红，0 行拆分）。逐只见 `indep/b_group_detail.csv`。

## 8 未覆盖 / 局限
- 只覆盖一个批次：12-10 的 252 行按容差文件排除（1 行漂移）；更早契约未复算。
- 复算证明「实现符合契约定义」，不证明定义本身最优（如 years<0.05 时 7d 年化放大、freq 252 与 years 365.25 混用）。
- 组合 Sharpe 用等权、日期对齐、rf=0.0164；规模/费率加权会不同。
- undefined_reasons_json 文本序列未逐条比对（只比结构字段与派生成分）。

## 9 复跑
```bash
cd audit/2026-12-api-audit/stage616/indep
docker exec -i fundana-api python - < exp_metrics.py | gzip > metrics.jsonl.gz
docker exec -i fundana-api python - < exp_nav_full.py | gzip > navfull.jsonl.gz
docker exec -i fundana-api python - < exp_calmar_evidence.py > calmar_evidence.json
docker exec -i fundana-api python - < exp_invalid_extra.py > invalid_extra.json
PYTHONIOENCODING=utf-8 /c/Users/nick/Documents/fund/fund/.venv/Scripts/python.exe indep_recompute_run.py   # ~190s
PYTHONIOENCODING=utf-8 /c/Users/nick/Documents/fund/fund/.venv/Scripts/python.exe finalize.py
```
产物：stage616/indep_recompute.json（含 A 组 per_fund_max_abs_diff + 365d 逐只生产/独立值对照 + B 组分类 + Calmar 三假设）、indep_recompute.md（本文件）、independent_recompute.md（长版）、indep/a_group_rows.csv.gz（75,780 行 × 7 指标 prod/indep/absdiff）、indep/b_group_detail.csv、indep/TOLERANCE.md。

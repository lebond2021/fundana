# publication 资格核查（P0 / F-78）

生成：2026-12-11 10:59 +08:00 · git fcd9d19 · 数据源 production-readonly（run_context_v2.pools_json 快照，未重算 coverage）
证据：`publication_eligibility.json`（probe_pub_elig.py，容器内只读）

## 结论

1. **三条发布的 nav_as_of 都是 2026-12-10，但覆盖证据都指向 2026-12-04**。freshness_json 的 nav.effective_date 三条一致为 2026-12-04（effective_coverage_pct 95.09%），max_date=2026-12-10 但 max_coverage 只有 88.64/88.71/88.88%。即「正式净值日 X、覆盖证据指向旧日期 Y」的错位在 gen98/gen99/gen100 上全部成立，lag 6/6/7 天；门禁只记 stale_publication(warn) 未阻断。
2. **按 88%/97% 双门，三条都合格**：到期 7713/7932=97.24%、7719/7932=97.31%、7720/7932=97.33%（线 97%）；全量 7749/8742=88.64%、7755/8742=88.71%、7770/8742=88.88%（线 88%）。due_pass=true、full_pass=true。
3. **按 90% 旧门，三条都不合格**：88.64/88.71/88.88 < 90，legacy_coverage_90.pass=false。should_disclose 段的 publish_qualified=false / publish_blocker=coverage_below_publish_threshold 即由此而来——注意它的 effective_coverage_pct 92.38/92.45/92.63 是 by_date_denominator（eligible 8388）口径，与 exact_date 口径 88.6x 不是同一个分母。
4. **同日同快照同池判定**：三条 publication 的 business_date 均为 2026-12-10、context 各自独立、基金池 8742 一致；按双门判「合格」，按旧 90 门判「不合格」。两条口径冲突的根因是分母（8742 vs 8388）与是否要求 exact_date，而非数据本身变化。
5. **candidate/not_before 与 blocked_by**：gen98 候选 2 个（12-10 7749/88.64、12-09 7821/89.46），gen99/gen100 各 1 个（12-10）；not_before 依次 2026-12-09 / 2026-12-10 / 2026-12-10；三条 blocked_by 全为空。
6. **12-04 是近期唯一过 90% 的日期**（8313/8742=95.09%），这正是 freshness 把 effective_date 锁在 12-04 的原因；12-10 只有 88.6x%。

## 关键数字

| 项 | gen98 | gen99 | gen100 |
|---|---|---|---|
| publication_id | 19d13f5a…（gen98 a50fdb16…）| e270edc3… | 19d13f5a71a5469fa7a93078370b418a |
| run_id | 20261210T231210-screen-c5bc91 | 20261210T232537-screen-2704af | 20261211T073802-screen-2e8975 |
| context_id | 62e958de… | 6c70ba02… | fa94fec445ca93e832e239f00a77bf48 |
| business_date / nav_as_of | 2026-12-10 / 2026-12-10 | 同 | 同（screen_run 记 2026-12-11）|
| 全量覆盖 | 7749/8742 = 88.64% | 7755/8742 = 88.71% | 7770/8742 = 88.88% |
| 到期覆盖 | 7713/7932 = 97.24% | 7719/7932 = 97.31% | 7720/7932 = 97.33% |
| expected_disclosure | 7693/7818 = 98.40% | 7699/7818 = 98.48% | 7711/7818 = 98.63% |
| overdue 率 | 130/8273 = 1.57% | 124/8273 = 1.50% | 112/8273 = 1.35% |
| freshness effective | 2026-12-04 / 95.09% | 同 | 同 |
| freshness max | 2026-12-10 / 88.64% | 88.71% | 88.88% |
| publish_qualified | false | false | false |

## 与任务书冲突

- 任务书假定 92.20%（=7770/8427，disclosure_expected='yes' 口径）。92.20% 与 8,175 的 405：8427×0.97=8174.19→8175，8175−7770=405，即距 97% 到期门还差 405 只；8,175 是通过线分子，不是观测值。
- 任务书给的 gen98 publication_id 应为 a50fdb160e504062ba9a61c814aa79ac（19d13f5a 是 gen100）。
- screen_run.business_date（12-11）与 run_context_v2.business_date（12-10）不一致，stale_publication 证据即取前者。

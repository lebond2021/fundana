# 生命周期交集与到期分母敏感性（P0）

生成：2026-12-11 10:59 +08:00 · git fcd9d19 · production-readonly
证据：`lifecycle_intersect.json`（probe_lifecycle_final.py）

## 结论

1. **A 集合 = 514 只（first_seen_date=2026-12-08 的全库新增），其中名称以 T 结尾 507 只**。用「成立日推算」路线得到 0 只——unknown 池 221 只的 estab_date 全为 NULL，fund_lifecycle_state 也没有承诺日字段，所以「2027-01-07 悬崖」只能靠 first_seen + 30 天宽限（12-08 + 30 = 2027-01-07）推出。
2. **三个候选集合互相嵌套**：B1（12-08 批次无净值）221、B2（unknown_lifecycle）314、B3（无净值集合）354；A∩B1 = A∩B2 = A∩B3 = 221，B1∩B3 = 221。即 12-08 那批 221 只同时是「无净值」和「unknown_lifecycle」，A 中另外 293 只（514−221）已被判为 screening/should_disclose，有净值。
3. **A 的全部 514 只 lifecycle_state 都是 UNKNOWN**，没有一只是 ACTIVE/TERMINATED——这批基金在库里连存续状态都没定。
4. **97% 到期门只在「314 只 unknown 不进分母」时成立**。gen100 到期 7720/7932 = 97.33%：把 221 只排除出分母 → 7720/7711 = 100.12%；把 221 计入分母 → 7720/8153 = 94.69%；把全部 314 计入 → 7720/8246 = 93.62%（跌破 97%）。gen99 同向（97.31% → 100.10% / 94.68%）。
5. **分母公式**：due_universe_size 7932 = daily 7818 + irregular 26 + unknown_schedule 83 + weekly 5；lifecycle_pending 360 只 due=0，不进分母。到期覆盖率分子用 by_class 求和（daily 7698 + irregular 19 + unknown_schedule 3 + weekly 0 = 7720），与 verified_due_covered 完全一致。
6. **结论**：97.33% 是口径产物而非数据改善——把 314 只 estab_date 缺失的基金按「无到期义务」处理，等于默认它们不该披露；一旦按 should_disclose 口径（8427）要求到期，覆盖率跌到 93.6%。

## 关键数字

| 集合 | 定义 | 数量 |
|---|---|---|
| A | first_seen 2026-12-08 | 514 |
| A_T | A 中名称以 T 结尾 | 507 |
| B1 | 12-08 批次无净值 | 221 |
| B2 | unknown_lifecycle | 314 |
| B3 | last_nav_date 为空 | 354 |
| A∩B1 / A∩B2 / A∩B3 | | 221 / 221 / 221 |
| A−B2 | | 293 |
| A_T∩B2 / A_T∩B3 | | 215 / 215 |

三态组合（9,215 行）：NOT_DUE/AVAILABLE/ACTIVE 7,972；NOT_DUE/AVAILABLE/TERMINATED 494；UNKNOWN/AVAILABLE/UNKNOWN 372；UNKNOWN/NOT_CHECKED/UNKNOWN 314；UNKNOWN/NO_VENDOR_NAV_SERIES/UNKNOWN 40；DUE/AVAILABLE/ACTIVE 20；UNKNOWN/AVAILABLE/ACTIVE 3。

## 与任务书冲突

- 任务书写 224 只：那是 stage611 时点（319 只 unknown 中 224 只），当前是 314/221。
- 354 = 314（未查）+ 40（查过但无 vendor 序列），与 audit_report.md:938 一致。

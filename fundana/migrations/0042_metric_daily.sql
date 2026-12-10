-- P1-7：指标层加时间维度。
--
-- 问题：fund_metric 每个 (fcode, period_days, contract) 只保留最新一期，历史 as-of 的
-- 1y/3y 指标只能靠 compute_fund(dry_run=True) 现算重放，既无法审计“当时看到的数”，
-- 也无法直接算“指标变化 → 后续收益”的横截面关系（例如 3y 夏普分位的变化率）。
-- 做法：每个交易日落一份快照，只存打分与门禁真正用到的字段，按 (fcode, as_of,
-- period_days, formula_contract) 去重；fund_metric 仍是“最新一期”的权威表，
-- 下游查询不改。日更只写 90/365/1095 三个周期，控制体积（约 8k 只 x 3 = 2.4 万行/日）。
CREATE TABLE IF NOT EXISTS fund_metric_daily(
    fcode                  TEXT NOT NULL,
    as_of                  TEXT NOT NULL,
    period_days            INTEGER NOT NULL,
    formula_contract       TEXT NOT NULL,
    n_obs                  INTEGER,
    years                  REAL,
    total_return_pct       REAL,
    annual_dec             REAL,
    vol_dec                REAL,
    sharpe                 REAL,
    sortino                REAL,
    calmar_dec             REAL,
    mdd_dec                REAL,
    non_negative_ratio_pct REAL,
    fee_pct                REAL,
    undefined              INTEGER NOT NULL DEFAULT 0,
    computed_at            TEXT NOT NULL,
    PRIMARY KEY(fcode, as_of, period_days, formula_contract)
);
CREATE INDEX IF NOT EXISTS idx_fmd_as_of ON fund_metric_daily(as_of, period_days);
CREATE INDEX IF NOT EXISTS idx_fmd_code ON fund_metric_daily(fcode, as_of);

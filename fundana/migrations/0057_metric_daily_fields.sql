-- F-57（Stage 6.8）：指标日快照缺列 → 筛选输入断裂。
--
-- 症状（生产 run 20261209T073753-screen-a6bbca，连续 3 个 run 同款）：
--   * enhanced=0：日快照表没有 positive_ratio_pct，_m(cand,365,"positive") 恒 None，
--     875 只增强候选 100% positive:missing；
--   * long=0：日快照只写 90/365/1095 三个周期，1825 窗口恒缺失。
-- 处理：补齐日快照的字段（正收益/平盘比例），周期扩容由 engine.DAILY_PERIODS 决定；
-- 历史行留 NULL，由 PIT 读取层用 fund_metric（end_date<=as_of）按字段/周期补，
-- 并在 meta 里显式标记 filled，不把补出来的值伪装成当时落盘的快照。
ALTER TABLE fund_metric_daily ADD COLUMN positive_ratio_pct REAL;
ALTER TABLE fund_metric_daily ADD COLUMN flat_ratio_pct REAL;

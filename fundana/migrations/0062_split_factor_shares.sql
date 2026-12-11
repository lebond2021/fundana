-- 0062：split_factor 口径纠正为「份额倍数」（1 份 → factor 份）
--
-- 0061 建表注释就写的是份额倍数，但首版 pzd_corporate_actions 存的是**净值倍数**
-- （nav_after / nav_before），两者互为倒数。折算日 r=(s·nav_after)/nav_before−1，
-- 用净值倍数当 s 会把一次净值减半折算算成 −50% 的收益（010983 2026-08-21 −5.08%、
-- 519161 2026-07-10 −6.22% 就是这样被 refcalc 算出来的）。
--
-- 迁移只反转既有 split/convert 行的因子，不改事件日期、金额与证据状态；
-- dividend 事件的 split_factor 为 NULL，不受影响。

UPDATE fund_corporate_action
   SET split_factor = ROUND(1.0 / split_factor, 6)
 WHERE event_type IN ('split', 'convert')
   AND split_factor IS NOT NULL
   AND split_factor > 0;

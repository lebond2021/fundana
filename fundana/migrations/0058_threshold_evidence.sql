-- F-48（Stage 6.8）：阈值决策不可复现。
--
-- 症状（生产 run 20261209T073753-screen-a6bbca 的 dynamic_binding.json）：
--   composite_q70_raw=null、composite_floor=null、composite_inactive=false、
--   threshold_availability.metadata_present=["n"]。
-- 根因不是估计函数算不出来（母体 2,202 只重算 q70=50.6134、max(62, q70)=62），
-- 而是 freeze_thresholds 只把 7 条必要阈值的 enter/exit 写进 screen_threshold，
-- 元数据（q70 原始值、固定底线、是否动态失效、风格底线、winsor/quantile 参数、
-- 母体规模）从没落库；同批次重跑走 load_frozen，读回来只有 enter/exit，
-- dynamic_binding 于是把"没记录"渲染成"null / false"。
--
-- 处理：新增一张只增不改的阈值证据表，冻结时逐 scope 写入原始估计值。
-- 不塞进 screen_threshold：那张表的 metric 是阈值键，混元数据会让
-- threshold_availability 的"必要/元数据"分类失效（F-07 修过一次）。
CREATE TABLE IF NOT EXISTS screen_threshold_meta (
    batch_id    TEXT NOT NULL,
    scope       TEXT NOT NULL,
    key         TEXT NOT NULL,
    value_json  TEXT,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (batch_id, scope, key)
);
CREATE INDEX IF NOT EXISTS idx_threshold_meta_batch ON screen_threshold_meta(batch_id);

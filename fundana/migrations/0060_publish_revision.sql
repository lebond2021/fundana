-- 0060: F-69 同日重复发布幂等（D-71）与同日修订归因。
-- publication：同日、同净值日、实质内容确实变化时允许再发，但必须留下替代关系与原因，
-- 不得覆盖原始预测事实（历史行只增不改）。
ALTER TABLE publication ADD COLUMN supersedes_publication_id TEXT;
ALTER TABLE publication ADD COLUMN revision_reason TEXT;

-- forward_cohort：同日修订产生的 cohort 不是新的独立预测样本，必须可识别。
ALTER TABLE forward_cohort ADD COLUMN is_revision INTEGER NOT NULL DEFAULT 0;
ALTER TABLE forward_cohort ADD COLUMN revision_of TEXT;

CREATE INDEX IF NOT EXISTS idx_publication_nav_asof ON publication(nav_as_of, generation);
CREATE INDEX IF NOT EXISTS idx_forward_cohort_business ON forward_cohort(business_date, is_revision);

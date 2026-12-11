
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
print([r[1] for r in c.execute("PRAGMA table_info(fund_fee_tier)")])
print("by_kind", list(c.execute("SELECT kind, COUNT(*), COUNT(DISTINCT fcode) FROM fund_fee_tier GROUP BY kind")))
print("red funds", c.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier WHERE kind='redemption'").fetchone())
print("open-ended tiers", c.execute("SELECT COUNT(*) FROM fund_fee_tier WHERE kind='redemption' AND (days_hi IS NULL OR days_hi>=100000)").fetchone())
print("max days_hi dist", list(c.execute("SELECT CASE WHEN days_hi IS NULL THEN 'null' WHEN days_hi>=100000 THEN 'inf' ELSE CAST(days_hi AS TEXT) END k, COUNT(*) FROM fund_fee_tier WHERE kind='redemption' GROUP BY k ORDER BY 2 DESC LIMIT 12")))
print("rate>0 with days_hi>=365", c.execute("SELECT COUNT(*), COUNT(DISTINCT fcode) FROM fund_fee_tier WHERE kind='redemption' AND rate_pct>0 AND (days_hi IS NULL OR days_hi>365)").fetchone())
print("sample rows", list(c.execute("SELECT fcode, tier_no, days_lo, days_hi, rate_pct FROM fund_fee_tier WHERE kind='redemption' LIMIT 8")))
print("funds w/ max days_hi<365", c.execute("SELECT COUNT(*) FROM (SELECT fcode, MAX(COALESCE(days_hi, 999999)) m FROM fund_fee_tier WHERE kind='redemption' GROUP BY fcode HAVING m<=365)").fetchone())

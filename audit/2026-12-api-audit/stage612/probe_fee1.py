
import sqlite3, json, collections
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
print('--- fee kind counts ---')
for r in c.execute("SELECT kind,count(*),count(DISTINCT fcode) FROM fund_fee_tier GROUP BY 1 ORDER BY 2 DESC"):
    print(tuple(r))
print('--- fee_schedule kinds ---')
for r in c.execute("SELECT kind,count(*),count(DISTINCT fcode) FROM fund_fee_schedule GROUP BY 1 ORDER BY 2 DESC"):
    print(tuple(r))
print('--- fee_meta rows ---', c.execute("SELECT count(*) FROM fund_fee_meta").fetchone()[0])
print('--- redemption tier boundary pairs (days_lo,days_hi) top ---')
for r in c.execute("SELECT days_lo,days_hi,count(*) n FROM fund_fee_tier WHERE kind='redemption' GROUP BY 1,2 ORDER BY n DESC LIMIT 25"):
    print(tuple(r))
print('--- funds with redemption tiers ---', c.execute("SELECT count(DISTINCT fcode) FROM fund_fee_tier WHERE kind='redemption'").fetchone()[0])
print('--- funds with any tier ---', c.execute("SELECT count(DISTINCT fcode) FROM fund_fee_tier").fetchone()[0])
print('--- funds in meta without any redemption tier ---')
print(c.execute("""SELECT count(*) FROM fund_fee_meta m WHERE NOT EXISTS(SELECT 1 FROM fund_fee_tier t WHERE t.fcode=m.fcode AND t.kind='redemption')""").fetchone()[0])
print('--- distinct fcode union ---')
print(c.execute("SELECT count(*) FROM (SELECT fcode FROM fund_fee_meta UNION SELECT fcode FROM fund_fee_tier)").fetchone()[0])
print('--- sample redemption rows ---')
for r in c.execute("SELECT fcode,tier_no,days_lo,days_hi,rate_pct,raw_label FROM fund_fee_tier WHERE kind='redemption' LIMIT 8"):
    print(tuple(r))
print('--- forward_observation status/horizon ---')
for r in c.execute("SELECT status,horizon_days,count(*) FROM forward_observation GROUP BY 1,2 ORDER BY 1,2"):
    print(tuple(r))
print('--- forward cohort count ---', c.execute("SELECT count(*) FROM forward_cohort").fetchone()[0])
print('--- matured total ---', c.execute("SELECT count(*) FROM forward_observation WHERE status='matured'").fetchone()[0])

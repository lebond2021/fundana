
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
# 污染码：2026Q3 与更早期间完全相同的行
rows = list(c.execute("""
 WITH prev AS (SELECT bond_code, pct_nav, market_value_wan FROM src_zqcc_holding WHERE report_period < '2026Q3'),
 cur AS (SELECT DISTINCT fcode, bond_code, pct_nav, market_value_wan FROM src_zqcc_holding WHERE report_period='2026Q3')
 SELECT DISTINCT cur.fcode FROM cur JOIN prev USING(bond_code, pct_nav, market_value_wan)"""))
contam = {r[0] for r in rows}
print("contaminated", len(contam))
pick = {r[0] for r in c.execute("SELECT DISTINCT fcode FROM screen_pick WHERE run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)")}
print("latest picks", len(pick), "overlap", len(contam & pick))
# 权重合计 >120%
w = list(c.execute("""SELECT fcode, SUM(pct_nav) s, COUNT(*) n FROM fund_holding_bond
 WHERE report_period='2026Q3' GROUP BY fcode HAVING s>120"""))
heavy = {r[0] for r in w}
print("sum>120", len(heavy), "overlap with contam", len(heavy & contam), "overlap picks", len(heavy & pick))
# L8R 拦截
dec = list(c.execute("""SELECT fcode, reason_codes_json FROM screen_decision
 WHERE run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)"""))
blocked = [r[0] for r in dec if r[1] and 'risk:' in r[1] and r[1].find('block')>=0]
print("decision rows", len(dec))
targets = sorted((contam & pick) | (contam & heavy))
print("target count", len(targets), targets[:25])
json.dump(targets, open("/tmp/f72_targets.json","w"))

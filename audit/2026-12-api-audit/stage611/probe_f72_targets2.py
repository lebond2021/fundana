
import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
rows = list(c.execute("""SELECT DISTINCT a.code FROM src_zqcc_holding a WHERE a.report_period='2026Q3'
 AND EXISTS (SELECT 1 FROM src_zqcc_holding b WHERE b.code=a.code AND b.report_period<a.report_period
  AND b.bond_code=a.bond_code AND b.pct_nav=a.pct_nav AND b.market_value_wan=a.market_value_wan)"""))
contam = {r[0] for r in rows}
run = c.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
pick = {r[0] for r in c.execute("SELECT DISTINCT fcode FROM screen_pick WHERE run_id=?",(run,))}
heavy = {r[0] for r in c.execute("SELECT fcode FROM fund_holding_bond WHERE report_period='2026Q3' GROUP BY fcode HAVING SUM(pct_nav)>120")}
print("contaminated", len(contam), "picks", len(pick), "overlap", len(contam&pick), "heavy", len(heavy), "heavy&contam", len(heavy&contam))
targets = sorted((contam & pick) | (contam & heavy))
print("targets", len(targets), targets[:20])
json.dump(targets, open("/tmp/f72_targets.json","w"))
print("universe codes", len({r[0] for r in c.execute("SELECT fcode FROM fund_metric_daily WHERE as_of=(SELECT MAX(as_of) FROM fund_metric_daily)")}))

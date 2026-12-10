import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
q = lambda s, *a: c.execute(s, a).fetchall()
out = {}
out['nav_1210'] = q("SELECT COUNT(*), COUNT(DISTINCT fcode) FROM fund_nav_daily WHERE nav_date='2026-12-10'")[0]
out['nav_1209'] = q("SELECT COUNT(*), COUNT(DISTINCT fcode) FROM fund_nav_daily WHERE nav_date='2026-12-09'")[0]
out['universe'] = q("SELECT COUNT(*) FROM fund WHERE fund_status='active'")[0][0]
out['mdaily_end'] = q("SELECT COUNT(*), SUM(end_date IS NOT NULL), SUM(start_date IS NOT NULL), MIN(end_date), MAX(end_date) FROM fund_metric_daily")[0]
out['metric_end'] = q("SELECT COUNT(*), MIN(end_date), MAX(end_date) FROM fund_metric WHERE period_days=365")[0]
out['run_cols'] = [r[1] for r in q("PRAGMA table_info(run)")]
out['last_runs'] = q("SELECT * FROM run ORDER BY started_at DESC LIMIT 3")
out['pub'] = q("SELECT generation, publication_id, nav_as_of FROM publication ORDER BY generation DESC LIMIT 2")
print(json.dumps(out, ensure_ascii=False, default=str, indent=1)[:4000])
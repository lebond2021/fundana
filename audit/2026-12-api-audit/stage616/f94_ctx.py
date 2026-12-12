# F-94：除息日错位/缺净值日、run 归属、候选池来源（只读）
import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
def rows(sql, a=()):
    return [dict(r) for r in conn.execute(sql, a)]
out = {}
out['nav_007616'] = rows("SELECT nav_date, unit_nav, acc_nav, growth_pct, nav_source FROM fund_nav_daily WHERE fcode='007616' AND nav_date BETWEEN '2026-11-10' AND '2026-11-20' ORDER BY nav_date")
out['nav_021430'] = rows("SELECT nav_date, unit_nav, acc_nav, growth_pct, nav_source FROM fund_nav_daily WHERE fcode='021430' AND nav_date BETWEEN '2026-11-10' AND '2026-11-20' ORDER BY nav_date")
out['nav_gap_queue_15'] = rows("SELECT * FROM nav_gap_queue WHERE fcode IN ('007616','021430','000402','015771') ORDER BY rowid DESC LIMIT 20")
out['runs_1212'] = rows("SELECT run_id, mode, started_at, finished_at, status, notes FROM run WHERE started_at LIKE '2026-12-12%' ORDER BY started_at")
out['run_stage_1212'] = rows("SELECT * FROM run_stage WHERE run_id IN (SELECT run_id FROM run WHERE started_at LIKE '2026-12-12T13%')")
codes = [r[0] for r in conn.execute("SELECT fcode FROM corporate_action_gap")]
ph = ','.join('?'*len(codes))
out['metric_basis_365'] = rows("SELECT return_basis, COUNT(*) n FROM fund_metric WHERE fcode IN (%s) AND period_days=365 GROUP BY 1" % ph, codes)
out['screen_pick_latest'] = rows("SELECT p.fcode, p.board, p.rank, r.run_id, r.created_at FROM screen_pick p JOIN screen_run r ON r.run_id=p.run_id WHERE p.fcode IN (%s) AND r.run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)" % ph, codes)
out['screen_run_latest'] = rows("SELECT run_id, created_at FROM screen_run ORDER BY created_at DESC LIMIT 2")
out['nav_rows_in_window'] = rows("SELECT fcode, COUNT(*) n, MIN(nav_date) a, MAX(nav_date) b FROM fund_nav_daily WHERE fcode IN (%s) AND nav_date BETWEEN '2026-11-13' AND '2026-11-19' GROUP BY 1" % ph, codes)
print(json.dumps(out, ensure_ascii=False, default=str)[:14000])

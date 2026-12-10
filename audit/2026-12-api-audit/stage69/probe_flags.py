import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
out = {}
out['c213907'] = [dict(r) for r in c.execute("select * from fund_metric_comparability where fcode='213907'")]
out['flags_hist'] = [dict(r) for r in c.execute("select as_of, flags_json, count(*) n from fund_metric_comparability where period_days=365 group by as_of, flags_json order by as_of desc limit 8")]
run = c.execute("select run_id from publication order by generation desc limit 1").fetchone()[0]
out['run'] = run
out['dec'] = [dict(r) for r in c.execute("select fcode, layer_reached, passed, reason_codes_json from screen_decision where run_id=? and fcode in ('213907')",(run,))]
out['pick'] = [dict(r) for r in c.execute("select board, rank, fcode from screen_pick where run_id=? and fcode='213907'",(run,))]
out['pick_counts'] = [dict(r) for r in c.execute("select board, count(*) n from screen_pick where run_id=? group by board",(run,))]
print(json.dumps(out, ensure_ascii=False, default=str)[:5000])

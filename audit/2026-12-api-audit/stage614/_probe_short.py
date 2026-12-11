
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
rid=cur.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
print("run",rid)
print("decisions",cur.execute("SELECT COUNT(*) FROM screen_decision WHERE run_id=?",(rid,)).fetchone()[0])
print("by_style",[dict(r) for r in cur.execute("SELECT style_code,COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY style_code ORDER BY n DESC",(rid,))][:12])
rows=[dict(r) for r in cur.execute("""SELECT d.fcode,d.passed,d.layer_reached,d.scores_json,m.sortino,m.raw_sortino,m.sortino_cap_hit,m.annual_dec,m.n_obs,m.flat_ratio_pct
FROM screen_decision d LEFT JOIN fund_metric m ON m.fcode=d.fcode AND m.period_days=365 AND m.formula_contract='fundana-risk-2026.12.1'
WHERE d.run_id=? AND d.style_code='bond_short'""",(rid,))]
print("bond_short",len(rows))
have=[r for r in rows if r["sortino"] is not None]
print("have_sortino",len(have),"cap_hit",sum(1 for r in have if r["sortino_cap_hit"]),"rate",round(sum(1 for r in have if r["sortino_cap_hit"])/len(have),4))
print("distinct_sortino",len({round(r["sortino"],6) for r in have}))
print("at_10",sum(1 for r in have if abs(r["sortino"]-10.0)<1e-9))
print("raw_distinct",len({round(r["raw_sortino"],6) for r in have if r["raw_sortino"] is not None}))
print("contracts",[dict(r) for r in cur.execute("SELECT formula_contract,COUNT(*) n FROM fund_metric WHERE period_days=365 GROUP BY formula_contract")])
print("scores_keys",list(json.loads(have[0]["scores_json"]).keys()) if have else None)
print("sample_scores",json.dumps(json.loads(have[0]["scores_json"]),ensure_ascii=True)[:600] if have else None)


import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
rid=cur.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
rows=[dict(r) for r in cur.execute("""SELECT d.fcode,d.scores_json,m.sortino,m.raw_sortino,m.sortino_cap_hit
FROM screen_decision d JOIN fund_metric m ON m.fcode=d.fcode AND m.period_days=365 AND m.formula_contract='fundana-risk-2026.12.1'
WHERE d.run_id=? AND d.style_code='bond_short'""",(rid,))]
sc=[r for r in rows if json.loads(r["scores_json"] or "{}").get("composite") is not None]
print("scored",len(sc))
print("sortino==10",sum(1 for r in sc if abs(r["sortino"]-10.0)<1e-9))
print("raw>=10",sum(1 for r in sc if r["raw_sortino"] is not None and r["raw_sortino"]>=10))
print("cap_hit_flag",sum(1 for r in sc if r["sortino_cap_hit"]))
print("raw>=10 but flag0",sum(1 for r in sc if r["raw_sortino"] is not None and r["raw_sortino"]>=10 and not r["sortino_cap_hit"]))
print("raw max",max(r["raw_sortino"] for r in sc if r["raw_sortino"] is not None))
print("sortino null among scored",sum(1 for r in sc if r["sortino"] is None))

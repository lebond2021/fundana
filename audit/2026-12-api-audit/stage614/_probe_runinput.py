
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
rid=cur.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
print("latest_run",rid)
rows=[dict(r) for r in cur.execute("""SELECT i.fcode,i.recurring_fee_pct,i.max_sub_fee_pct,p.recurring_fee_pct pr,i.fee_source
FROM screen_run_input i LEFT JOIN fund_profile p ON p.fcode=i.fcode WHERE i.run_id=?""",(rid,))]
print("rows",len(rows))
n_sub0=sum(1 for r in rows if r["max_sub_fee_pct"]==0)
n_profnull_sub0=sum(1 for r in rows if r["max_sub_fee_pct"]==0 and (r["pr"] is None))
print("sub_zero",n_sub0,"profile_null_and_sub0",n_profnull_sub0)
print("rec_null",sum(1 for r in rows if r["recurring_fee_pct"] is None))
print("sample",[(r["fcode"],r["max_sub_fee_pct"],r["pr"]) for r in rows if r["max_sub_fee_pct"]==0 and r["pr"] is None][:10])

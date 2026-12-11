
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
red_t={r[0] for r in cur.execute("SELECT DISTINCT fcode FROM fund_fee_tier WHERE kind='redemption'")}
red_s={r[0] for r in cur.execute("SELECT DISTINCT fcode FROM fund_fee_schedule WHERE kind='redemption'")}
allf={r[0] for r in cur.execute("SELECT fcode FROM fund")}
print("tier_red",len(red_t),"sched_red",len(red_s),"union",len(red_t|red_s),"inter",len(red_t&red_s))
print("sched_only_red",len(red_s-red_t),"tier_only_red",len(red_t-red_s))
print("all_no_red_union",len(allf-(red_t|red_s)))
print("sample sched_only",list(red_s-red_t)[:8])
print("sched kinds",[dict(r) for r in cur.execute("SELECT kind,COUNT(*) n FROM fund_fee_schedule GROUP BY kind")])
print("tier kinds",[dict(r) for r in cur.execute("SELECT kind,COUNT(*) n FROM fund_fee_tier GROUP BY kind")])

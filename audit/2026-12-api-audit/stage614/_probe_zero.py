
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
out={}
funds={r[0] for r in cur.execute("SELECT fcode FROM fund")}
for t in ("fund_fee_meta","fund_fee_tier","fund_fee_schedule"):
    s={r[0] for r in cur.execute("SELECT DISTINCT fcode FROM %s"%t)}
    out[t]={"distinct":len(s),"orphan_not_in_fund":len(s-funds),"missing_in_table":len(funds-s)}
out["orphan_sample"]=sorted({r[0] for r in cur.execute("SELECT DISTINCT fcode FROM fund_fee_tier")}-funds)[:10]
out["tier_rate_null_rows"]=cur.execute("SELECT COUNT(*) FROM fund_fee_tier WHERE kind='redemption' AND rate_pct IS NULL").fetchone()[0]
out["tier_rate_null_funds"]=cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier WHERE kind='redemption' AND rate_pct IS NULL").fetchone()[0]
out["purchase_rate_null_rows"]=cur.execute("SELECT COUNT(*) FROM fund_fee_tier WHERE kind='purchase' AND rate_pct IS NULL").fetchone()[0]
# chosen tier at 365 with null rate
def chosen(tiers,h):
    best=None
    for lo,hi,rate in tiers:
        if lo is None and hi is None: continue
        lo_f=float(lo or 0); hi_f=float(hi) if hi is not None else float("inf")
        if lo_f<=h<=hi_f:
            if best is None or lo_f>=best[0]: best=(lo_f,rate)
    return best
red={}
for r in cur.execute("SELECT fcode,days_lo,days_hi,rate_pct FROM fund_fee_tier WHERE kind='redemption'"):
    red.setdefault(r["fcode"],[]).append((r["days_lo"],r["days_hi"],r["rate_pct"]))
sel_null=[f for f,ts in red.items() if (chosen(ts,365) is not None and chosen(ts,365)[1] is None)]
out["chosen_365_rate_null_funds"]=len(sel_null); out["chosen_365_rate_null_sample"]=sel_null[:10]
# how many funds have no meta at all but recurring fee present
meta={r[0] for r in cur.execute("SELECT fcode FROM fund_fee_meta")}
rec={r[0] for r in cur.execute("SELECT fcode FROM fund_profile WHERE recurring_fee_pct IS NOT NULL")}
out["rec_without_meta"]=len(rec-meta)
print(json.dumps(out,ensure_ascii=True,indent=1))

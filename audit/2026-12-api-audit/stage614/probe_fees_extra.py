
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cur = conn.cursor()
HORIZONS=(30,90,180,365,1095,1825)
def resolvable(tiers,h):
    best=None
    for lo,hi,rate in tiers:
        if rate is None: continue
        if lo is None and hi is None: continue
        lo_f=float(lo or 0); hi_f=float(hi) if hi is not None else float("inf")
        if lo_f<=h<=hi_f:
            if best is None or lo_f>=best[0]: best=(lo_f,float(rate))
    return None if best is None else best[1]
red={}
for r in cur.execute("SELECT fcode,days_lo,days_hi,rate_pct FROM fund_fee_tier WHERE kind='redemption'"):
    red.setdefault(r["fcode"],[]).append((r["days_lo"],r["days_hi"],r["rate_pct"]))
prof={r["fcode"]:dict(r) for r in cur.execute("SELECT * FROM fund_profile")}
meta={r["fcode"]:dict(r) for r in cur.execute("SELECT * FROM fund_fee_meta")}
allf=[r[0] for r in cur.execute("SELECT fcode FROM fund")]
rec=[f for f in allf if prof.get(f,{}).get("recurring_fee_pct") is not None]
out={}
# funds resolvable at 90..1825 but not 30
ok5=[f for f in rec if all(resolvable(red.get(f,[]),h) is not None for h in (90,180,365,1095,1825))]
ok6=[f for f in rec if all(resolvable(red.get(f,[]),h) is not None for h in HORIZONS)]
out["ok5"]=len(ok5); out["ok6"]=len(ok6)
out["ok5_not_30"]=[(f, red.get(f)) for f in ok5 if f not in set(ok6)]
# candidate definitions of 857
pur={}
for r in cur.execute("SELECT fcode FROM fund_fee_tier WHERE kind='purchase'"):
    pur.setdefault(r["fcode"],0); pur[r["fcode"]]+=1
tier_funds=set(red)|set(pur)
out["candidates"]={
 "all_fund_no_red":len(allf)-len(red),
 "meta_no_red":len(meta)-len([f for f in meta if f in red]),
 "rec_no_red":len(rec)-len([f for f in rec if f in red]),
 "no_tier_rows_at_all":len([f for f in allf if f not in tier_funds]),
 "meta_no_tier_rows":len([f for f in meta if f not in tier_funds]),
 "all_fund_no_purchase":len(allf)-len(pur),
 "rec_no_purchase":len(rec)-len([f for f in rec if f in pur]),
 "red_rows_all_rate_null":cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier WHERE kind='redemption' AND rate_pct IS NULL").fetchone()[0],
}
# 857 candidates related to schedule table
sched={r[0] for r in cur.execute("SELECT DISTINCT fcode FROM fund_fee_schedule")}
out["candidates"]["all_fund_no_schedule"]=len([f for f in allf if f not in sched])
out["candidates"]["all_fund_no_sched_red"]=len([f for f in allf if f not in sched and f not in red])
# redemption meta vs tier at 365
mm=[]
for f,m in meta.items():
    t=resolvable(red.get(f,[]),365)
    mv=m.get("redemption_1y_pct")
    if t is None and mv is None: continue
    if t is None or mv is None or abs(float(t)-float(mv))>1e-9:
        mm.append((f,mv,t))
out["meta_vs_tier_365"]={"mismatch":len(mm),"sample":mm[:10],
   "both_null":sum(1 for f,m in meta.items() if m.get("redemption_1y_pct") is None and resolvable(red.get(f,[]),365) is None)}
# screen_run_input fee_source
rows=[dict(r) for r in cur.execute("SELECT fee_source, COUNT(*) n, SUM(CASE WHEN recurring_fee_pct IS NULL THEN 1 ELSE 0 END) rec_null, SUM(CASE WHEN max_sub_fee_pct IS NULL THEN 1 ELSE 0 END) sub_null, SUM(CASE WHEN max_sub_fee_pct=0 THEN 1 ELSE 0 END) sub_zero, SUM(CASE WHEN recurring_fee_pct=0 THEN 1 ELSE 0 END) rec_zero FROM screen_run_input GROUP BY fee_source ORDER BY n DESC")]
out["screen_run_input_fee_source"]=rows
out["screen_run_input_runs"]=cur.execute("SELECT COUNT(DISTINCT run_id) FROM screen_run_input").fetchone()[0]
# profile max_sub vs tier max purchase rate
mis=[]
for f in rec:
    mx=None
    for r in cur.execute("SELECT rate_pct FROM fund_fee_tier WHERE fcode=? AND kind='purchase'",(f,)):
        if r[0] is not None: mx=max(mx,float(r[0])) if mx is not None else float(r[0])
    p=prof[f].get("max_sub_fee_pct")
    if mx is None and p is None: continue
    if mx is None or p is None or abs(mx-float(p))>1e-9:
        mis.append((f,p,mx))
out["profile_vs_tier_max_purchase"]={"mismatch":len(mis),"profile_null_tier_has":sum(1 for x in mis if x[1] is None),
  "profile_zero_tier_positive":sum(1 for x in mis if x[1] is not None and float(x[1])==0 and x[2]),"sample":mis[:8]}
print(json.dumps(out,ensure_ascii=True,indent=1))

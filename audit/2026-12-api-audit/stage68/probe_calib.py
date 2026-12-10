import sqlite3, json, sys
from datetime import date, timedelta
sys.path.insert(0, "/app")
from fundana import navcadence, universe
from fundana.config import load_config
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
DAYS = ["2026-12-01","2026-12-02","2026-12-03","2026-12-04","2026-12-07","2026-12-08","2026-12-09"]
start = "2026-05-01"
hist={}
for f,d in conn.execute("SELECT fcode, nav_date FROM fund_nav_daily WHERE nav_date>=? ORDER BY fcode, nav_date",(start,)):
    hist.setdefault(f, []).append(d)
cov={}
for f,d in conn.execute("SELECT fcode, nav_date FROM fund_nav_daily WHERE nav_date>=? AND unit_nav IS NOT NULL",(start,)):
    cov.setdefault(d, set()).add(f)
meta={r["fcode"]: r for r in conn.execute("SELECT fcode, estab_date, first_seen_date, fund_status FROM fund")}
res=[]
for D in DAYS:
    asof = date.fromisoformat(D)
    lo = (asof - timedelta(days=180)).isoformat()
    on = cov.get(D, set())
    buckets={"daily":0,"weekly":0,"irregular":0,"unknown_schedule":0,"lifecycle_pending":0,"no_series":0}
    exp_den=exp_hit=0; due_den=due_hit=0; exact=0
    for f, m in meta.items():
        s=[d for d in hist.get(f,[]) if d<=D]
        w=[d for d in s if d>=lo]
        info = navcadence.classify(w, D, active=(m["fund_status"]=="active"), estab=m["estab_date"], first_seen=m["first_seen_date"])
        cls=info["schedule_class"]
        has = f in on
        if has: exact+=1
        if not w:
            buckets["no_series"]+=1
        else:
            buckets[cls]=buckets.get(cls,0)+1
        if navcadence.expected_on(cls, D, info.get("cadence_weekday")):
            exp_den+=1; exp_hit+= 1 if has else 0
        # extended due
        if cls in ("daily","weekly"):
            due = navcadence.expected_on(cls, D, info.get("cadence_weekday"))
        elif cls=="irregular":
            due=True
        elif cls=="unknown_schedule":
            due=True
        elif cls=="lifecycle_pending":
            due=False
        else:
            due=False
        if due:
            due_den+=1; due_hit+= 1 if has else 0
    res.append({"date":D,"active":len(meta),"buckets":buckets,
                "exp":{"num":exp_hit,"den":exp_den,"pct":round(100*exp_hit/max(1,exp_den),2)},
                "due_ext":{"num":due_hit,"den":due_den,"pct":round(100*due_hit/max(1,due_den),2)}})
print(json.dumps(res, ensure_ascii=False, indent=1))

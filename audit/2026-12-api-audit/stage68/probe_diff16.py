import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import universe, navcadence
from fundana.config import load_config
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
D = "2026-12-09"
pools = universe.build_pools(conn, cfg, D)
inc = set(pools["included"])
active = {r[0] for r in conn.execute("SELECT fcode FROM fund WHERE fund_status='active'")}
extra = sorted(inc - active)
out=[]
for f in extra:
    r = conn.execute("SELECT fcode,name,fund_status,estab_date,first_seen_date,type_group FROM fund WHERE fcode=?", (f,)).fetchone()
    last = conn.execute("SELECT MAX(nav_date), MIN(nav_date) FROM fund_nav_daily WHERE fcode=?", (f,)).fetchone()
    m = next((x for x in pools["members"] if x["fcode"]==f), None)
    out.append({"fcode": f, "name": r["name"], "fund_status": r["fund_status"], "estab": r["estab_date"],
                "first_nav": last[1], "last_nav": last[0], "pool": m["pool"], "reason": m["reason"],
                "nav_on_1209": m["nav_on_date"]})
print(json.dumps(out, ensure_ascii=False, indent=1))
print("fund_status distribution:", [(r[0], r[1]) for r in conn.execute("SELECT fund_status, COUNT(*) FROM fund GROUP BY 1")])
# reproduce 8754 classification
series={}
for f,d in conn.execute("SELECT fcode, nav_date FROM fund_nav_daily WHERE nav_date>='2026-06-01' ORDER BY fcode, nav_date"):
    series.setdefault(f, []).append(d)
meta={r["fcode"]: r for r in conn.execute("SELECT fcode, estab_date, first_seen_date, fund_status FROM fund")}
cnt={}
for f in active:
    s = series.get(f) or []
    if not s:
        cnt["no_series"]=cnt.get("no_series",0)+1; continue
    m=meta[f]
    info=navcadence.classify(s, D, active=(m["fund_status"]=="active"), estab=m["estab_date"], first_seen=m["first_seen_date"])
    c=info["schedule_class"]; cnt[c]=cnt.get(c,0)+1
print("repro classify on active pool:", cnt, "total", sum(cnt.values()))

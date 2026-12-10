import sqlite3, json, sys
from datetime import date, timedelta
sys.path.insert(0, "/app")
from fundana import navcadence
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
D="2026-12-09"; asof=date.fromisoformat(D); lo=(asof-timedelta(days=180)).isoformat()
meta={r["fcode"]: r for r in conn.execute("SELECT fcode, estab_date, first_seen_date, fund_status FROM fund")}
print("meta n=",len(meta), "status:", {s:sum(1 for m in meta.values() if m["fund_status"]==s) for s in {m["fund_status"] for m in meta.values()}})
hist={}
for f,d in conn.execute("SELECT fcode, nav_date FROM fund_nav_daily WHERE nav_date>=? AND nav_date<=?",(lo,D)):
    hist.setdefault(f,[]).append(d)
combo={}; reasons={}
for f,m in meta.items():
    s=sorted(hist.get(f) or [])
    info=navcadence.classify(s, D, active=(m["fund_status"]=="active"), estab=m["estab_date"], first_seen=m["first_seen_date"])
    k=(m["fund_status"] or "NULL", info["schedule_class"])
    combo[k]=combo.get(k,0)+1
    reasons[(info["schedule_class"], info.get("reason"))]=reasons.get((info["schedule_class"], info.get("reason")),0)+1
print(json.dumps({"%s|%s"%k:v for k,v in sorted(combo.items())}, ensure_ascii=False, indent=0))
print(json.dumps({"%s|%s"%k:v for k,v in sorted(reasons.items())}, ensure_ascii=False, indent=0))

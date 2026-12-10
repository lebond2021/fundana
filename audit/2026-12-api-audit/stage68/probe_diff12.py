import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import universe, navcadence
from fundana.config import load_config
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
D = "2026-12-09"
active = [r[0] for r in conn.execute("SELECT fcode FROM fund WHERE fund_status='active'")]
print("active n=", len(active), "distinct=", len(set(active)))
pools = universe.build_pools(conn, cfg, D)
inc = set(pools["included"])
print("included n=", len(inc))
A = set(active)
print("active-included:", len(A-inc), "included-active:", len(inc-A))
diff = sorted(A - inc)
info = {m["fcode"]: m for m in pools["members"]}
hist = {}
for f, d in conn.execute("SELECT fcode, nav_date FROM fund_nav_daily ORDER BY fcode, nav_date"):
    hist.setdefault(f, []).append(d)
def row(f):
    r = conn.execute("SELECT fcode,name,fund_status,estab_date,first_seen_date,type_group FROM fund WHERE fcode=?", (f,)).fetchone()
    m = info.get(f)
    on = conn.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=? AND nav_date=? AND unit_nav IS NOT NULL", (f, D)).fetchone()[0]
    s = hist.get(f) or []
    cl = navcadence.classify(s, D, active=(r["fund_status"]=="active"), estab=r["estab_date"], first_seen=r["first_seen_date"]) if s else {"schedule_class":"no_series","reason":"no nav rows"}
    return {"fcode": f, "name": r["name"], "fund_status": r["fund_status"], "estab": r["estab_date"],
            "first_nav": s[0] if s else None, "last_nav": s[-1] if s else None, "n_nav": len(s),
            "nav_on_1209": bool(on), "pool_reason": (m or {}).get("reason"), "pool": (m or {}).get("pool"),
            "included": (m or {}).get("included"), "class": cl.get("schedule_class"), "class_reason": cl.get("reason"),
            "cadence_wd": cl.get("cadence_weekday")}
print(json.dumps([row(f) for f in diff], ensure_ascii=False, indent=1))

import sqlite3
con = sqlite3.connect("/app/var/db/fundana.db")
con.row_factory = sqlite3.Row
print("== recent runs ==")
for r in con.execute("select run_id, mode, started_at, finished_at, status, notes, abandon_reason from run order by started_at desc limit 12"):
    d = dict(r)
    print("  %-32s %-8s %-20s %-8s %s %s" % (d["run_id"], d["mode"], d["started_at"], d["status"], (d["notes"] or "")[:60], (d["abandon_reason"] or "")[:40]))
print("\n== today's screen run ==")
r = con.execute("select * from screen_run where run_id like '20261208%'").fetchone()
d = dict(r)
for k in ("run_id","business_date","nav_as_of","metric_as_of","universe_count","base_pass_count","formal_count","locked_count","status"):
    print("  %s = %s" % (k, d.get(k)))
print("  freshness_json =", (d.get("freshness_json") or "")[:800])
print("\n== run_stage cols ==", [c[1] for c in con.execute("PRAGMA table_info(run_stage)")])
for r in con.execute("select * from run_stage where run_id like '20261208%' order by rowid"):
    d = dict(r)
    print("  ", {k: (str(d[k])[:100] if d[k] is not None else None) for k in d})

import sqlite3, json
con = sqlite3.connect("/app/var/db/fundana.db")
con.row_factory = sqlite3.Row
print("== run table cols ==", [c[1] for c in con.execute("PRAGMA table_info(run)")])
print("== recent runs ==")
for r in con.execute("select * from run order by created_at desc limit 10"):
    d = dict(r)
    print("  ", {k: d.get(k) for k in ("run_id","kind","status","created_at","business_date","exit_code","elapsed_s") if k in d})
print("\n== today's screen run freshness ==")
r = con.execute("select * from screen_run where run_id like '20261208%'").fetchone()
if r:
    d = dict(r)
    for k in ("run_id","business_date","nav_as_of","metric_as_of","universe_count","base_pass_count","formal_count","locked_count","status","freshness_json"):
        print("  %s = %s" % (k, str(d.get(k))[:600]))
print("\n== run_stage for today ==")
for r in con.execute("select * from run_stage where run_id like '20261208%' order by rowid"):
    d = dict(r)
    print("  ", {k: (str(d.get(k))[:120] if d.get(k) is not None else None) for k in d})

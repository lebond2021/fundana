import json
import sqlite3
import sys

c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
c.row_factory = sqlite3.Row
rid = sys.argv[2] if len(sys.argv) > 2 else None
row = c.execute("SELECT run_id, business_date, nav_as_of, coverage_pct, pools_json,"
                " screening_size, monitor_size, unknown_lifecycle FROM run_context_v2"
                " ORDER BY created_at DESC LIMIT 1").fetchone()
pools = json.loads(row["pools_json"] or "{}")
print(json.dumps({"run_id": row["run_id"], "business_date": row["business_date"],
                  "nav_as_of": row["nav_as_of"], "coverage_pct": row["coverage_pct"],
                  "screening_size": row["screening_size"],
                  "monitor_size": row["monitor_size"],
                  "coverage_policy": pools.get("coverage_policy")},
                 ensure_ascii=False, indent=2)[:4000])

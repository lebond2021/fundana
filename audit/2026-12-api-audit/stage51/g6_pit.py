
import sqlite3, json, sys
c = sqlite3.connect("file:%s?mode=ro" % sys.argv[1], uri=True)
c.row_factory = sqlite3.Row
def q(s, *a):
    try: return [dict(r) for r in c.execute(s, a)]
    except Exception as e: return {"ERR": str(e)}
cols = [r[1] for r in c.execute("PRAGMA table_info(fund_metric_snapshot)")]
out = {"cols": cols,
       "as_of_dist": q("SELECT as_of, COUNT(*) n, COUNT(DISTINCT fcode) f FROM fund_metric_snapshot GROUP BY as_of ORDER BY as_of DESC LIMIT 8"),
       "daily_as_of": q("SELECT as_of, COUNT(*) n FROM fund_metric_daily GROUP BY as_of ORDER BY as_of DESC LIMIT 6")}
print("P2_JSON " + json.dumps(out, ensure_ascii=False, default=str))

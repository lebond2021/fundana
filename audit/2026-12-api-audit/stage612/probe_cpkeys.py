
import json,sqlite3
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
r=c.execute("SELECT pools_json FROM run_context_v2 WHERE context_id='fa94fec445ca93e832e239f00a77bf48'").fetchone()
p=json.loads(r[0])
cp=p["coverage_policy"]
print("cp keys:",list(cp.keys()))
for k,v in cp.items():
    if isinstance(v,(dict,list)):
        print(k,"=",json.dumps(v,ensure_ascii=False)[:300])
    else:
        print(k,"=",v)
print("sd keys:",list(p["should_disclose"].keys()))


import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()

run = "20261209T073753-screen-a6bbca"
rows = q("SELECT fcode, layer_reached, passed, reason_codes_json, style_code, thresholds_json, scores_json FROM screen_decision WHERE run_id=?", (run,))
c = Counter(); c2 = Counter()
for r in rows:
    try: rs = json.loads(r["reason_codes_json"] or "[]")
    except Exception: rs = []
    for x in rs:
        c[str(x).split(":")[0]] += 1
        c2[str(x)] += 1
print("== reason code family ==")
for k,v in c.most_common(30): print("%5d  %s" % (v,k))
print("== full ==")
for k,v in c2.most_common(25): print("%5d  %s" % (v,k))

print("== L6C only: which fixed check fails most ==")
c3 = Counter()
for r in rows:
    if r["layer_reached"] != "L6C": continue
    try: rs = json.loads(r["reason_codes_json"] or "[]")
    except Exception: rs = []
    for x in rs: c3[str(x).split(":")[0]] += 1
for k,v in c3.most_common(20): print("%5d  %s" % (v,k))

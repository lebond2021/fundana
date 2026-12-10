
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"
rows = q("SELECT fcode, layer_reached, style_code, scores_json FROM screen_decision WHERE run_id=?", (run,))
print("style_code distinct:", sorted({(r["style_code"] or "") for r in rows}))
print("== style x layer (excluding L1..L5.5) ==")
c = Counter()
for r in rows:
    if r["layer_reached"] in ("L6C","L6E","L7","L8","L8R","L9"):
        c[(r["style_code"], r["layer_reached"])] += 1
for k,v in sorted(c.items(), key=lambda x:-x[1]): print(k, v)
tot = Counter()
for r in rows:
    if r["layer_reached"] in ("L6C","L6E","L7","L8","L8R","L9"): tot[r["style_code"]] += 1
print("totals by style:", dict(tot), "sum", sum(tot.values()))

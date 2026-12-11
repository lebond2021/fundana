
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
out = {}
for t in ("screen_pick","src_rank_row","publication_assessment","fund_holding_bond","fund_holding_policy","screening_tracker"):
    out[t] = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % t)]
print(json.dumps(out, ensure_ascii=False))

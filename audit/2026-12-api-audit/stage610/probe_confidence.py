
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory = sqlite3.Row
def q(s,*a): return c.execute(s,a).fetchall()
run = q("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1")[0][0]
print("latest run", run)
for r in q("SELECT confidence, COUNT(*) n, MIN(layer_reached) mn, MAX(layer_reached) mx FROM screen_decision WHERE run_id=? GROUP BY 1 ORDER BY 2 DESC LIMIT 10", run):
    print(dict(r))
print("== layers ==")
for r in q("SELECT layer_reached, COUNT(*) n, SUM(CASE WHEN confidence IS NULL THEN 1 ELSE 0 END) nulls FROM screen_decision WHERE run_id=? GROUP BY 1 ORDER BY 1", run):
    print(dict(r))
print("== sample confidence_detail ==")
row = q("SELECT fcode, confidence, confidence_detail_json FROM screen_decision WHERE run_id=? AND confidence IS NOT NULL LIMIT 1", run)
print(dict(row[0]) if row else None)

import sqlite3, json
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
bid="daily-b03e4513f241c4ae"
def pick(where, n):
    q = ("SELECT fcode, field, date_a, value_a, source_b, date_b, value_b, status, date_class"
         " FROM nav_cross_check WHERE batch_id=? AND field='unit_nav' AND " + where +
         " ORDER BY fcode LIMIT ?")
    return [dict(r) for r in c.execute(q, (bid, n))]
out = {"batch_id": bid,
       "pass": pick("status='pass'", 20),
       "date_shift": pick("status='date_shift'", 20),
       "undetermined": pick("status='undetermined'", 8),
       "missing": pick("status='missing'", 6)}
print(json.dumps(out, ensure_ascii=False))

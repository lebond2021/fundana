
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
tabs=[r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '%holding%'")]
print("tables",tabs)
for t in tabs:
    print(t, [c[1] for c in cur.execute("PRAGMA table_info(%s)"%t)], cur.execute("SELECT COUNT(*) FROM %s"%t).fetchone()[0])
print("periods",[dict(r) for r in cur.execute("SELECT period,COUNT(*) n,COUNT(DISTINCT fcode) f FROM fund_holding GROUP BY period ORDER BY period DESC LIMIT 6")])

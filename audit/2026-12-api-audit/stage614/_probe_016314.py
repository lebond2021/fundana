
import sqlite3, json, os
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
for f in ("016314","016315","020351","008659","010502"):
    r=cur.execute("SELECT MAX(nav_date),COUNT(*) FROM fund_nav_daily WHERE fcode=?",(f,)).fetchone()
    lc=cur.execute("SELECT * FROM fund_lifecycle WHERE fcode=?",(f,)).fetchone() if cur.execute("SELECT name FROM sqlite_master WHERE name='fund_lifecycle'").fetchone() else None
    print(f,"last_nav",r[0],r[1],"lifecycle",dict(lc) if lc else None)
print("tables raw",[r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%raw%' OR name LIKE '%blob%')")])
print("src row sample",dict(cur.execute("SELECT * FROM src_zqcc_holding WHERE code='016314' AND report_period='2026Q3'").fetchone()))
print("raw dir", os.listdir("/app/var")[:20])

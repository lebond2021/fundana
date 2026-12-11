
import sqlite3, gzip, json, re
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
for f in ("016314","008659","010502","020351"):
    shas=[r[0] for r in cur.execute("SELECT DISTINCT raw_sha256 FROM fund_holding_bond WHERE fcode=? AND report_period='2026Q3'",(f,))]
    for sha in shas[:1]:
        r=cur.execute("SELECT bytes_gz,url,content_type,raw_size FROM raw_object WHERE sha256=?",(sha,)).fetchone()
        if not r: print(f,"no raw"); continue
        try:
            html=gzip.decompress(r["bytes_gz"]).decode("utf-8","replace")
        except Exception as e:
            html="ERR "+str(e)
        print("=== ",f,r["url"],r["content_type"],r["raw_size"])
        print(html[:1600].replace("\n"," "))
        print()

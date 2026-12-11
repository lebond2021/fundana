
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
print([c[1] for c in cur.execute("PRAGMA table_info(raw_object)")])
r=cur.execute("SELECT * FROM raw_object WHERE sha256=?",("2de42b86a4457a316e3d1067daa785c4f1c9086522f3befadd25578edd1ffcbd",)).fetchone()
if r:
    d=dict(r); 
    for k,v in d.items():
        print(k, type(v), (len(v) if hasattr(v,'__len__') else v))
else:
    print("no raw object")

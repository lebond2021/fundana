import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
for r in c.execute("select name, sql from sqlite_master where type='table' and name like '%assessment%'"):
    print(r["name"]); print(r["sql"])
print("rows", c.execute("select count(*) from publication_assessment").fetchone()[0])
print([d[1] for d in c.execute("PRAGMA table_info(publication_assessment)")])
print("run_context_v2 cols", [d[1] for d in c.execute("PRAGMA table_info(run_context_v2)")])
print("publication cols", [d[1] for d in c.execute("PRAGMA table_info(publication)")])

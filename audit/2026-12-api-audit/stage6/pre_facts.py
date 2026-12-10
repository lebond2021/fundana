import sqlite3,sys
p=sys.argv[1]
c=sqlite3.connect(p); c.row_factory=sqlite3.Row
print("schema", c.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0] if c.execute("SELECT name FROM sqlite_master WHERE name='schema_migration'").fetchone() else "none")
print("tables", c.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0])
print("gen", c.execute("SELECT MAX(generation) FROM publication").fetchone()[0])
print("pub", c.execute("SELECT publication_id,run_id,nav_as_of,status FROM publication ORDER BY generation DESC LIMIT 1").fetchone()[:])
for t in ("fund","fund_nav_daily","screen_pick","publication_attempt","raw_object","nav_cross_check"):
    try: print(t, c.execute("SELECT COUNT(*) FROM "+t).fetchone()[0])
    except Exception as e: print(t,"ERR",e)

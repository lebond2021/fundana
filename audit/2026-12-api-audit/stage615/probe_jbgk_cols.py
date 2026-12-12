
import sqlite3
conn=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
print([r[1] for r in conn.execute('PRAGMA table_info(src_jbgk_profile)')])
print(conn.execute('SELECT COUNT(*) FROM src_jbgk_profile').fetchone())
print(conn.execute("SELECT * FROM src_jbgk_profile LIMIT 2").fetchall())

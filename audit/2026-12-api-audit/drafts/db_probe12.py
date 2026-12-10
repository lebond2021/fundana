
import sqlite3, json
c = sqlite3.connect("/app/var/db/fundana.db")
c.row_factory = sqlite3.Row
def cols(t): return [r[1] for r in c.execute("PRAGMA table_info(%s)"%t)]
def q(s,p=()): return [dict(r) for r in c.execute(s,p)]
for t in ("run","screen_run","publication_attempt","publication","nav_cross_check"):
    print(t, cols(t))
print("== recent runs ==")
for r in q("SELECT * FROM run ORDER BY rowid DESC LIMIT 10"): print(r)
print("== screen_run ==")
for r in q("SELECT * FROM screen_run ORDER BY rowid DESC LIMIT 4"): print(r)
print("== attempts ==")
for r in q("SELECT * FROM publication_attempt ORDER BY rowid DESC LIMIT 6"): print(r)


import sqlite3, json
c = sqlite3.connect("/app/var/db/fundana.db")
c.row_factory = sqlite3.Row
cols = [r[1] for r in c.execute("PRAGMA table_info(fund)")]
print("fund cols:", cols)
for r in c.execute("SELECT * FROM fund LIMIT 2"):
    print({k: r[k] for k in r.keys()})
print("--- establish_date availability ---")
for col in ("establish_date","found_date","setup_date","inception_date","list_date","first_seen_date","fund_status","liquidation_date","delist_date"):
    if col in cols:
        n = c.execute(f"SELECT COUNT(*), COUNT({col}) FROM fund").fetchone()
        print(col, "rows/nonnull", tuple(n))
print("--- status ---")
print([tuple(x) for x in c.execute("SELECT fund_status, COUNT(*) FROM fund GROUP BY 1")])
print("--- first_seen vs establish sample ---")
if "establish_date" in cols:
    for r in c.execute("SELECT fcode, establish_date, first_seen_date, fund_status FROM fund ORDER BY first_seen_date DESC LIMIT 8"):
        print(tuple(r))
print("--- tables ---")
print([r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")])

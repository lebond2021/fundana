
import sqlite3
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
print("== tables matching lifecycle/redemption/trade/status")
for r in q("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%lifecycle%' OR name LIKE '%redemption%' OR name LIKE '%trade%' OR name LIKE '%status%' OR name LIKE '%suspend%' OR name LIKE '%open%') ORDER BY name"):
    print("  ", r["name"])
print()
for t in ("fund_lifecycle","pit_redemption","lifecycle_state"):
    try:
        cols = [r["name"] for r in q("PRAGMA table_info(%s)" % t)]
        n = c.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        print("--", t, "rows=%s" % n, cols)
    except Exception as e:
        print("--", t, "ERR", e)

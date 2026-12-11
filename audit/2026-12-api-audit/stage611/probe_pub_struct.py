
import json, sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory=sqlite3.Row
print("publication cols", [r[1] for r in c.execute("PRAGMA table_info(publication)")])
print("pub row", dict(c.execute("SELECT * FROM publication ORDER BY generation DESC LIMIT 1").fetchone()))
print("scope cols", [r[1] for r in c.execute("PRAGMA table_info(universe_scope_v2)")])
print("scope states", [dict(r) for r in c.execute("SELECT lifecycle_state, disclosure_expected, COUNT(*) n FROM universe_scope_v2 GROUP BY 1,2")])

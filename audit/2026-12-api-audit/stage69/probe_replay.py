
import json, sqlite3, sys
sys.path.insert(0, "/app")
sys.stdout.reconfigure(encoding="utf-8")
from fundana.screen import pit
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
out = pit.replay(conn, "20261210T171730-screen-b1afd9", nav_age_limit=10)
keep = {k: out[k] for k in out if k not in ("rows", "details")}
print(json.dumps(keep, ensure_ascii=False)[:2500])

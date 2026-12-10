import json, sqlite3
from fundana import config as config_mod
cfg = config_mod.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
run = conn.execute("SELECT run_id FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()[0]
rows = conn.execute("SELECT confidence, COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY confidence ORDER BY n DESC", (run,)).fetchall()
print(json.dumps({"run_id": run, "confidence_dist": [dict(r) for r in rows][:8],
                  "n_rows": conn.execute("SELECT COUNT(*) FROM screen_decision WHERE run_id=?", (run,)).fetchone()[0]}, ensure_ascii=False, indent=1))


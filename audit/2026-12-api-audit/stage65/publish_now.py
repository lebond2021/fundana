import json, sys
sys.path.insert(0, "/app")
from fundana import config as config_mod, db, publish
cfg = config_mod.load_config("/work/root")
conn = db.connect(cfg)
row = conn.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
run_id = row["run_id"]
built = publish.build(conn, cfg, run_id)
out = publish.commit(cfg, built, run_id, conn, allow_older=True)
print(json.dumps({"run_id": run_id, "generation": out["generation"], "revision": built["revision_path"]}, ensure_ascii=False))

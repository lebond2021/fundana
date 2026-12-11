import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana.config as cfgmod
cfgmod.ROOT = Path("/app")
from fundana import db, guards, lifecycle_state

cfg = cfgmod.load_config()
conn = db.connect(cfg)
guards.ensure_schema(conn)
g = guards.guard_write(conn, kind="lifecycle-sync")
print("guard:", json.dumps(g, ensure_ascii=False) if g else None)
run_id = db.start_run(conn, "lifecycle-sync", cfg.config_hash, cfg.code_version,
                      notes="stage614 5.3: estab backfill from jbgk")
out = lifecycle_state.classify(conn, "2026-12-11")
conn.commit()
db.finish_run(conn, run_id, "success")
summary = {k: v for k, v in out.items() if k != "detail"}
summary["run_id"] = run_id
print(json.dumps(summary, ensure_ascii=False))

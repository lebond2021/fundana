import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana, fundana.config as fcfg
assert fundana.__file__.startswith("/opt/src")
fcfg.ROOT = Path("/app")
from fundana import guards
from fundana import db as db_mod

APPLY = "--apply" in sys.argv
cfg = fcfg.load_config()
conn = db_mod.connect(cfg)
out = {}
try:
    out["reconcile"] = guards.reconcile_ledger(conn, "/backups", apply=APPLY)
    if APPLY:
        out["verify"] = guards.reconcile_ledger(conn, "/backups", apply=True)
        rows = conn.execute("SELECT point_id, created_at, path, total_bytes, schema_version,"
                            " generation, verified, protected, includes_raw, notes"
                            " FROM recovery_point ORDER BY created_at").fetchall()
        out["ledger_after"] = [dict(r) for r in rows]
finally:
    conn.close()
print(json.dumps(out, ensure_ascii=False, indent=2, default=str))

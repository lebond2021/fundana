import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana, fundana.config as fcfg
assert fundana.__file__.startswith("/opt/src"), fundana.__file__
fcfg.ROOT = Path("/app")
from fundana import guards
from fundana import db as db_mod

cfg = fcfg.load_config()
conn = db_mod.connect(cfg)
try:
    res = guards.reconcile_ledger(conn, "/backups", apply=False)
    print(json.dumps(res, ensure_ascii=False, indent=2, default=str))
finally:
    conn.close()

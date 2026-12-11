import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana.config as cfgmod
cfgmod.ROOT = Path("/app")
from fundana import db, guards
cfg = cfgmod.load_config()
conn = db.connect(cfg)
rows = guards.points(conn)
out = {"n": len(rows), "rows": []}
for r in rows:
    p = str(r.get("path") or "")
    out["rows"].append({k: r.get(k) for k in ("path", "created_at", "verified", "protected", "includes_raw", "schema_version", "generation")} | {"exists": Path(p).exists()})
out["ledger_available"] = guards.ledger_available(conn)
out["select_medium"] = guards.select_recovery_point(conn, guards.RISK_MEDIUM)
print(json.dumps(out, ensure_ascii=False, default=str))

import json, sqlite3, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana.config as cfgmod
cfgmod.ROOT = Path("/app")
from fundana import coverage_policy
cfg = cfgmod.load_config()
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
out = {}
for d in ("2026-12-09", "2026-12-10", "2026-12-11"):
    s = coverage_policy.evaluate_day(conn, cfg, d)
    out[d] = {k: s.get(k) for k in (
        "full_universe_size", "due_universe_size", "verified_due_covered",
        "exact_date_coverage", "expected_disclosure_coverage", "usable_nav_coverage",
        "legacy_coverage_90", "due_threshold", "full_threshold", "due_pass", "full_pass",
        "qualified", "blocked_by", "unknown_schedule_count")}
    out[d]["by_class"] = s.get("by_class")
print(json.dumps(out, ensure_ascii=False, default=str))

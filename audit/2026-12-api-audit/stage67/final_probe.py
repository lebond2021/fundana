import json
from fundana import db, lock as lock_mod
from fundana.config import load_config
cfg = load_config(); conn = db.connect(cfg)
c = conn.cursor()
def q(sql, *a):
    return [dict(r) for r in c.execute(sql, a).fetchall()]
out = {}
out["schema"] = q("SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1")
out["publication"] = q("SELECT generation, publication_id, run_id, nav_as_of, metric_as_of, status FROM publication ORDER BY generation DESC LIMIT 1")
out["tables"] = q("SELECT COUNT(*) n FROM sqlite_master WHERE type='table'")
out["nav_1209"] = q("SELECT COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-09'")
out["evidence_1209"] = q("SELECT COALESCE(date_evidence,'NULL') e, COUNT(*) n FROM fund_nav_daily WHERE nav_date='2026-12-09' GROUP BY e")
out["dj_213907"] = q("SELECT COUNT(*) n, MIN(nav_date) a, MAX(nav_date) b FROM fund_nav_daily WHERE fcode='213907'")
out["fusion"] = q("SELECT at, source, codes, inserted, conflicts FROM fusion_event ORDER BY at DESC LIMIT 3")
out["lock"] = q("SELECT owner, run_id, released_at, fence FROM daily_lock")
out["runs_today"] = q("SELECT run_id, mode, status, started_at FROM run WHERE started_at >= '2026-12-10' ORDER BY started_at DESC LIMIT 6")
out["metric_end"] = q("SELECT end_date, COUNT(*) n FROM fund_metric GROUP BY end_date ORDER BY n DESC LIMIT 3")
print(json.dumps(out, ensure_ascii=False, default=str, indent=1))

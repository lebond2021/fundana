"""F-103 探针 13：池子构成统计落盘（只读）。"""
import sqlite3, json
from fundana import config as cfgmod, universe, coverage_policy
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cfg = cfgmod.load_config()
BD = "2026-12-11"
pools = universe.build_pools(con, cfg, BD, None)
rows = coverage_policy.classify_funds(con, cfg, BD, as_of=BD, pools=pools)
summ = coverage_policy.summarize(rows, BD, BD, params={"probe": "f103"})
out = {
    "business_date": BD,
    "monitor_size": pools["monitor_size"],
    "should_disclose_size": pools["should_disclose_size"],
    "by_pool": pools["by_pool"],
    "by_reason": pools["by_reason"],
    "by_state": pools["by_state"],
    "grace_days": pools["grace_days"],
    "max_stale_days": pools["max_stale_days"],
    "full_universe_size": summ["full_universe_size"],
    "due_universe_size": summ["due_universe_size"],
    "verified_due_covered": summ["verified_due_covered"],
    "exact_date_coverage": summ["exact_date_coverage"],
    "due_basis_mix": summ["due_basis_mix"],
    "evidence_mix": summ["params"]["evidence_mix"],
    "by_class": summ["by_class"],
    "due_risk_counts": summ["due_risk"]["counts"],
    "no_series_count": summ["params"]["no_series_count"],
    "due_pass": summ["due_pass"],
    "full_pass": summ["full_pass"],
}
print(json.dumps(out, ensure_ascii=False))

"""F-103 探针 1：用仓库自身口径复现 gen102 池子（只读）。"""
import sqlite3, json, sys
from fundana import config as cfgmod, universe, coverage_policy, navcadence

DB = "file:/app/var/db/fundana.db?mode=ro"
BD = "2026-12-11"
con = sqlite3.connect(DB, uri=True)
con.row_factory = sqlite3.Row
cfg = cfgmod.load_config()

pools = universe.build_pools(con, cfg, BD, None)
print("business_date", BD)
print("monitor_size", pools["monitor_size"])
print("should_disclose_size", pools["should_disclose_size"])
print("by_pool", json.dumps(pools["by_pool"], ensure_ascii=False))
print("by_reason", json.dumps(pools["by_reason"], ensure_ascii=False))
print("by_state", json.dumps(pools["by_state"], ensure_ascii=False))
print("grace_days/max_stale", pools["grace_days"], pools["max_stale_days"])

rows = coverage_policy.classify_funds(con, cfg, BD, as_of=BD, pools=pools)
summ = coverage_policy.summarize(rows, BD, BD, params={"probe": "f103"})
print("\n== summarize ==")
print("full_universe_size", summ["full_universe_size"])
print("due_universe_size", summ["due_universe_size"])
print("verified_due_covered", summ["verified_due_covered"])
print("exact_date_coverage", json.dumps(summ["exact_date_coverage"], ensure_ascii=False))
print("due_pass", summ["due_pass"], "full_pass", summ["full_pass"])
print("by_class", json.dumps(summ["by_class"], ensure_ascii=False))
print("due_risk counts", json.dumps(summ["due_risk"]["counts"], ensure_ascii=False))
print("params no_series_count", summ["params"]["no_series_count"])
print("due_basis_mix", json.dumps(summ["due_basis_mix"], ensure_ascii=False))
print("evidence_mix", json.dumps(summ["params"]["evidence_mix"], ensure_ascii=False))

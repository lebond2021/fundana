import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import universe
from fundana.config import load_config
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = load_config()
D="2026-12-09"
pools = universe.build_pools(conn, cfg, D)
inc=set(pools["included"])
navcodes={r[0] for r in conn.execute("SELECT DISTINCT fcode FROM fund_nav_daily WHERE nav_date=? AND unit_nav IS NOT NULL",(D,))}
print("nav rows codes:", len(navcodes))
print("pool size:", len(inc), "covered in pool:", len(navcodes & inc))
print("nav codes not in pool:", len(navcodes - inc))
print("pool member nav_on_date flag:", sum(1 for m in pools["members"] if m["nav_on_date"]))
rep = universe.coverage_report(conn, cfg, D, pools=pools)
sd = rep["should_disclose"]
print("report current pct:", sd["current_coverage_pct"], "covered:", sd["current_covered"], "eff:", sd["effective_date"], "publish:", sd["publish_coverage_pct"])
print("by_date top:", sd["by_date"][:3])

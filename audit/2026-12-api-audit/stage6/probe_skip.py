import sqlite3,sys,json
from fundana import freshness, config as cfg_mod
cfg=cfg_mod.load_config()
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); c.row_factory=sqlite3.Row
prev=c.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()[0]
eff=freshness.effective_nav_date(c, types=["bond"], as_of=prev)
cov=freshness.nav_coverage(c, types=["bond"], as_of=prev)
mc=freshness.metric_coverage(c, as_of=prev, types=["bond"])
ctx=dict(c.execute("SELECT business_date,nav_as_of,coverage_pct,universe_size,covered_on_as_of FROM run_context_v2 ORDER BY created_at DESC LIMIT 1").fetchone())
print(json.dumps({"prev_max":prev,"prev_effective":eff,"nav_cov":{k:v for k,v in cov.items() if k!="codes"},"metric":mc,"ctx":ctx},ensure_ascii=False,default=str)[:1200])

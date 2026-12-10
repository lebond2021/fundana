import sqlite3, json, sys
sys.path.insert(0, "/app")
from fundana import config as cfg_mod
from fundana.metrics import engine
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cfg = cfg_mod.load_config("/app")
c = conn.cursor()
codes = [r[0] for r in c.execute("SELECT DISTINCT fcode FROM fund_metric_daily WHERE as_of='2026-12-04' ORDER BY fcode LIMIT 8")]
def r6(x):
    return None if x is None else round(float(x), 6)
res = []
for code in codes:
    stored = {int(r["period_days"]): (r["n_obs"], r6(r["annual_dec"]), r6(r["mdd_dec"]), r6(r["sharpe"]))
              for r in c.execute("SELECT period_days, n_obs, annual_dec, mdd_dec, sharpe FROM fund_metric_daily WHERE as_of='2026-12-04' AND fcode=?", (code,))}
    m = engine.compute_fund(conn, cfg, code, "2026-12-04", dry_run=True)
    dry = m.get("dry") or {}
    diffs = []
    for p, v in sorted(dry.items()):
        p = int(p)
        if p not in stored:
            continue
        got = (v.get("n_obs"), r6(v.get("annual_dec")), r6(v.get("mdd_dec")), r6(v.get("sharpe")))
        if got != stored[p]:
            diffs.append({"period": p, "stored": list(stored[p]), "recomputed": list(got)})
    res.append({"code": code, "periods_stored": sorted(stored), "diffs": diffs})
print(json.dumps({"sample": res}, ensure_ascii=False))

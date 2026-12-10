import json
from fundana import db as db_mod, config as cfg_mod, universe
cfg=cfg_mod.load_config(); conn=db_mod.connect(cfg)
for bd in ("2026-12-09","2026-12-08"):
    rep=universe.coverage_report(conn, cfg, bd, ["bond"])
    sd=rep["should_disclose"]
    print(bd, json.dumps({"size":sd["size"],"covered":sd["covered"],"pct":sd["coverage_pct"],"eff":sd["effective_date"],"cur":sd.get("current_coverage_pct")},ensure_ascii=False))

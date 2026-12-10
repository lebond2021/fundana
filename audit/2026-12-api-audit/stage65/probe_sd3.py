import json
from fundana import config, db, runcontext, fundtypes
cfg = config.load_config(); conn = db.connect(cfg)
tc = fundtypes.resolve("bond", cfg)
a = runcontext.build(conn, cfg, "p-a", "2026-12-09", tc)
b = runcontext.build(conn, cfg, "p-b", "2026-12-09", tc, not_before="2026-12-08")
conn.commit()
def d(x):
    rep = x.get("coverage_report") or {}
    sd = rep.get("should_disclose") or {}
    return {"nav": x.get("nav_as_of"), "min": x.get("min_coverage_pct"),
            "rep_keys": sorted(rep.keys()), "sd_size": sd.get("size"),
            "bd": len(sd.get("by_date") or []), "not_before": x.get("not_before")}
print(json.dumps({"a": d(a), "b": d(b)}, ensure_ascii=False, indent=1, default=str))

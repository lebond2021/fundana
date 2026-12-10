import json, sys
from fundana import config, db, runcontext, fundtypes
cfg = config.load_config(); conn = db.connect(cfg)
tc = fundtypes.resolve("bond", cfg)
ctx = runcontext.build(conn, cfg, "probe65b", "2026-12-09", tc, not_before="2026-12-08")
rep = ctx.get("coverage_report")
sd = (rep or {}).get("should_disclose") or {}
print(json.dumps({"type": type(ctx).__name__, "keys": sorted(ctx.keys())[:25],
                  "has_rep": rep is not None, "rep_keys": sorted((rep or {}).keys()),
                  "sd_size": sd.get("size"), "bd_len": len(sd.get("by_date") or []),
                  "min_cov": ctx.get("min_coverage_pct"), "nav": ctx.get("nav_as_of")},
                 ensure_ascii=False, indent=1, default=str))

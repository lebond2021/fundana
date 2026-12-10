import json, sys
from fundana import config, db, runcontext
cfg = config.load_config(); conn = db.connect(cfg)
ctx = runcontext.build(conn, cfg, "probe65", "2026-12-09", None, not_before="2026-12-08")
rep = ctx.get("coverage_report") or {}
sd = rep.get("should_disclose") or {}
print(json.dumps({"keys": sorted(rep.keys())[:20],
                  "sd_size": sd.get("size"), "sd_by_date_len": len(sd.get("by_date") or []),
                  "sd_by_date": (sd.get("by_date") or [])[:4],
                  "denominator": sd.get("by_date_denominator"),
                  "eff": sd.get("effective_date"), "ctx_nav": ctx.get("nav_as_of")},
                 ensure_ascii=False, indent=1, default=str))

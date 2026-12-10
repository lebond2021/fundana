import json
from fundana import freshness, fundtypes, config as config_mod, db
cfg = config_mod.load_config("/app")
conn = db.connect(cfg)
for label, types in (("all", None), ("bond", fundtypes.resolve(cfg=cfg))):
    nc = freshness.nav_coverage(conn, types=types, as_of="2026-12-07")
    print("==", label, "universe", nc["universe"], "effective", nc["effective_date"], "max", nc["max_date"], "cov", nc["effective_coverage_pct"])
    for r in nc["by_date"][:4]:
        print("    ", r)
print("\nresolve =", fundtypes.resolve(cfg=cfg))

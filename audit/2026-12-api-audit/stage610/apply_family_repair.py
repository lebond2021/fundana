import json, sys
sys.path.insert(0, '/app')
from pathlib import Path
from fundana import config, db
from fundana.fuse import identity
cfg = config.load_config(Path('/app'))
conn = db.connect(cfg)
got = identity.repair_family_consistency(conn)
conn.commit()
row = conn.execute("SELECT COUNT(*) f, SUM(member_count) m FROM fund_family").fetchone()
miss = conn.execute("SELECT COUNT(*) c FROM fund_share_class s WHERE s.family_id IS NOT NULL AND s.family_id NOT IN (SELECT family_id FROM fund_family)").fetchone()["c"]
prim = conn.execute("SELECT SUM(CASE WHEN is_primary=1 THEN 1 ELSE 0 END) p, COUNT(*) n FROM fund_share_class").fetchone()
print(json.dumps({"repair": got, "families": row["f"], "members": row["m"], "missing_family": miss, "primary": prim["p"], "share_rows": prim["n"]}, ensure_ascii=False))
conn.close()
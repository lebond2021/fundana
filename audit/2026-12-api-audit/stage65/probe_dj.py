import json
from fundana import config, db
from fundana.fetch.http import Fetcher
from fundana import navfusion
cfg = config.load_config(); conn = db.connect(cfg)
row = conn.execute("SELECT fcode, name, identity_status, fund_status, type_text FROM fund WHERE fcode='213907'").fetchone()
f = Fetcher(cfg, conn, "dj-probe")
res = f.get("dj_nav_paged", key="213907", variables={"page": 1, "size": 5})
data = json.loads(res.text).get("data") or {}
obs = navfusion.observations(f, "213907", as_of="2026-12-08", page_size=1000, max_pages=3)
print(json.dumps({"fund": list(row) if row else None, "status": res.http_status,
                  "business_ok": res.business_ok, "raw_sha": res.raw_sha256,
                  "bytes": len(res.text), "total": data.get("total"),
                  "items": (data.get("items") or [])[:2],
                  "obs": {"n": len(obs["observations"]), "pages": obs["pages"],
                          "stop": obs["stop_reason"], "rev": obs["revisions"],
                          "total": obs["total_items"], "first": obs["observations"][:2],
                          "last": obs["observations"][-2:] if obs["observations"] else []}},
                 ensure_ascii=False, indent=1, default=str))

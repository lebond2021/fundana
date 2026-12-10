import json
from fundana import config, db
from fundana.fetch.http import Fetcher
cfg = config.load_config(); conn = db.connect(cfg)
f = Fetcher(cfg, conn, "dj-probe2")
out = []
for page, size in ((1, 5), (2, 5), (1, 1000), (6, 1000)):
    try:
        res = f.get("dj_nav_paged", key="213907", variables={"page": page, "size": size}, force=True)
        j = json.loads(res.text) if res.text.strip().startswith("{") else {}
        d = j.get("data") or {}
        items = d.get("items") or []
        out.append({"page": page, "size": size, "url": res.url, "bytes": len(res.text),
                    "total": d.get("total"), "n": len(items),
                    "first": items[0]["date"] if items else None,
                    "last": items[-1]["date"] if items else None})
    except Exception as exc:
        out.append({"page": page, "size": size, "error": "%s: %s" % (type(exc).__name__, exc)})
print(json.dumps(out, ensure_ascii=False, indent=1))

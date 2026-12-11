import json, sqlite3, time
import requests
from fundana import config as cfgmod
from fundana.fetch import parsers

cfg = cfgmod.load_config()
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
codes = [r["fcode"] for r in conn.execute(
    "SELECT s.fcode FROM fund_lifecycle_state s JOIN fund f ON f.fcode=s.fcode "
    "WHERE s.availability_state='NOT_CHECKED' AND f.name LIKE '%T' ORDER BY s.fcode LIMIT 25")]
spec = cfg.sources["em_jbgk"]
ua = cfg.app["fetch"]["user_agent"]
rows = []
for c in codes:
    url = spec.url.replace("{code}", c)
    rec = {"fcode": c}
    try:
        r = requests.get(url, headers={"User-Agent": ua}, timeout=12)
        rec["http"] = r.status_code
        rec["bytes"] = len(r.content or b"")
        try:
            p = parsers.parse_jbgk(r.text)
        except Exception as e:
            p = None
            rec["parse_error"] = type(e).__name__
        if isinstance(p, dict):
            rec["estab_date"] = p.get("estab_date")
            rec["full_name"] = (p.get("full_name") or "")[:26]
            rec["fields"] = len([k for k, v in p.items() if v not in (None, "", [])])
    except Exception as e:
        rec["error"] = type(e).__name__ + ": " + str(e)[:50]
    rows.append(rec)
    time.sleep(0.35)
with_estab = [r for r in rows if r.get("estab_date")]
print(json.dumps({"sampled": len(rows), "with_estab_date": len(with_estab),
                  "estab_dates": sorted({r["estab_date"] for r in with_estab}),
                  "http_codes": sorted({r.get("http") for r in rows if r.get("http")}),
                  "rows": rows}, ensure_ascii=False))

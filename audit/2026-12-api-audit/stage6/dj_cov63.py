"""Stage 6.3 §12.2：DJ-03 真实覆盖测量（分页第一页 size=1000，40 只分层样本）。"""
import json, os, sys, time, hashlib, urllib.parse
import requests
HERE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)
from fundana.source6 import parsers6, obslog
from fundana.source6.store import ShadowStore

facts = json.load(open(os.path.join(HERE, "prod63.json"), encoding="utf-8"))
nav_as_of = facts["nav_as_of"]
codes = sorted({c for v in facts["codes"].values() for c in v})
# 分层：screening 前 40 + 之前 DJ 空返回的 4 只
extra = ["000108", "000160", "000582", "002343"]
sample = facts["codes"]["screening"][:40]
targets = sorted(set(sample + extra))
DB = os.path.join(HERE, "shadow63.db")
store = ShadowStore(DB); log = obslog.ObsLog(store.conn)
run_id = "dj-cov-" + time.strftime("%Y%m%dT%H%M%S")
s = requests.Session(); s.headers.update({"User-Agent": "Mozilla/5.0 Chrome/131.0", "Referer": "https://danjuanfunds.com/"})
res = {"run_id": run_id, "nav_as_of": nav_as_of, "attempted": len(targets), "codes": {}}
t0 = time.time()
for c in targets:
    url = "https://danjuanapp.com/djapi/fund/nav/history/%s?page=1&size=1000" % c
    try:
        r = s.get(url, timeout=25)
        body = r.content or b""
        sha = hashlib.sha256(body).hexdigest()
        if body:
            store.put_raw(sha, source_id="DJ-03", vendor="danjuan", code=c, url=url, body=body, path=None)
        items = []
        try:
            items = json.loads(body.decode("utf-8", "ignore")).get("data", {}).get("items") or []
        except Exception:
            pass
        got = []
        try:
            got = parsers6.parse_dj_history(body, code=c)
            for o in got:
                log.append(o, run_id=run_id)
        except parsers6.ParseError as exc:
            res["codes"][c] = {"http": r.status_code, "items": len(items), "rows": 0, "note": str(exc)[:60]}
            time.sleep(0.8); continue
        d1208 = next((o for o in got if o.nav_date == nav_as_of), None)
        res["codes"][c] = {"http": r.status_code, "items": len(items), "rows": len(got),
                           "first": got[-1].nav_date if got else None, "last": got[0].nav_date if got else None,
                           "nav_1208": str(d1208.unit_nav) if d1208 else None}
    except Exception as exc:
        res["codes"][c] = {"error": "%s: %s" % (type(exc).__name__, exc)[:120]}
    time.sleep(0.8)
res["elapsed_s"] = round(time.time() - t0, 1)
res["summary"] = {
    "attempted": len(targets),
    "rows_total": sum(v.get("rows", 0) for v in res["codes"].values()),
    "codes_with_rows": sum(1 for v in res["codes"].values() if v.get("rows")),
    "codes_with_1208": sum(1 for v in res["codes"].values() if v.get("nav_1208")),
    "empty": sorted([c for c, v in res["codes"].items() if not v.get("rows")]),
}
json.dump(res, open(os.path.join(HERE, "dj_cov63.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=2)
print(json.dumps(res["summary"], ensure_ascii=False), res["elapsed_s"])
for c in res["summary"]["empty"]:
    print("EMPTY", c, res["codes"][c])


# -*- coding: utf-8 -*-
"""Supplement: eastmoney fund search API for the 39 codes (does upstream know the code at all)."""
import datetime as dt, json, os, time, urllib.parse
import requests
BASE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(BASE)
OUT = os.path.join(ROOT, "evidence", "EM-03-missing39"); os.makedirs(OUT, exist_ok=True)
PCAP = os.path.join(OUT, "probe_missing39.jsonl")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CN = dt.timezone(dt.timedelta(hours=8)); S = requests.Session(); S.headers.update({"User-Agent": UA})
codes = json.load(open(os.path.join(BASE, "em03_missing_codes.json"), encoding="utf-8"))
res = {}
for c in codes:
    u = "https://fundsuggest.eastmoney.com/FundSearch/api/FundSearchAPI.ashx?m=1&key=%s" % c
    time.sleep(1.2)
    rec = {"endpoint_id": "EM-03-supp", "tag": "search_" + c, "request_url": u,
           "ts_cn": dt.datetime.now(CN).isoformat(timespec="seconds")}
    try:
        r = S.get(u, timeout=(8, 20)); b = r.content
        rec.update({"http_status": r.status_code, "bytes": len(b), "head": b[:200].decode("utf-8","replace")})
        obj = json.loads(b.decode("utf-8","replace"))
        ds = obj.get("Datas") or []
        hit = [{"code": d.get("CODE"), "name": d.get("NAME"), "cat": d.get("CATEGORYDESC")} for d in ds[:3]]
        rec["hit"] = hit
        res[c] = {"http": r.status_code, "bytes": len(b), "n": len(ds), "hit": hit}
        print(c, r.status_code, len(b), "n=%d" % len(ds), (hit[0]["code"] if hit else "-"), flush=True)
    except Exception as e:
        rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:200]); res[c] = {"error": rec["error"]}
        print(c, "ERR", rec["error"], flush=True)
    with open(PCAP, "a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
json.dump(res, open(os.path.join(OUT, "search39_result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("DONE")

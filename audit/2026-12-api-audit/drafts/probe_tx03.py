
# -*- coding: utf-8 -*-
"""TX-03 复核：year_all 与备选路径，逐码取全量 body。只读 GET，同主机间隔 2s。"""
import datetime as dt, hashlib, json, os, time
import requests
BASE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(BASE)
OUT = os.path.join(ROOT, "evidence", "TX-03r3"); os.makedirs(OUT, exist_ok=True)
PCAP = os.path.join(OUT, "pcap_tx03r3.jsonl")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CN = dt.timezone(dt.timedelta(hours=8))
S = requests.Session(); S.headers.update({"User-Agent": UA, "Referer": "https://gu.qq.com/"})
_last = 0.0

def wait():
    global _last
    d = 2.0 - (time.time() - _last)
    if d > 0: time.sleep(d)
    _last = time.time()

def get(tag, url, stem):
    wait()
    t0 = time.time(); ts = dt.datetime.now(CN)
    rec = {"endpoint_id": "TX-03r3", "tag": tag, "request_url": url, "ts_cn": ts.isoformat(timespec="seconds")}
    try:
        r = S.get(url, timeout=(8, 40)); b = r.content
        rec.update({"http_status": r.status_code, "bytes": len(b),
                    "content_type": r.headers.get("Content-Type"),
                    "sha256": hashlib.sha256(b).hexdigest(),
                    "latency_ms": round((time.time()-t0)*1000,1),
                    "head": b[:200].decode("utf-8","replace"), "error": None})
        open(os.path.join(OUT, stem + ".body"), "wb").write(b)
    except Exception as e:
        b = b""
        rec.update({"http_status": None, "bytes": 0, "error": "%s: %s" % (type(e).__name__, str(e)[:200])})
    with open(PCAP, "a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return b, rec

CODES = ["000003", "110022", "511090"]
PATHS = [
    ("year_all", "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/%s.js"),
    ("all",      "https://stockjs.finance.qq.com/fundUnitNavAll/data/all/%s.js"),
    ("plain",    "https://stockjs.finance.qq.com/fundUnitNavAll/data/%s.js"),
]
out = {}
for c in CODES:
    out[c] = {}
    for tag, tpl in PATHS:
        b, rec = get(tag, tpl % c, "%s_%s" % (tag, c))
        out[c][tag] = {"http": rec.get("http_status"), "bytes": rec.get("bytes"),
                       "ct": rec.get("content_type"), "head": rec.get("head","")[:160],
                       "stem": "%s_%s" % (tag, c), "err": rec.get("error")}
        print(c, tag, rec.get("http_status"), rec.get("bytes"), (rec.get("content_type") or "")[:40], flush=True)
json.dump(out, open(os.path.join(OUT, "tx03r3_result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("DONE")

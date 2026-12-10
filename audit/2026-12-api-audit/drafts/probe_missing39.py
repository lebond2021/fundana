
# -*- coding: utf-8 -*-
"""EM-03 missing-39 single-code probe (read-only GET)."""
import datetime as dt, hashlib, json, os, time, urllib.parse
import requests

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
OUT = os.path.join(ROOT, "evidence", "EM-03-missing39")
os.makedirs(OUT, exist_ok=True)
PCAP = os.path.join(OUT, "probe_missing39.jsonl")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CN = dt.timezone(dt.timedelta(hours=8))
GAP = {"fundcomapi.tiantianfunds.com": 2.0, "fundsuggest.eastmoney.com": 1.2}
S = requests.Session(); S.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
_last = {}

def wait(host):
    gap = GAP.get(host, 2.0)
    prev = _last.get(host)
    if prev is not None:
        d = gap - (time.time() - prev)
        if d > 0: time.sleep(d)
    _last[host] = time.time()

def get(tag, url, stem):
    host = urllib.parse.urlparse(url).netloc
    wait(host)
    started = dt.datetime.now(CN)
    t0 = time.time()
    rec = {"endpoint_id": "EM-03", "tag": tag, "request_url": url,
           "ts_cn": started.isoformat(timespec="seconds")}
    try:
        r = S.get(url, timeout=(8, 25))
        b = r.content
        rec.update({"http_status": r.status_code, "bytes": len(b),
                    "sha256": hashlib.sha256(b).hexdigest(),
                    "latency_ms": round((time.time()-t0)*1000, 1),
                    "error": None,
                    "head": b[:200].decode("utf-8", "replace")})
        p = os.path.join(OUT, stem + ".body")
        open(p, "wb").write(b)
        rec["path"] = os.path.relpath(p, ROOT).replace("\\", "/")
        body = b
    except Exception as e:
        rec.update({"http_status": None, "bytes": 0, "error": "%s: %s" % (type(e).__name__, str(e)[:300])})
        body = b""
    with open(PCAP, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return body, rec

def val_url(codes):
    q = urllib.parse.urlencode({"FCODES": ",".join(codes),
        "FIELDS": "FCODE,SHORTNAME,GSZZL,GZTIME,GSZ,NAV,PDATE"}, safe=",")
    return "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?" + q

def parse(body):
    txt = body.decode("utf-8", "replace").strip()
    try:
        obj = json.loads(txt)
    except Exception:
        return None
    d = obj.get("data")
    if isinstance(d, list):
        return [str(x.get("FCODE")) for x in d]
    return []

codes = [l.strip() for l in open(os.path.join(BASE, "em03_missing_codes.json"), encoding="utf-8")]
codes = json.load(open(os.path.join(BASE, "em03_missing_codes.json"), encoding="utf-8"))
rows = []
ctl = {}
for c in ["000003"]:
    b, r = get("control_pre", val_url([c]), "control_%s_pre" % c)
    ctl["pre_" + c] = {"status": r.get("http_status"), "bytes": r.get("bytes"), "codes": parse(b)}

for c in codes:
    b, r = get("single_" + c, val_url([c]), "single_%s" % c)
    fcodes = parse(b)
    rows.append({"fcode": c, "http": r.get("http_status"), "bytes": r.get("bytes"),
                 "n": (None if fcodes is None else len(fcodes)),
                 "returned": fcodes, "head": r.get("head", ""), "err": r.get("error"),
                 "path": r.get("path"), "ts": r.get("ts_cn")})
    print(c, r.get("http_status"), r.get("bytes"), "n=", (None if fcodes is None else len(fcodes)), flush=True)

b, r = get("control_post", val_url(["000003"]), "control_000003_post")
ctl["post_000003"] = {"status": r.get("http_status"), "bytes": r.get("bytes"), "codes": parse(b)}
b, r = get("batch39", val_url(codes), "batch39")
ctl["batch39"] = {"status": r.get("http_status"), "bytes": r.get("bytes"), "codes": parse(b), "head": r.get("head","")}

json.dump({"rows": rows, "control": ctl}, open(os.path.join(OUT, "missing39_result.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print("DONE", len(rows))

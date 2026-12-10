#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""第二轮复核专用探测器：EM-03 盘中估值时序采样 + EID 宽窗口重测。

只发 GET、只读、限流、原样存档；产物与第一轮隔离：
    evidence2/<endpoint_id>/<tag>_<sample>_<HHMMSS>.body
    pcap_r2.jsonl
    samples_em03.jsonl     每行一个 (ts, fcode, gsz, gszzl, gztime, nav, pdate)
"""
import datetime as dt
import hashlib
import json
import os
import sys
import time
import urllib.parse

import requests

BASE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(BASE)
EVID = os.path.join(ROOT, "evidence2")
PCAP = os.path.join(ROOT, "pcap_r2.jsonl")
SAMPLES = os.path.join(ROOT, "samples_em03.jsonl")
CODES = os.path.join(BASE, "codes_by_type.json")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CN = dt.timezone(dt.timedelta(hours=8))
MIN_GAP = {"default": 1.5, "eid.csrc.gov.cn": 6.0}
S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
_last = {}


def _wait(host):
    gap = MIN_GAP.get(host, MIN_GAP["default"])
    prev = _last.get(host)
    if prev is not None:
        d = gap - (time.time() - prev)
        if d > 0:
            time.sleep(d)
    _last[host] = time.time()


def probe(eid, tag, sample, url, headers=None, allow_redirects=True):
    host = urllib.parse.urlparse(url).netloc
    _wait(host)
    started = dt.datetime.now(CN)
    t0 = time.time()
    rec = {"endpoint_id": eid, "tag": tag, "sample": sample, "round": 2,
           "request_url": url, "ts_cn": started.isoformat(timespec="seconds")}
    try:
        resp = S.get(url, headers=headers or {}, timeout=(8, 25),
                     allow_redirects=allow_redirects)
        body = resp.content
        rec.update({"http_status": resp.status_code, "final_url": resp.url,
                    "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
                    "latency_ms": round((time.time() - t0) * 1000, 1), "error": None})
        d = os.path.join(EVID, eid)
        os.makedirs(d, exist_ok=True)
        stem = "%s_%s_%s" % (tag, sample.replace("/", "_") or "all", started.strftime("%H%M%S"))
        path = os.path.join(d, stem + ".body")
        with open(path, "wb") as fh:
            fh.write(body)
        rec["sample_response_path"] = os.path.relpath(path, ROOT).replace("\\", "/")
        rec["head"] = body[:200].decode("utf-8", "replace")
    except Exception as exc:
        body = b""
        rec.update({"http_status": None, "bytes": 0, "error": "%s: %s" % (type(exc).__name__, str(exc)[:300])})
    with open(PCAP, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    return body, rec


def em03_url(codes):
    q = urllib.parse.urlencode({"FCODES": ",".join(codes),
                                "FIELDS": "FCODE,SHORTNAME,GSZZL,GZTIME,GSZ,NAV,PDATE"}, safe=",")
    return "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?" + q


def parse_em03(body):
    txt = body.decode("utf-8", "replace").strip()
    if txt.startswith("jQuery") or "(" in txt[:20]:
        txt = txt[txt.find("(") + 1:txt.rfind(")")]
    obj = json.loads(txt)
    data = obj.get("data") or obj.get("Datas") or []
    if isinstance(data, dict):
        data = data.get("fundRealtimeValuationList") or data.get("list") or []
    out = []
    for r in data:
        out.append({
            "fcode": str(r.get("FCODE") or r.get("fcode") or ""),
            "name": r.get("SHORTNAME"),
            "gsz": r.get("GSZ"), "gszzl": r.get("GSZZL"),
            "gztime": r.get("GZTIME"), "nav": r.get("NAV"), "pdate": r.get("PDATE"),
        })
    return out


def em03(tag, codes):
    body, rec = probe("EM-03", tag, "n%d" % len(codes), em03_url(codes))
    if rec.get("error"):
        print("ERR", rec["error"])
        return []
    rows = parse_em03(body)
    ts = dt.datetime.now(CN).isoformat(timespec="seconds")
    with open(SAMPLES, "a", encoding="utf-8") as fh:
        for r in rows:
            r2 = dict(r); r2["ts"] = ts; r2["tag"] = tag
            fh.write(json.dumps(r2, ensure_ascii=False) + "\n")
    nz = [r for r in rows if r["gsz"] not in (None, "", "-")]
    print("%s rows=%d with_gsz=%d http=%s %sms" % (tag, len(rows), len(nz),
                                                  rec.get("http_status"), rec.get("latency_ms")))
    return rows


def load_codes():
    with open(CODES, encoding="utf-8") as fh:
        by = json.load(fh)
    flat = []
    for t, cs in by.items():
        flat.extend(cs)
    return flat


def loop(minutes, interval):
    codes = load_codes()
    end = time.time() + minutes * 60
    i = 0
    while time.time() < end:
        i += 1
        tag = "r2s%02d" % i
        for j in range(0, len(codes), 200):
            em03(tag + "_p%d" % (j // 200 + 1), codes[j:j + 200])
        left = end - time.time()
        if left <= 0:
            break
        time.sleep(min(interval, left))


def eid_url(code, start, length, sdate, edate):
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", str(start)), ("iDisplayLength", str(length))]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"),
              ("fundType", ""), ("fundCompanyShortName", ""),
              ("fundCode", code), ("fundName", ""),
              ("startDate", sdate), ("endDate", edate)]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


H_EID = {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html"}


def eid(codes, sdate, edate):
    for code in codes:
        for start, length, tag in [(0, 60, "wide"), (0, 10, "p1"), (10, 10, "p2")]:
            url = eid_url(code, start, length, sdate, edate)
            body, rec = probe("EID-01", "r2_" + tag, code, url, headers=H_EID,
                              allow_redirects=False)
            if rec.get("error"):
                print(code, tag, "ERR", rec["error"])
                continue
            txt = body.decode("utf-8", "replace")
            try:
                obj = json.loads(txt)
                rows = obj.get("aaData") or []
                dates = [str(r[4])[:10] for r in rows if len(r) > 4]
                print("%s %-5s http=%s rows=%d first=%s last=%s" % (
                    code, tag, rec["http_status"], len(rows),
                    dates[0] if dates else "-", dates[-1] if dates else "-"))
            except Exception as exc:
                print("%s %-5s parse_fail %s head=%s" % (code, tag, exc, txt[:120]))


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "help"
    if cmd == "em03":
        em03(sys.argv[2], sys.argv[3].split(","))
    elif cmd == "loop":
        loop(int(sys.argv[2]), int(sys.argv[3]))
    elif cmd == "eid":
        eid(sys.argv[2].split(","), sys.argv[3], sys.argv[4])
    else:
        print(__doc__)

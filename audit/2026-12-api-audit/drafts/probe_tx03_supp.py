
# -*- coding: utf-8 -*-
"""补充：截断前缀行数复算 + 000001(华夏成长,2001) 全历史测试"""
import datetime as dt, hashlib, json, os, re, time
import requests
BASE = os.path.dirname(os.path.abspath(__file__)); ROOT = os.path.dirname(BASE)
OUT = os.path.join(ROOT, "evidence", "TX-03r3"); os.makedirs(OUT, exist_ok=True)
PCAP = os.path.join(OUT, "pcap_tx03r3.jsonl")
# 1) 64KB 前缀能装多少行
p = os.path.join(ROOT, "evidence", "TX-03", "full_110022_091801.body")
b = open(p, "rb").read()
pref = b[:65536]
rows = re.findall(rb'\["\d{8}",\s*"[^"]*",\s*"[^"]*"\]', pref)
print("full bytes=%d rows_in_full=%d ; first 65536B rows=%d ; bytes/row=%.1f" % (
    len(b), len(re.findall(rb'\["\d{8}",\s*"[^"]*",\s*"[^"]*"\]', b)), len(rows), len(b)/max(1,len(re.findall(rb'\["\d{8}",\s*"[^"]*",\s*"[^"]*"\]', b)))))
# 2) 000001 请求
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
S = requests.Session(); S.headers.update({"User-Agent": UA, "Referer": "https://gu.qq.com/"})
url = "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/000001.js"
t0 = time.time()
r = S.get(url, timeout=(8, 40)); body = r.content
rec = {"endpoint_id": "TX-03r3", "tag": "year_all_oldest", "request_url": url,
       "ts_cn": dt.datetime.now(dt.timezone(dt.timedelta(hours=8))).isoformat(timespec="seconds"),
       "http_status": r.status_code, "bytes": len(body),
       "content_type": r.headers.get("Content-Type"), "sha256": hashlib.sha256(body).hexdigest(),
       "latency_ms": round((time.time()-t0)*1000,1), "head": body[:200].decode("utf-8","replace"), "error": None}
open(os.path.join(OUT, "year_all_000001.body"), "wb").write(body)
with open(PCAP, "a", encoding="utf-8") as fh: fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
print("000001", r.status_code, len(body))

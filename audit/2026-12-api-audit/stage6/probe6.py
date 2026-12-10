#!/usr/bin/env python
"""Stage 6 数据源小规模可用性探测（只读、隔离）。

只验证候选源的真实形态：状态码、耗时、体积、sha256、字段与日期语义。
不写生产库、不改生产配置。原始响应按 <unit>/<tag>_<code>_<hhmmss>.body 落盘。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.parse
from datetime import datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.join(HERE, "evidence")
PCAP = os.path.join(HERE, "pcap6.jsonl")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
H_TX = {"Referer": "https://gu.qq.com/"}
H_DJ = {"Referer": "https://danjuanfunds.com/"}
H_EID = {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html"}
H_EM = {"Referer": "https://fund.eastmoney.com/"}

_last = {}


def gap(host, seconds):
    prev = _last.get(host)
    if prev:
        wait = seconds - (time.time() - prev)
        if wait > 0:
            time.sleep(wait)
    _last[host] = time.time()


def tx_jj(codes):
    return "https://qt.gtimg.cn/?q=" + ",".join("jj%s" % c for c in codes)


def tx_year_all(code):
    return ("https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/%s.js" % code)


def dj_hist(code, size=1000, page=1):
    return ("https://danjuanapp.com/djapi/fund/nav/history/%s?page=%d&size=%d"
            % (code, page, size))


def eid_url(code, start, length, start_date, end_date):
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", str(start)), ("iDisplayLength", str(length))]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"),
              ("fundType", ""), ("fundCompanyShortName", ""),
              ("fundCode", code), ("fundName", ""),
              ("startDate", start_date), ("endDate", end_date)]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


def em_snapshot():
    return ("https://fund.eastmoney.com/Data/Fund_JJJZ_Data.aspx"
            "?t=1&lx=1&page=1,50000&onlySale=0&js=reData&sort=fcode,asc")


def fetch(unit, tag, code, url, headers, timeout=25, allow_redirects=True):
    host = urllib.parse.urlparse(url).netloc
    gap(host, 6.0 if "eid.csrc" in host else 2.0)
    t0 = time.time()
    rec = {"unit": unit, "tag": tag, "code": code, "url": url,
           "at": datetime.now().astimezone().isoformat(timespec="seconds")}
    try:
        resp = requests.get(url, headers={**{"User-Agent": UA}, **headers},
                            timeout=timeout, allow_redirects=allow_redirects)
        body = resp.content
        rec.update(status=resp.status_code, bytes=len(body),
                   elapsed_ms=int((time.time() - t0) * 1000),
                   content_type=resp.headers.get("Content-Type"),
                   sha256=hashlib.sha256(body).hexdigest())
        if resp.status_code == 200 and body:
            d = os.path.join(EVID, unit)
            os.makedirs(d, exist_ok=True)
            stamp = datetime.now().strftime("%H%M%S")
            path = os.path.join(d, "%s_%s_%s.body" % (tag, code, stamp))
            with open(path, "wb") as fh:
                fh.write(body)
            rec["body"] = os.path.relpath(path, HERE)
        rec["preview"] = body[:300].decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 - 探测脚本要记录任何失败
        rec.update(status=None, error="%s: %s" % (type(exc).__name__, exc),
                   elapsed_ms=int((time.time() - t0) * 1000))
    with open(PCAP, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("%-8s %-12s %-8s %-4s %6sB %6sms %s" % (
        unit, tag, code, rec.get("status"), rec.get("bytes", "-"),
        rec.get("elapsed_ms", "-"), rec.get("error", "")[:60]))
    return rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["base", "tx", "eid", "dj", "em", "all"])
    args = ap.parse_args()
    codes = ["000003", "000005", "110022", "161725"]
    if args.what in ("tx", "all"):
        for c in codes:
            fetch("TX-01", "single", c, tx_jj([c]), H_TX)
        fetch("TX-02", "batch4", "batch", tx_jj(codes), H_TX)
        for c in ["000003", "110022"]:
            fetch("TX-03", "yearall", c, tx_year_all(c), H_TX)
    if args.what in ("dj", "all"):
        for c in ["000003", "000005"]:
            fetch("DJ-03", "hist", c, dj_hist(c), H_DJ)
    if args.what in ("eid", "all"):
        for c in ["000003", "000005"]:
            fetch("EID-01", "p1", c, eid_url(c, 0, 10, "2026-12-01", "2026-12-09"),
                  H_EID, allow_redirects=False)
    if args.what in ("em", "all"):
        fetch("EM-B1", "snapshot", "all", em_snapshot(), H_EM, timeout=60)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""免费基金 API 实测器：只发 GET、只读、限流、原样存档。

用法:
    python probe.py baseline        # 基线（非估值端点 + 估值端点也抓一份）
    python probe.py estimate T1     # 交易时段估值专项，T1/T2 两个时点
    python probe.py summary         # 打印已抓次数

产物:
    evidence/<endpoint_id>/<tag>_<sample>_<ts>.body    原始响应（截断 64KiB）
    pcap.jsonl                                          每次请求一行元数据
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
EVID = os.path.join(BASE, "evidence")
PCAP = os.path.join(BASE, "pcap.jsonl")

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
CN = dt.timezone(dt.timedelta(hours=8))
MAX_BODY = 8 * 1024 * 1024  # 长历史 JS 需完整保存；超过 8MB 才截断

# host -> 最小间隔秒
MIN_GAP = {"default": 2.0, "eid.csrc.gov.cn": 6.0}

S = requests.Session()
S.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
_last = {}


def _gap(host):
    return MIN_GAP.get(host, MIN_GAP["default"])


def _wait(host):
    prev = _last.get(host)
    if prev is not None:
        delay = _gap(host) - (time.time() - prev)
        if delay > 0:
            time.sleep(delay)
    _last[host] = time.time()


def sj(body, limit=200):
    try:
        t = body.decode("utf-8", "replace")
    except Exception:
        t = str(body)
    return t[:limit]


def probe(endpoint_id, tag, sample, url, headers=None, note=None, allow_redirects=True):
    host = urllib.parse.urlparse(url).netloc
    _wait(host)
    hdrs = dict(headers or {})
    started = dt.datetime.now(CN)
    t0 = time.time()
    rec = {
        "endpoint_id": endpoint_id,
        "tag": tag,
        "sample": sample,
        "request_method": "GET",
        "request_url": url,
        "request_headers": {k: v for k, v in hdrs.items()
                            if k.lower() in ("referer", "x-requested-with", "accept", "cookie")},
        "note": note,
        "ts_cn": started.isoformat(timespec="seconds"),
        "ts_utc": started.astimezone(dt.timezone.utc).isoformat(timespec="seconds"),
    }
    try:
        resp = S.get(url, headers=hdrs, timeout=(8, 20), allow_redirects=allow_redirects)
        body = resp.content
        rec.update({
            "http_status": resp.status_code,
            "final_url": resp.url,
            "redirects": [h.headers.get("location") for h in resp.history],
            "content_type": resp.headers.get("content-type"),
            "content_length": resp.headers.get("content-length"),
            "encoding_declared": resp.encoding,
            "bytes": len(body),
            "sha256": hashlib.sha256(body).hexdigest(),
            "latency_ms": round((time.time() - t0) * 1000, 1),
            "error": None,
        })
        d = os.path.join(EVID, endpoint_id)
        os.makedirs(d, exist_ok=True)
        stem = "%s_%s_%s" % (tag, sample.replace("/", "_") or "all",
                             started.strftime("%H%M%S"))
        if os.path.exists(os.path.join(d, stem + ".body")):
            stem += "_" + str(int(time.time() * 1000) % 1000)
        path = os.path.join(d, stem + ".body")
        with open(path, "wb") as fh:
            fh.write(body[:MAX_BODY])
        rec["sample_response_path"] = os.path.relpath(path, BASE).replace("\\", "/")
        rec["truncated"] = len(body) > MAX_BODY
        rec["head"] = sj(body)
    except Exception as exc:  # 网络/超时/证书
        rec.update({
            "http_status": None,
            "final_url": None,
            "bytes": 0,
            "sha256": None,
            "latency_ms": round((time.time() - t0) * 1000, 1),
            "error": "%s: %s" % (type(exc).__name__, str(exc)[:300]),
            "sample_response_path": None,
            "head": None,
        })
    with open(PCAP, "a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    print("%-8s %-10s http=%-4s %5sms %7sB  %s" % (
        endpoint_id, sample, rec.get("http_status"), rec.get("latency_ms"),
        rec.get("bytes"), (rec.get("error") or (rec.get("final_url") or ""))[:90]))
    return rec


# ---------------------------------------------------------------- endpoint 定义
S_NAV = ["110022", "000001", "005827", "161725", "001632", "510300", "159915",
         "000198", "040046", "999999"]
S_EST = ["110022", "161725", "001632", "510300", "000001", "005827", "159915", "000198"]
S_PROF = ["110022", "000198", "161725"]

H_TX = {"Referer": "https://gu.qq.com/"}
H_DJ = {"Referer": "https://danjuanfunds.com/"}
H_EM = {"Referer": "https://fund.eastmoney.com/"}
H_THS = {"Referer": "https://fund.10jqka.com.cn/datacenter/jz/"}
H_EID = {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html",
         "X-Requested-With": "XMLHttpRequest", "Accept": "application/json"}
H_SINA = {"Referer": "https://finance.sina.com.cn/"}

DJ = "https://danjuanapp.com"
DJF = "https://danjuanfunds.com"


def url_dj(path, **kw):
    # 先打文档给的 danjuanapp.com；301 跟随并记录终点
    return DJ + path.format(**kw)


def baseline():
    # ---------------- TENCENT
    for c in S_NAV:
        probe("TX-01", "base", c, "https://qt.gtimg.cn/?q=jj%s" % c, headers=H_TX)
    probe("TX-02", "base", "batch3", "https://qt.gtimg.cn/?q=jj110022,jj000001,jj161725",
          headers=H_TX)
    for c in ["110022", "000198", "040046", "999999"]:
        probe("TX-03", "base", c,
              "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/%s.js" % c,
              headers=H_TX)
    for q in ["易方达消费", "110022", "161725"]:
        probe("TX-04", "base", q[:12],
              "https://smartbox.gtimg.cn/s3/?v=2&t=all&q=" + urllib.parse.quote(q),
              headers=H_TX)
    # ---------------- XUEQIU / DANJUAN
    for c in S_PROF:
        probe("DJ-01", "base", c, url_dj("/djapi/fund/{c}", c=c), headers=H_DJ)
    probe("DJ-02", "base", "110022", url_dj("/djapi/fund/detail/110022"), headers=H_DJ)
    for c in ["110022", "000198"]:
        probe("DJ-03", "base", c,
              url_dj("/djapi/fund/nav/history/110022").replace("110022", c) + "?page=1&size=10",
              headers=H_DJ)
    probe("DJ-04", "base", "110022", url_dj("/djapi/fund/growth/110022") + "?day=ty", headers=H_DJ)
    probe("DJ-05", "base", "110022", url_dj("/djapi/fundx/base/fund/achievement/110022"), headers=H_DJ)
    probe("DJ-06", "base", "110022",
          url_dj("/djapi/fundx/base/fund/record/asset/percent") + "?fund_code=110022", headers=H_DJ)
    probe("DJ-07", "base", "110022",
          url_dj("/djapi/fundx/base/fund/record/manager/list") + "?fund_code=110022&post_status=1",
          headers=H_DJ)
    probe("DJ-08", "base", "110022",
          url_dj("/djapi/fund/order/v2/trade_date") + "?fd_code=110022", headers=H_DJ)
    probe("DJ-09", "base", "110022", url_dj("/djapi/fund/derived/110022"), headers=H_DJ)
    # ---------------- EID
    probe("EID-01", "base", "110022_p1", eid_url("110022", 0, 10), headers=H_EID, allow_redirects=False)
    probe("EID-01", "base", "110022_p2", eid_url("110022", 10, 10), headers=H_EID, allow_redirects=False)
    probe("EID-01", "base", "000198_p1", eid_url("000198", 0, 10), headers=H_EID, allow_redirects=False)
    # ---------------- THS
    for cat, date in [("zqx", "0"), ("gpx", "0"), ("zqx", "2026-12-04")]:
        probe("THS-01", "base", "%s_%s" % (cat, date),
              "https://fund.10jqka.com.cn/data/Net/info/%s_rate_desc_%s_0_1_9999_0_0_0_jsonp_g.html"
              % (cat, date), headers=H_THS)
    # ---------------- SINA
    for node in ["etf_hq_fund", "lof_hq_fund", "close_fund"]:
        probe("SN-01", "base", node, sina_list(node), headers=H_SINA)
    for sym in ["sh510300", "sz159915"]:
        probe("SN-02", "base", sym, sina_hist(sym), headers=H_SINA)
    # ---------------- EASTMONEY
    for c in ["110022", "000198"]:
        probe("EM-01", "base", c,
              "https://fund.eastmoney.com/pingzhongdata/%s.js?v=%d" % (c, int(time.time() * 1000)),
              headers=H_EM)
    for c in ["110022", "000198"]:
        probe("EM-02", "base", c,
              "https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=%s&page=1&per=10"
              "&sdate=2026-12-01&edate=2026-12-04" % c, headers=H_EM)
    for c in S_EST:
        probe("EM-03", "base", c, em_est(c), headers=H_EM)
    probe("EM-03", "base", "batch8", em_est_batch(S_EST), headers=H_EM)
    probe("EM-03b", "base", "batch8_alt", em_est_batch(S_EST).replace(
        "fundcomapi.tiantianfunds.com", "fundcomapi.eastmoney.com"), headers=H_EM)


def refetch():
    """只重抓被 64KiB 截断过的长响应（TX-03 / THS-01）。"""
    for c in ["110022", "040046"]:
        probe("TX-03", "full", c,
              "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/%s.js" % c,
              headers=H_TX)
    for cat, date in [("zqx", "0"), ("gpx", "0"), ("zqx", "2026-12-04")]:
        probe("THS-01", "full", "%s_%s" % (cat, date),
              "https://fund.10jqka.com.cn/data/Net/info/%s_rate_desc_%s_0_1_9999_0_0_0_jsonp_g.html"
              % (cat, date), headers=H_THS)


def estimate(tag):
    for c in S_EST:
        probe("TX-05", tag, c,
              "https://web.ifzq.gtimg.cn/fund/newfund/fundSsgz/getSsgz?app=web&symbol=jj%s&_=%d"
              % (c, int(time.time() * 1000)), headers=H_TX)
    probe("EM-03", tag, "batch8", em_est_batch(S_EST), headers=H_EM)
    probe("EM-03b", tag, "batch8_alt", em_est_batch(S_EST).replace(
        "fundcomapi.tiantianfunds.com", "fundcomapi.eastmoney.com"), headers=H_EM)
    for c in S_EST[:4]:
        probe("EM-03", tag + "_one", c, em_est(c), headers=H_EM)


def eid_url(code, start, length):
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", str(start)), ("iDisplayLength", str(length))]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"),
              ("fundType", ""), ("fundCompanyShortName", ""),
              ("fundCode", code), ("fundName", ""),
              ("startDate", "2026-12-01"), ("endDate", "2026-12-04")]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


def sina_list(node):
    cb = "IO.XSRV2.CallbackList['da_yPT46_Ll7K6WD']"
    path = urllib.parse.quote(cb, safe="")
    q = urllib.parse.urlencode({"page": "1", "num": "100", "sort": "symbol", "asc": "0",
                                "node": node, "[object HTMLDivElement]": "qvvne"})
    return ("https://vip.stock.finance.sina.com.cn/quotes_service/api/jsonp.php/%s/"
            "Market_Center.getHQNodeDataSimple?%s" % (path, q))


def sina_hist(sym):
    return "https://finance.sina.com.cn/realstock/company/%s/hisdata_klc2/klc_kl.js" % sym


def em_est_batch(codes):
    q = urllib.parse.urlencode({
        "FCODES": ",".join(codes),
        "FIELDS": "FCODE,SHORTNAME,GSZZL,GZTIME,GSZ,NAV,PDATE"}, safe=",")
    return "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?" + q


def em_est(code):
    q = urllib.parse.urlencode({
        "FCODES": code,
        "FIELDS": "FCODE,SHORTNAME,GSZZL,GZTIME,GSZ,NAV,PDATE"})
    return "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?" + q


def summary():
    rows = [json.loads(l) for l in open(PCAP, encoding="utf-8")]
    print("requests:", len(rows))
    ids = {}
    for r in rows:
        ids.setdefault(r["endpoint_id"], 0)
        ids[r["endpoint_id"]] += 1
    for k in sorted(ids):
        print("  %-9s %d" % (k, ids[k]))


def noref():
    """去掉 Referer/X-Requested-With 复测，判断是否隐含防盗链。"""
    probe("TX-01", "noref", "110022", "https://qt.gtimg.cn/?q=jj110022")
    probe("DJ-01", "noref", "110022", url_dj("/djapi/fund/110022"))
    probe("EM-03", "noref", "110022", em_est("110022"))
    probe("THS-01", "noref", "gpx_0",
          "https://fund.10jqka.com.cn/data/Net/info/gpx_rate_desc_0_0_1_9999_0_0_0_jsonp_g.html")
    probe("SN-01", "noref", "etf_hq_fund", sina_list("etf_hq_fund"))
    probe("EID-01", "noref", "110022_p1", eid_url("110022", 0, 10), allow_redirects=False)


def refetch2():
    """重抓 baseline 时被旧 64KiB 上限截断的 EM-01 pingzhongdata。"""
    for c in ["110022", "000198", "161725"]:
        probe("EM-01", "full", c,
              "https://fund.eastmoney.com/pingzhongdata/%s.js?v=%d" % (c, int(time.time() * 1000)),
              headers=H_EM)


def variants():
    """补充复测：EM-02 参数变体、EM-02 对照(api.fund.eastmoney.com/lsjz)、
    EID 更宽日期窗口、TX-03 LOF 样本、THS 第三个日期。"""
    probe("EM-02", "var", "no_dates",
          "https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=110022&page=1&per=10",
          headers=H_EM)
    probe("EM-02", "var", "per20_dates",
          "https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=110022&page=1&per=20"
          "&sdate=2026-12-01&edate=2026-12-04", headers=H_EM)
    probe("EM-02", "var", "sdate_only",
          "https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=110022&page=1&per=10"
          "&sdate=2026-12-01", headers=H_EM)
    probe("EM-02", "var", "rt_cache",
          "https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code=110022&page=1&per=10"
          "&sdate=2026-12-01&edate=2026-12-04&rt=0.123456", headers=H_EM)
    probe("EM-02b", "var", "lsjz_api",
          "https://api.fund.eastmoney.com/f10/lsjz?callback=jQuery1&fundCode=110022"
          "&pageIndex=1&pageSize=20&startDate=&endDate=&_=%d" % int(time.time() * 1000),
          headers=dict(H_EM, Referer="https://fundf10.eastmoney.com/jjjz_110022.html"))
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", "0"), ("iDisplayLength", "30")]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"),
              ("fundType", ""), ("fundCompanyShortName", ""),
              ("fundCode", "110022"), ("fundName", ""),
              ("startDate", "2026-11-01"), ("endDate", "2026-12-04")]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    probe("EID-01", "var", "wide_window",
          "http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
          + urllib.parse.quote(ao), headers=H_EID, allow_redirects=False)
    probe("TX-03", "full", "161725",
          "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/161725.js",
          headers=H_TX)
    for cat, date in [("zqx", "2026-12-03"), ("gpx", "2026-12-04")]:
        probe("THS-01", "full", "%s_%s" % (cat, date),
              "https://fund.10jqka.com.cn/data/Net/info/%s_rate_desc_%s_0_1_9999_0_0_0_jsonp_g.html"
              % (cat, date), headers=H_THS)


COV_ETF = ["510050", "510300", "510500", "159915", "159919", "159920", "588000",
           "512880", "512690", "159949", "512100", "159845", "510880", "512800"]


def _ths_codes(n=60):
    import glob, re
    codes = set()
    for path in sorted(glob.glob(os.path.join(EVID, "THS-01", "*.body"))):
        try:
            txt = open(path, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        codes.update(re.findall(r'"f(\d{6})"', txt))
    ordered = sorted(codes)
    if not ordered:
        return []
    stride = max(1, len(ordered) // n)
    return ordered[::stride][:n]


def coverage(tag="cov"):
    """EM-03 覆盖率的量化：混合样本里有多少只真的带 GSZ/GSZZL。"""
    codes = _ths_codes(60) + COV_ETF
    probe("EM-03", tag, "mixed%d" % len(codes), em_est_batch(codes), headers=H_EM)
    if tag != "cov":
        return
    probe("EM-03", tag, "page_200",
          "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?"
          + urllib.parse.urlencode({"FCODES": "110022", "FIELDS": "FCODE,GSZ,GZTIME",
                                    "pageIndex": "1", "pageSize": "200"}),
          headers=H_EM)

def coverage_bond(n=200):
    """主动债基 vs 债券指数基金的估值覆盖率（按 200 只分层抽样）。"""
    codes = _ths_codes(n)
    probe("EM-03", "cov2", "bond%d" % len(codes), em_est_batch(codes), headers=H_EM)

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "baseline"
    if cmd == "baseline":
        baseline()
    elif cmd == "refetch":
        refetch()
    elif cmd == "noref":
        noref()
    elif cmd == "refetch2":
        refetch2()
    elif cmd == "variants":
        variants()
    elif cmd == "estimate":
        estimate(sys.argv[2] if len(sys.argv) > 2 else "T1")
    elif cmd == "coverage3":
        coverage("cov3")
    elif cmd == "coverage_bond":
        coverage_bond()
    elif cmd == "coverage":
        coverage()
    elif cmd == "summary":
        summary()
    else:
        print(__doc__)

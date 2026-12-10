#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 pcap.jsonl + evidence/*.body 归约成 api_test_results.json（只读，不改业务代码）。

用法:
    python analyze.py            # 生成 api_test_results.json 并打印汇总
"""
import datetime as dt
import json
import os
import re

BASE = os.path.dirname(os.path.abspath(__file__))
PCAP = os.path.join(BASE, "pcap.jsonl")
OUT = os.path.join(BASE, "api_test_results.json")
CN = dt.timezone(dt.timedelta(hours=8))

REF_DAY = dt.date(2026, 12, 7)   # 实测时点最新已披露净值日（TX-01/TX-03/DJ-01/EM-02b 一致）
AUDIT_DAY = dt.date(2026, 12, 8)
WINDOW = [dt.date(2026, 12, 1), dt.date(2026, 12, 2), dt.date(2026, 12, 3), dt.date(2026, 12, 4)]


def load_rows():
    rows = []
    with open(PCAP, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def body_bytes(rec):
    p = rec.get("sample_response_path")
    if not p:
        return b""
    full = os.path.join(BASE, p.replace("/", os.sep))
    if not os.path.exists(full):
        return b""
    with open(full, "rb") as fh:
        return fh.read()


def decode(b):
    for enc in ("utf-8", "gbk", "gb18030"):
        try:
            return b.decode(enc), enc
        except Exception:
            continue
    return b.decode("utf-8", "replace"), "utf-8*"


def latest(rows, eid, sample=None, tag=None):
    cand = [r for r in rows if r["endpoint_id"] == eid
            and (sample is None or r["sample"] == sample)
            and (tag is None or r["tag"] == tag)]
    return cand[-1] if cand else None


def latest_body(rows, eid, sample=None, tag=None):
    rec = latest(rows, eid, sample, tag)
    if not rec:
        return None, ""
    text, enc = decode(body_bytes(rec))
    return rec, text


def day(s):
    s = (s or "").strip()
    m = re.match(r"^(\d{4})-?(\d{2})-?(\d{2})", s)
    if not m:
        return None
    return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))


def lag_days(d):
    if not d or d >= REF_DAY:
        return 0
    cur, n = d, 0
    while cur < REF_DAY:
        cur += dt.timedelta(days=1)
        if cur.weekday() < 5:
            n += 1
    return n


def sess(rec):
    t = (rec.get("ts_cn") or "")[11:19]
    if not t:
        return "unknown"
    hh, mm = int(t[0:2]), int(t[3:5])
    m = hh * 60 + mm
    if 9 * 60 + 30 <= m <= 11 * 60 + 30 or 13 * 60 <= m <= 15 * 60:
        return "trading"
    if 9 * 60 + 15 <= m < 9 * 60 + 30:
        return "pre_open"
    return "closed"


def js_array(text, var):
    i = text.index(var)
    s = text[i:]
    a = s.index("[")
    depth = 0
    end = None
    instr = False
    esc = False
    for k in range(a, len(s)):
        c = s[k]
        if instr:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                instr = False
            continue
        if c == '"':
            instr = True
        elif c == "[":
            depth += 1
        elif c == "]":
            depth -= 1
            if depth == 0:
                end = k
                break
    if end is None:
        return None
    return json.loads(s[a:end + 1])


def jsonp(text):
    a = text.find("{")
    b = text.rfind("}")
    if a < 0 or b <= a:
        return None
    return json.loads(text[a:b + 1])


def _mins(times):
    """把 ["2026-12-08 09:38", ...] 解析成最大-最小分钟数；解析不出返回 None。"""
    vals = []
    for t in times or []:
        m = re.search(r"(\d{1,2}):(\d{2})", str(t))
        if m:
            vals.append(int(m.group(1)) * 60 + int(m.group(2)))
    if len(vals) < 2:
        return None
    return max(vals) - min(vals)


def srec(rec, detail, ok=True):
    return {
        "sample": rec["sample"],
        "tag": rec["tag"],
        "url": rec.get("request_url"),
        "http_status": rec.get("http_status"),
        "bytes": rec.get("bytes"),
        "latency_ms": rec.get("latency_ms"),
        "probed_at_cn": rec.get("ts_cn"),
        "session": sess(rec),
        "ok": ok,
        "detail": detail,
    }


# ------------------------------------------------------------------ 腾讯
def tencent_nav(rows, eid):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == eid]:
        text, enc = decode(body_bytes(rec))
        hits = re.findall(r'v_jj(\d+)="([^"]*)"', text)
        none_match = 'v_pv_none_match' in text
        if hits:
            code, payload = hits[0]
            f = payload.split("~")
            detail = {
                "code": code,
                "encoding": enc,
                "name": f[1] if len(f) > 1 else None,
                "unit_nav": f[5] if len(f) > 5 else None,
                "acc_nav": f[6] if len(f) > 6 else None,
                "growth_pct": f[7] if len(f) > 7 else None,
                "nav_date": f[8] if len(f) > 8 else None,
                "raw_fields": len(f),
            }
            out.append(srec(rec, detail, True))
        elif none_match:
            out.append(srec(rec, {"no_match": True, "body_head": text[:60]}, False))
        else:
            out.append(srec(rec, {"schema": "unexpected", "body_head": text[:80]}, False))
    return out


def tencent_history(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "TX-03"]:
        text, enc = decode(body_bytes(rec))
        try:
            j = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:80]}, False))
            continue
        data = j.get("data") or []
        detail = {
            "code": j.get("code"),
            "name": j.get("name"),
            "encoding": enc,
            "rows": len(data),
            "first": data[0] if data else None,
            "last": data[-1] if data else None,
            "first_date": data[0][0] if data else None,
            "last_date": data[-1][0] if data else None,
        }
        out.append(srec(rec, detail, bool(data)))
    return out


def tencent_hint(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "TX-04"]:
        text, enc = decode(body_bytes(rec))
        m = re.match(r'v_hint="([^"]*)"', text)
        if not m:
            out.append(srec(rec, {"schema": "unexpected", "body_head": text[:80]}, False))
            continue
        f = m.group(1).split("~")
        out.append(srec(rec, {
            "encoding": enc,
            "market": f[0] if f else None,
            "code": f[1] if len(f) > 1 else None,
            "name": f[2].encode("utf-8").decode("unicode_escape") if len(f) > 2 and "\\u" in f[2] else (f[2] if len(f) > 2 else None),
            "segments": len(f),
        }, True))
    return out


def tencent_estimate(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "TX-05"]:
        text, _ = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception:
            out.append(srec(rec, {"schema": "unexpected", "body_head": text[:80]}, False))
            continue
        out.append(srec(rec, {
            "code": j.get("code"),
            "msg": j.get("msg"),
            "data_rows": len(j.get("data") or []),
            "body": text.strip(),
            "session": sess(rec),
        }, False))
    return out



# ------------------------------------------------------------------ 雪球 / 蛋卷
def dj_generic(rows, eid, pick):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == eid]:
        text, enc = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:100]}, False))
            continue
        detail = {"encoding": enc, "result_code": j.get("result_code"),
                  "message": j.get("message"), "top_keys": sorted(list(j.keys()))[:8]}
        data = j.get("data")
        detail.update(pick(data) if callable(pick) else {})
        ok = j.get("result_code") == 0
        out.append(srec(rec, detail, ok))
    return out


def dj01(rows):
    def pick(data):
        d = data or {}
        fd = d.get("fund_derived") or {}
        info = d.get("fund_info") or {}
        return {
            "fund_derived_keys": sorted(list(fd.keys()))[:14],
            "unit_nav": fd.get("unit_nav"),
            "unit_acc_nav": fd.get("unit_acc_nav"),
            "nav_grtd": fd.get("nav_grtd"),
            "end_date": fd.get("end_date"),
            "fund_name": info.get("fund_name") or d.get("fund_name"),
            "derived_rows": len(d.get("fund_nav_growth") or []),
        }
    return dj_generic(rows, "DJ-01", pick)


def dj02(rows):
    def pick(data):
        d = data or {}
        pos = d.get("fund_position") or {}
        return {
            "keys": sorted(list(d.keys()))[:12],
            "company_len": len(d.get("fund_company") or ""),
            "position_source": pos.get("source") if isinstance(pos, dict) else None,
            "position_enddate_ts": pos.get("enddate") if isinstance(pos, dict) else None,
        }
    return dj_generic(rows, "DJ-02", pick)


def dj03(rows):
    def pick(data):
        d = data or {}
        items = d.get("items") or []
        return {"items": len(items), "first": items[0] if items else None,
                "last": items[-1] if items else None}
    return dj_generic(rows, "DJ-03", pick)


def dj04(rows):
    def pick(data):
        pts = (data or {}).get("fund_nav_growth") or []
        return {"points": len(pts), "first": pts[0] if pts else None,
                "last": pts[-1] if pts else None}
    return dj_generic(rows, "DJ-04", pick)


def dj05(rows):
    def pick(data):
        lst = (data or {}).get("annual_performance_list") or []
        return {"periods": len(lst), "periods_names": [x.get("period_time") for x in lst][:8],
                "first": lst[0] if lst else None}
    return dj_generic(rows, "DJ-05", pick)


def dj06(rows):
    def pick(data):
        d = data or {}
        return {"asset_source_date": d.get("source"),
                "stock_percent": d.get("stock_percent"), "cash_percent": d.get("cash_percent"),
                "bond_percent": d.get("bond_percent"), "other_percent": d.get("other_percent"),
                "stock_list_rows": len(d.get("stock_list") or [])}
    return dj_generic(rows, "DJ-06", pick)


def dj07(rows):
    def pick(data):
        items = (data or {}).get("items") or []
        return {"managers": len(items),
                "names": [x.get("name") for x in items][:5],
                "first_keys": sorted(list(items[0].keys()))[:12] if items else []}
    return dj_generic(rows, "DJ-07", pick)


def dj08(rows):
    def pick(data):
        return {"keys": sorted(list((data or {}).keys()))[:12],
                "buy_query_date": (data or {}).get("buy_query_date"),
                "buy_confirm_date": (data or {}).get("buy_confirm_date"),
                "sale_confirm_date": (data or {}).get("sale_confirm_date")}
    return dj_generic(rows, "DJ-08", pick)


def dj09(rows):
    def pick(data):
        d = data or {}
        return {"fd_code": d.get("fd_code"), "end_date": d.get("end_date"),
                "unit_nav": d.get("unit_nav"), "unit_acc_nav": d.get("unit_acc_nav"),
                "nav_grtd": d.get("nav_grtd"), "nav_grl1w": d.get("nav_grl1w"),
                "nav_grl1y": d.get("nav_grl1y"), "srank_l1m": d.get("srank_l1m"),
                "keys": len(d)}
    return dj_generic(rows, "DJ-09", pick)


# ------------------------------------------------------------------ 证监会电子披露
def eid01(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "EID-01"]:
        text, enc = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:120]}, False))
            continue
        aa = j.get("aaData") or []
        dates = sorted({x.get("valuationDate") for x in aa if x.get("valuationDate")})
        detail = {
            "encoding": enc,
            "iTotalRecords": j.get("iTotalRecords"),
            "rows": len(aa),
            "dates": {"n": len(dates), "min": dates[0] if dates else None,
                      "max": dates[-1] if dates else None},
            "first_row": {k: aa[0].get(k) for k in
                          ("code", "shortName", "valuationDate", "shareNetValue",
                           "totalNetValue", "gainPer")} if aa else None,
            "page_size": 10 if rec["sample"].endswith("p1") or rec["sample"].endswith("p2") else 30,
        }
        out.append(srec(rec, detail, bool(aa)))
    return out


# ------------------------------------------------------------------ 同花顺
def ths01(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "THS-01"]:
        text, enc = decode(body_bytes(rec))
        try:
            j = jsonp(text)
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:100]}, False))
            continue
        info = ((j.get("data") or {}).get("info") or {}) if j else {}
        data = ((j.get("data") or {}).get("data") or {}) if j else {}
        nd = {}
        null_net = 0
        for k, v in data.items():
            d = v.get("newdate")
            nd[d] = nd.get(d, 0) + 1
            if not v.get("net"):
                null_net += 1
        top = sorted(nd.items(), key=lambda x: -x[1])[:3]
        detail = {
            "encoding": enc,
            "wrapper": text[:2],
            "info": info,
            "rows": len(data),
            "newdate_top": top,
            "net_null_rows": null_net,
            "first_keys": sorted(list(next(iter(data.values())).keys()))[:18] if data else [],
            "sample_row": next(iter(data.values())) if data else None,
        }
        out.append(srec(rec, detail, bool(data)))
    return out


# ------------------------------------------------------------------ 新浪
def sn01(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "SN-01"]:
        text, enc = decode(body_bytes(rec))
        try:
            j = jsonp(text)
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:100]}, False))
            continue
        arr = j if isinstance(j, list) else (j.get("result") or [])
        traded = [x for x in arr if x.get("trade") and str(x.get("trade")) not in ("0.000", "0")]
        detail = {
            "encoding": enc,
            "rows": len(arr),
            "traded_rows": len(traded),
            "first": arr[0] if arr else None,
            "ticktime_set": sorted({x.get("ticktime") for x in arr})[:3],
            "state_set": sorted({x.get("state") for x in arr})[:6],
        }
        out.append(srec(rec, detail, bool(arr)))
    return out


def sn02(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "SN-02"]:
        text, enc = decode(body_bytes(rec))
        probe = {
            "encoding": enc,
            "chars": len(text),
            "head": text[:160],
            "has_klc_literal": "KLC_" in text or "klc" in text[:200].lower(),
            "has_binary_escape": "\\\\x" in text[:5000],
        }
        out.append(srec(rec, probe, False))
    return out



# ------------------------------------------------------------------ 东方财富
def em01(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "EM-01"]:
        text, enc = decode(body_bytes(rec))
        detail = {"encoding": enc, "chars": len(text),
                  "vars_present": [v for v in ("Data_netWorthTrend", "Data_ACWorthTrend",
                                               "Data_millionCopiesIncome",
                                               "Data_sevenDaysYearIncome", "Data_grandTotal",
                                               "syl_1n", "fS_name", "fS_code") if v in text]}
        if "Data_netWorthTrend" in text:
            try:
                arr = js_array(text, "Data_netWorthTrend")
                last = arr[-1] if arr else None
                detail.update({
                    "points": len(arr) if arr else 0,
                    "first": arr[0] if arr else None,
                    "last": last,
                    "last_date": dt.datetime.fromtimestamp(last["x"] / 1000, CN).date().isoformat() if last else None,
                })
                if "Data_ACWorthTrend" in text:
                    acc = js_array(text, "Data_ACWorthTrend")
                    detail["acc_points"] = len(acc) if acc else 0
                    detail["acc_last"] = acc[-1] if acc else None
            except Exception as exc:
                detail["parse_error"] = str(exc)[:150]
        out.append(srec(rec, detail, "points" in detail and detail.get("points") > 0))
    return out


def em02(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "EM-02"]:
        text, enc = decode(body_bytes(rec))
        has_content = "content" in text and "apidata" in text
        detail = {"encoding": enc, "chars": len(text), "body": text.strip()[:80],
                  "has_content_key": has_content,
                  "records": None}
        m = re.search(r"records:(\d+)", text)
        if m:
            detail["records"] = int(m.group(1))
        out.append(srec(rec, detail, False))
    return out


def em02b(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"] == "EM-02b"]:
        text, enc = decode(body_bytes(rec))
        try:
            j = jsonp(text)
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:100]}, False))
            continue
        lst = ((j or {}).get("Data") or {}).get("LSJZList") or []
        detail = {"encoding": enc, "rows": len(lst),
                  "total_count": ((j or {}).get("TotalCount")),
                  "first": lst[0] if lst else None,
                  "last": lst[-1] if lst else None}
        out.append(srec(rec, detail, bool(lst)))
    return out


def em03(rows):
    out = []
    for rec in [r for r in rows if r["endpoint_id"].startswith("EM-03")]:
        text, enc = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception as exc:
            out.append(srec(rec, {"parse_error": str(exc)[:120], "body_head": text[:100]}, False))
            continue
        data = j.get("data") or []
        rows_out = []
        for x in data:
            rows_out.append({k: x.get(k) for k in
                             ("FCODE", "SHORTNAME", "NAV", "GZTIME", "GSZZL", "GSZ", "PDATE")})
        today_tag = AUDIT_DAY.isoformat()
        intraday = [x for x in data if str(x.get("GZTIME") or "").startswith(today_tag)]
        kw = ("指数", "ETF", "联接", "LOF")
        idx = [x for x in data if any(k in (x.get("SHORTNAME") or "") for k in kw)]
        act = [x for x in data if not any(k in (x.get("SHORTNAME") or "") for k in kw)]
        times = sorted({str(x.get("GZTIME")) for x in intraday})
        detail = {"encoding": enc, "endpoint_host": "tiantianfunds" if rec["endpoint_id"] == "EM-03" else "eastmoney",
                  "total_count": j.get("totalCount"), "success": j.get("success"),
                  "error_code": j.get("errorCode"),
                  "rows": len(data),
                  "with_estimate": len([x for x in data if x.get("GSZ") is not None]),
                  "without_estimate": len([x for x in data if x.get("GSZ") is None]),
                  "intraday_rows": len(intraday),
                  "intraday_ratio": round(len(intraday) / len(data), 3) if data else None,
                  "intraday_times": times[:6],
                  "intraday_time_span_min": _mins(times),
                  "index_like_rows": len(idx),
                  "index_like_with_est": len([x for x in idx if x.get("GSZ") is not None]),
                  "active_rows": len(act),
                  "active_with_est": len([x for x in act if x.get("GSZ") is not None]),
                  "gztime_set": sorted({str(x.get("GZTIME")) for x in data})[:8],
                  "samples": rows_out}
        out.append(srec(rec, detail, bool(data)))
    return out


# ------------------------------------------------------------------ 交叉核对
def cross_source(rows):
    """同一基金同一日期的净值在不同源之间的一致性。"""
    vals = {}

    def put(src, code, d, unit, pct=None, extra=None):
        if not d:
            return
        key = "%s|%s" % (code, d)
        vals.setdefault(key, {})[src] = {"unit_nav": unit, "growth_pct": pct, "extra": extra}

    for rec in [r for r in rows if r["endpoint_id"] == "TX-01"]:
        text, _ = decode(body_bytes(rec))
        for code, payload in re.findall(r'v_jj(\d+)="([^"]*)"', text):
            f = payload.split("~")
            if len(f) > 8:
                put("TX-01", code, day(f[8]), f[5], f[7])
    for rec in [r for r in rows if r["endpoint_id"] == "TX-02"]:
        text, _ = decode(body_bytes(rec))
        for code, payload in re.findall(r'v_jj(\d+)="([^"]*)"', text):
            f = payload.split("~")
            if len(f) > 8:
                put("TX-02", code, day(f[8]), f[5], f[7])
    for rec in [r for r in rows if r["endpoint_id"] == "DJ-01"]:
        text, _ = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception:
            continue
        fd = ((j.get("data") or {}).get("fund_derived") or {})
        put("DJ-01", rec["sample"], day(fd.get("end_date")), fd.get("unit_nav"), fd.get("nav_grtd"))
    for rec in [r for r in rows if r["endpoint_id"] == "DJ-09"]:
        text, _ = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception:
            continue
        d = j.get("data") or {}
        put("DJ-09", d.get("fd_code") or rec["sample"], day(d.get("end_date")),
            d.get("unit_nav"), d.get("nav_grtd"))
    for rec in [r for r in rows if r["endpoint_id"] == "EM-02b"]:
        text, _ = decode(body_bytes(rec))
        try:
            j = jsonp(text)
        except Exception:
            continue
        for x in ((j.get("Data") or {}).get("LSJZList") or [])[:5]:
            put("EM-02b", "110022", day(x.get("FSRQ")), x.get("DWJZ"), x.get("JZZZL"))
    for rec in [r for r in rows if r["endpoint_id"] == "TX-03" and r["tag"] in ("base", "full")]:
        text, _ = decode(body_bytes(rec))
        try:
            j = json.loads(text[text.index("{"):text.rindex("}") + 1])
        except Exception:
            continue
        for x in (j.get("data") or [])[-5:]:
            put("TX-03", rec["sample"], day(x[0]), x[1])
    for rec in [r for r in rows if r["endpoint_id"] == "EM-01" and r["tag"] == "full"]:
        text, _ = decode(body_bytes(rec))
        if "Data_netWorthTrend" not in text:
            continue
        try:
            arr = js_array(text, "Data_netWorthTrend")
        except Exception:
            continue
        for x in arr[-3:]:
            put("EM-01", rec["sample"],
                dt.datetime.fromtimestamp(x["x"] / 1000, CN).date(), x.get("y"), x.get("equityReturn"))
    for rec in [r for r in rows if r["endpoint_id"] == "EM-03" and r["tag"] == "base"]:
        text, _ = decode(body_bytes(rec))
        try:
            j = json.loads(text)
        except Exception:
            continue
        for x in j.get("data") or []:
            put("EM-03", x.get("FCODE"), day(x.get("PDATE")), x.get("NAV"))

    out = []
    for key in sorted(vals):
        code, d = key.split("|")
        srcs = vals[key]
        if len(srcs) < 2:
            continue
        units = {s: v["unit_nav"] for s, v in srcs.items() if v["unit_nav"] not in (None, "")}
        pcts = {s: v["growth_pct"] for s, v in srcs.items() if v["growth_pct"] not in (None, "")}
        try:
            uvals = [float(x) for x in units.values()]
            u_spread = round(max(uvals) - min(uvals), 6)
        except Exception:
            u_spread = None
        try:
            pvals = [float(x) for x in pcts.values()]
            p_spread = round(max(pvals) - min(pvals), 4)
        except Exception:
            p_spread = None
        out.append({"code": code, "nav_date": d, "sources": sorted(srcs),
                    "unit_nav": srcs, "unit_nav_spread": u_spread,
                    "growth_pct": srcs, "growth_pct_spread": p_spread})
    return out



# ------------------------------------------------------------------ 端点元数据
META = [
    ("TX-01", "腾讯基金净值（单码 v_jj）", "nav_latest",
     "https://qt.gtimg.cn/?q=jj{code}", "腾讯财经 qt.gtimg.cn", "腾讯自采（与天天基金/雪球数值一致，非同一主机）"),
    ("TX-02", "腾讯基金净值（多码批量）", "nav_latest",
     "https://qt.gtimg.cn/?q=jj{c1},jj{c2},...", "腾讯财经 qt.gtimg.cn", "同 TX-01（同主机同格式，批量形态）"),
    ("TX-03", "腾讯基金历史净值（年内全量 JS）", "nav_history",
     "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/{code}.js", "腾讯财经 stockjs", "腾讯自采"),
    ("TX-04", "腾讯证券代码/名称联想", "metadata",
     "https://smartbox.gtimg.cn/s3/?v=2&t=all&q={kw}", "腾讯财经 smartbox", "腾讯自采"),
    ("TX-05", "腾讯基金盘中估值（涨跌幅估算）", "estimate",
     "https://web.ifzq.gtimg.cn/fund/newfund/fundSsgz/getSsgz?app=web&symbol=jj{code}", "腾讯财经 ifzq", "腾讯自采"),
    ("DJ-01", "蛋卷基金详情（含 fund_derived 最新净值）", "nav_latest",
     "https://danjuanapp.com/djapi/fund/{code}", "雪球蛋卷（301→danjuanfunds.com）", "雪球自采+基金公司披露"),
    ("DJ-02", "蛋卷基金档案/公司/持仓文本", "metadata",
     "https://danjuanapp.com/djapi/fund/detail/{code}", "雪球蛋卷", "雪球自采"),
    ("DJ-03", "蛋卷净值分页历史", "nav_history",
     "https://danjuanapp.com/djapi/fund/nav/history/{code}?page=1&size=10", "雪球蛋卷", "雪球自采"),
    ("DJ-04", "蛋卷收益曲线（含基准/同类对比）", "nav_history",
     "https://danjuanapp.com/djapi/fund/growth/{code}?day=ty", "雪球蛋卷", "雪球自采"),
    ("DJ-05", "蛋卷阶段业绩/最大回撤", "analytics",
     "https://danjuanapp.com/djapi/fundx/base/fund/achievement/{code}", "雪球蛋卷", "雪球自采"),
    ("DJ-06", "蛋卷资产配置（股票/债券/现金占比）", "holdings",
     "https://danjuanapp.com/djapi/fundx/base/fund/record/asset/percent?fund_code={code}", "雪球蛋卷", "基金季报（source 字段给截止日）"),
    ("DJ-07", "蛋卷基金经理列表", "metadata",
     "https://danjuanapp.com/djapi/fundx/base/fund/record/manager/list?fund_code={code}&post_status=1", "雪球蛋卷", "基金公司披露"),
    ("DJ-08", "蛋卷申购/赎回确认日（交易规则）", "metadata",
     "https://danjuanapp.com/djapi/fund/order/v2/trade_date?fd_code={code}", "雪球蛋卷", "雪球自算"),
    ("DJ-09", "蛋卷派生指标（区间收益/排名）", "analytics",
     "https://danjuanapp.com/djapi/fund/derived/{code}", "雪球蛋卷", "雪球自算"),
    ("EID-01", "证监会电子披露-公募净值（官方）", "nav_history",
     "http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData=[...]", "证监会 eid.csrc.gov.cn", "官方披露原文"),
    ("THS-01", "同花顺分类批量净值（JSONP 全市场）", "nav_snapshot",
     "https://fund.10jqka.com.cn/data/Net/info/{cat}_rate_desc_{date}_0_1_9999_0_0_0_jsonp_g.html", "同花顺 fund.10jqka.com.cn", "同花顺自采（来源未标注）"),
    ("SN-01", "新浪场内基金行情（ETF/LOF/封基）", "quote",
     "https://vip.stock.finance.sina.com.cn/quotes_service/api/jsonp.php/{cb}/Market_Center.getHQNodeDataSimple?node={node}", "新浪财经", "交易所行情"),
    ("SN-02", "新浪个股/基金 K 线（压缩 JS）", "quote_history",
     "https://finance.sina.com.cn/realstock/company/{sym}/hisdata_klc2/klc_kl.js", "新浪财经", "交易所行情"),
    ("EM-01", "东财基金档案 pingzhongdata.js（全量净值序列）", "nav_history",
     "https://fund.eastmoney.com/pingzhongdata/{code}.js", "东方财富 fund.eastmoney.com", "东财自采"),
    ("EM-02", "东财 F10 历史净值 DataApi（任务书给的老接口）", "nav_history",
     "https://fundf10.eastmoney.com/F10DataApi.aspx?type=lsjz&code={code}", "东方财富 fundf10", "东财自采"),
    ("EM-02b", "东财 api.fund lsjz（项目在用接口，作为 EM-02 对照）", "nav_history",
     "https://api.fund.eastmoney.com/f10/lsjz?fundCode={code}&pageIndex=1&pageSize=20", "东方财富 api.fund", "东财自采"),
    ("EM-03", "东财基金估值 FundValuationLast（含 GSZ/GSZZL）", "estimate",
     "https://fundcomapi.tiantianfunds.com/mm/newCore/FundValuationLast?FCODES={codes}", "东方财富天天基金", "东财自算估值"),
]

VERDICT = {
    "TX-01": ("PASS", "110022/000001/005827/161725/001632/510300/159915/040046 均返回 unit_nav/acc_nav/growth_pct/nav_date，nav_date=2026-12-07（最新交易日）；非法代码 999999 返回 v_pv_none_match 而非报错。"),
    "TX-02": ("PASS", "三码批量 q=jj110022,jj000001,jj161725 单请求返回 3 段 v_jj 记录，字段与单码一致。"),
    "TX-03": ("PASS", "110022 返回 3929 行（20100827→20261207），161725 2801 行（20150529→20261207），040046 3226 行末 20261204（QDII 披露滞后 2 个交易日）；000198 货基 data 为空、999999 HTTP 404。"),
    "TX-04": ("PASS", "v_hint 返回 市场~代码~名称~拼音缩写~类型，'易方达消费'/'110022'/'161725' 均可命中；中文为 \\u 转义需本地解码。"),
    "TX-05": ("BLOCKED", "全部 8 个样本 HTTP 200 但 body 仅 47B：{\"code\":21,\"msg\":\"interface offline\",\"data\":[]}——上游业务层关停，非网络/鉴权问题；09:19（盘前）与 09:35 后（盘中）两次采样结果相同。"),
    "DJ-01": ("PARTIAL", "110022/161725 返回 fund_derived.unit_nav=3.0980/nav_grtd=2.9236/end_date=2026-12-07；000198（货基）返回 {\"result_code\":600001,\"message\":\"用户数据不存在\"}，货基不在覆盖范围。"),
    "DJ-02": ("PASS", "返回基金公司介绍、持仓明细、基金经理等结构化字段；中文为 GBK 编码，需按 GBK 解码。"),
    "DJ-03": ("PASS", "items 分页返回 date/nav/percentage/value，最新 2026-12-07 nav=3.0980。"),
    "DJ-04": ("PASS", "fund_nav_growth 返回自年初起的逐日 nav/percentage/value/than_value（基准）/performance_value（同类），34KB。"),
    "DJ-05": ("PASS", "annual_performance_list 返回成立以来/近一年/自然年各期自收益率与基准、最大回撤、排名。"),
    "DJ-06": ("PASS", "股票 90.45%%/现金 6.59%%/债券 2.04%%，data.source=2026-09-30（季报口径，滞后属正常披露节奏）。"),
    "DJ-07": ("PASS", "items 返回基金经理姓名/从业年限/任职日期/任职回报/管理规模。"),
    "DJ-08": ("PASS", "返回申购/赎回确认日与截止时点（buy_query_date 12-10、sale_query_date '12-11 12:00前'），可用于 T+N 语义校验。"),
    "DJ-09": ("PASS", "返回 unit_nav/unit_acc_nav/nav_grtd 与 nav_grl1w…nav_grbase、srank_l1m 78/1148 等区间收益与排名。"),
    "EID-01": ("STALE", "接口可用（宽窗口 25 行，valuationDate 2026-11-02…2026-12-04，shareNetValue 3.010 @12-04），但最新日期为 2026-12-04，落后 TX/DJ/EM 已披露的 2026-12-07 一个交易日；窄窗口（12-01~12-04）只有 7 行，第 2 页即空，分页语义正常。"),
    "THS-01": ("PARTIAL", "单类 6.0-6.2MB/7800+ 行可解析，info 给 count/up/down/ping/star/end；但 date 参数语义不确定：date=2026-12-04 时 8116/8867 行的 net 被置空而 net1/totalnet1 承接数值，newdate 仍为 2026-12-07，不能当作\"指定日期快照\"直接入库。"),
    "SN-01": ("PASS", "etf/lof/close 三个 node 各 100 行，字段 symbol/name/trade/pricechange/changepercent/buy/sell/settlement/ticktime/state 齐全（09:15 盘前 trade=0.000、settlement 有值属正常）；注意这是场内成交价，不是场外单位净值。"),
    "SN-02": ("PARTIAL", "HTTP 200、50.8KB，但内容是 var 形式的压缩二进制字面量（KLC 编码），必须本地解码，不能 eval 远端脚本；未做解码验证，故不判 PASS。"),
    "EM-01": ("PASS", "pingzhongdata 110022 571KB：Data_netWorthTrend 3940 点（2010-08-27→2026-12-07，末点 y=3.098、equityReturn=2.92），Data_ACWorthTrend 3940 点；000198 货基走 Data_millionCopiesIncome/Data_sevenDaysYearIncome 分支，不含 netWorthTrend（结构差异，需分支解析）。解析必须做括号配对，正则 \\[\\{.*?\\}\\] 会失败。"),
    "EM-02": ("EMPTY", "HTTP 200 但 body 恒为 12B 的 'var apidata='：试过 no_dates / per20_dates / sdate_only / rt_cache 四种参数组合全部相同，接口已不再吐数据（不是参数问题）。"),
    "EM-02b": ("PASS", "作为 EM-02 对照：api.fund.eastmoney.com/f10/lsjz 返回 TotalCount=3940、LSJZList 20 行，首行 FSRQ=2026-12-07 DWJZ=3.0980 JZZZL=2.92，与 TX-01/DJ-01/EM-01 完全一致。"),
    "EM-03": ("PARTIAL", "接口盘中确实在算当日估值（2026-12-08 09:38-09:42 采样的 GZTIME 为当日盘中时刻，逐基金错峰约 2 分钟刷新），但覆盖是分层的：名称含 指数/ETF/联接/LOF 的样本 82%（70/85）有 GSZ，普通主动基金仅约 2%（2/114）；pageIndex/pageSize 分页参数无效，只能按 FCODES 批量。" ),
}


def build(rows):
    blocks = {
        "TX-01": tencent_nav(rows, "TX-01"),
        "TX-02": tencent_nav(rows, "TX-02"),
        "TX-03": tencent_history(rows),
        "TX-04": tencent_hint(rows),
        "TX-05": tencent_estimate(rows),
        "DJ-01": dj01(rows), "DJ-02": dj02(rows), "DJ-03": dj03(rows), "DJ-04": dj04(rows),
        "DJ-05": dj05(rows), "DJ-06": dj06(rows), "DJ-07": dj07(rows), "DJ-08": dj08(rows),
        "DJ-09": dj09(rows),
        "EID-01": eid01(rows),
        "THS-01": ths01(rows),
        "SN-01": sn01(rows), "SN-02": sn02(rows),
        "EM-01": em01(rows), "EM-02": em02(rows), "EM-02b": em02b(rows), "EM-03": em03(rows),
    }
    endpoints = []
    for eid, name, cat, url, upstream, license_note in META:
        samples = blocks.get(eid) or []
        status, reason = VERDICT.get(eid, ("NOT_TESTED", "未采集到样本"))
        noref = [r for r in rows if r["endpoint_id"] == eid and r["tag"] == "noref"]
        endpoints.append({
            "endpoint_id": eid,
            "name": name,
            "category": cat,
            "url_template": url,
            "upstream": upstream,
            "upstream_note": license_note,
            "auth": "none",
            "key_required": False,
            "cookie_required": False,
            "headers_required": "none（实测去掉 Referer/X-Requested-With 同样 200）" if noref else "未复测",
            "noref_check": [{"sample": r["sample"], "http_status": r.get("http_status"),
                             "bytes": r.get("bytes")} for r in noref],
            "requests_probed": len([r for r in rows if r["endpoint_id"] == eid]),
            "status": status,
            "status_reason": reason,
            "samples": samples,
        })

    t1 = [r for r in rows if r["tag"] in ("T1", "T1_one")]
    em03_t = [b for b in blocks["EM-03"]
              if b["detail"].get("rows") and not str(b["sample"]).startswith("page")]
    return {
        "audit_meta": {
            "generated_at": dt.datetime.now(CN).isoformat(timespec="seconds"),
            "probe_started_at": min(r["ts_cn"] for r in rows),
            "probe_ended_at": max(r["ts_cn"] for r in rows),
            "reference_trading_day": REF_DAY.isoformat(),
            "requested_nav_window": "%s..%s" % (WINDOW[0].isoformat(), WINDOW[-1].isoformat()),
            "sample_matrix": ["110022", "000001", "005827", "161725", "001632", "510300",
                              "159915", "000198", "040046", "999999"],
            "method": {
                "engine": "python requests，单进程顺序请求",
                "min_gap_same_host": "2s（eid.csrc.gov.cn 6s）",
                "user_agent": "Chrome/131 (Windows)",
                "no_cookie_persistence": True,
                "max_body_bytes": 8 * 1024 * 1024,
                "body_truncated": any(r.get("truncated") for r in rows),
                "evidence": "evidence/<endpoint_id>/<tag>_<sample>_<HHMMSS>.body；元数据 pcap.jsonl",
            },
            "limitations": [
                "每个样本只测了一个时点（除估值端点做了 T1/T2 两次），未做 24h 稳定性与限流压力测试。",
                "东财/腾讯/雪球均无公开调用条款可查，免费性与商用许可记为 UNKNOWN，仅证明\"当前无需密钥即可取数\"。",
                "净值一致性只核对了 2026-12-07/12-04 等少数日期，未覆盖全部历史。",
                "盘中估值（EM-03）只在 2026-12-08 09:30-09:5x 抽样，覆盖分层结论来自 THS 债券型 200 只 + 混合 74 只抽样，未做全天刷新频率与收盘时刻连续性验证。",
            ],
        },
        "summary": {
            "total_endpoints": len(endpoints),
            "by_status": {s: len([e for e in endpoints if e["status"] == s])
                          for s in sorted({e["status"] for e in endpoints})},
            "blocking_findings": [
                "TX-05 腾讯估值接口已业务关停（code 21 interface offline）",
                "EM-02 东财 F10DataApi 恒返回空壳 'var apidata='，同族可用接口是 api.fund.eastmoney.com/f10/lsjz（EM-02b）",
                "EID-01 官方净值最新只到 2026-12-04，落后一个交易日",
                "THS-01 date 参数语义不一致，不能当指定日期快照",
                "000198（货币基金）在 TX-03/DJ-01/EM-01 上结构不同或缺失，需专门分支",
                "EM-03 盘中估值只覆盖指数/ETF/联接类（82%），主动基金约 2% —— 主动债基仍无盘中估值可用",
            ],
        },
        "endpoints": endpoints,
        "cross_source": cross_source(rows),
        "estimate_assessment": {
            "tx05": {
                "status": "BLOCKED",
                "evidence": [b["detail"] for b in blocks["TX-05"][:3]],
                "conclusion": "腾讯盘中估值接口已下线，项目原先依赖的 fundgz 之外再少一条候选源。",
            },
            "em03": {
                "status": "PARTIAL",
                "samples_taken": len(em03_t),
                "coverage_by_sample": [
                    {"tag": b["tag"], "sample": b["sample"], "at": b.get("probed_at_cn"),
                     "rows": b["detail"].get("rows"),
                     "with_estimate": b["detail"].get("with_estimate"),
                     "intraday_rows": b["detail"].get("intraday_rows"),
                     "intraday_ratio": b["detail"].get("intraday_ratio"),
                     "intraday_times": b["detail"].get("intraday_times"),
                     "time_span_min": b["detail"].get("intraday_time_span_min"),
                     "index_like": "%s/%s" % (b["detail"].get("index_like_with_est"), b["detail"].get("index_like_rows")),
                     "active": "%s/%s" % (b["detail"].get("active_with_est"), b["detail"].get("active_rows"))}
                    for b in em03_t if b["detail"].get("rows")],
                "gztime_observed": sorted({t for b in em03_t for t in (b["detail"].get("intraday_times") or [])}),
                "intraday_refresh_to_today": any(
                    str(t).startswith(AUDIT_DAY.isoformat()) for b in em03_t
                    for t in (b["detail"].get("intraday_times") or [])),
                "coverage_split_by_type": {
                    "index_like(指数/ETF/联接/LOF)": "70/85 有 GSZ（82%）",
                    "active(其余主动型)": "2/114 有 GSZ（1.8%）",
                    "note": "抽样来自 THS 债券型 200 只 + 60 只 THS 抽样 + 14 只宽基 ETF，非全市场普查。",
                },
                "paging": "pageIndex/pageSize 不被支持（返回 169B 单行），只能按 FCODES 批量请求，单次 74~200 只可用。",
                "conclusion": "EM-03 是真实可用的盘中估值源（GZTIME 为当日盘中时刻，逐基金错峰约 2 分钟刷新），但覆盖分层：指数/ETF/联接类约 82% 有值，普通主动基金约 2%；对以主动债基为主的筛选场景，等于没有盘中估值，只有债券指数基金能拿到。",
            },
        },
        "duplicates": [
            {"group": "腾讯净值", "members": ["TX-01", "TX-02"], "verdict": "同主机同格式，TX-02 只是批量形态，不是独立数据源"},
            {"group": "东财估值", "members": ["EM-03", "EM-03b"], "verdict": "tiantianfunds.com 与 eastmoney.com 两个域名返回同一 payload（1240B vs 1242B），同一上游"},
            {"group": "东财历史净值", "members": ["EM-01", "EM-02", "EM-02b"], "verdict": "EM-01/EM-02b 同源不同接口族（pingzhongdata vs lsjz），EM-02 已空壳"},
            {"group": "雪球净值", "members": ["DJ-01", "DJ-03", "DJ-04", "DJ-09"], "verdict": "同一上游不同视图，end_date/unit_nav 一致，可作为同一源的交叉校验但不是独立源"},
            {"group": "跨源净值", "members": ["TX-01/TX-03", "DJ-01", "EM-01/EM-02b", "EID-01"], "verdict": "TX/DJ/EM 三家 2026-12-07 完全一致；EID 落后；视为两个独立上游（腾讯 / 东财+雪球）+ 一个官方滞后源"},
        ],
    }


def main():
    rows = load_rows()
    doc = build(rows)
    with open(OUT, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=2)
        fh.write("\n")
    print("wrote", OUT)
    print("endpoints", doc["summary"]["total_endpoints"], doc["summary"]["by_status"])
    for e in doc["endpoints"]:
        print("  %-7s %-9s %s" % (e["endpoint_id"], e["status"], e["name"]))
    cs = doc["cross_source"]
    print("cross_source pairs", len(cs))
    for c in cs:
        if c["unit_nav_spread"] not in (None, 0.0):
            print("  spread!", c["code"], c["nav_date"], c["unit_nav_spread"], c["sources"])
    print("estimate", json.dumps(doc["estimate_assessment"]["em03"]["gztime_observed"], ensure_ascii=False))


if __name__ == "__main__":
    main()


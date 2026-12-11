"""P0-4：unknown_lifecycle 314 只逐只证据（只读库 + 只读外网，不写 canonical）。"""
import json, re, sqlite3, sys, time, urllib.request
sys.stdout.reconfigure(encoding="utf-8")
DB = "file:/app/var/db/fundana.db?mode=ro"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
       "Referer": "https://fundf10.eastmoney.com/"}

def get(url):
    return urllib.request.urlopen(urllib.request.Request(url, headers=HDR), timeout=25).read().decode("utf-8", "ignore")

c = sqlite3.connect(DB, uri=True); c.row_factory = sqlite3.Row
ctx = c.execute("SELECT context_id FROM publication ORDER BY generation DESC LIMIT 1").fetchone()[0]
rows = list(c.execute("""SELECT u.fcode, f.name, f.fund_status FROM universe_scope_v2 u
  LEFT JOIN fund f ON f.fcode=u.fcode
  WHERE u.context_id=? AND u.lifecycle_state='unknown_lifecycle' ORDER BY u.fcode""", (ctx,)))
out = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "context": ctx, "total": len(rows), "funds": []}
for r in rows:
    code = r["fcode"]
    rec = {"fcode": code, "name": r["name"], "fund_status": r["fund_status"],
           "t_suffix": bool((r["name"] or "").endswith("T"))}
    try:
        html = get("https://fundf10.eastmoney.com/jbgk_%s.html" % code)
        m = re.search(r"成立日期：<span>\s*(\d{4}-\d{2}-\d{2})", html)
        rec["jbgk_estab"] = m.group(1) if m else None
        rec["jbgk_no_estab"] = bool(re.search(r"成立日期：<span>\s*(?:---|--|暂无)", html))
        st = re.search(r"基金状态：<span>([^<]{1,20})</span>", html)
        rec["jbgk_status"] = st.group(1).strip() if st else None
        sz = re.search(r"资产规模：<span>[^<]*?([\d.]+)亿元", html)
        rec["jbgk_scale_yi"] = float(sz.group(1)) if sz else None
    except Exception as exc:
        rec["jbgk_err"] = "%s:%s" % (type(exc).__name__, str(exc)[:50])
    time.sleep(0.12)
    try:
        api = ("https://api.fund.eastmoney.com/f10/lsjz?fundCode=%s&pageIndex=1&pageSize=1" % code)
        txt = get(api)
        tot = re.search(r'"TotalCount":(\d+)', txt)
        rec["lsjz_total"] = int(tot.group(1)) if tot else None
        d = re.search(r'"FSRQ":"([\d-]+)"', txt)
        rec["lsjz_first"] = d.group(1) if d else None
    except Exception as exc:
        rec["lsjz_err"] = "%s:%s" % (type(exc).__name__, str(exc)[:50])
    time.sleep(0.12)
    try:
        js = get("https://fund.eastmoney.com/pingzhongdata/%s.js" % code)
        tr = re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", js, re.S)
        rec["pzd_points"] = tr.group(1).count("x:") if tr else 0
    except Exception as exc:
        rec["pzd_err"] = "%s:%s" % (type(exc).__name__, str(exc)[:50])
    if rec.get("jbgk_estab") and not rec.get("lsjz_total"):
        rec["bucket"] = "ESTABLISHED_NO_VENDOR_NAV"
    elif rec.get("jbgk_no_estab") and not rec.get("lsjz_total"):
        rec["bucket"] = "NO_ESTAB_EVIDENCE_NO_NAV"
    elif rec.get("lsjz_total"):
        rec["bucket"] = "VENDOR_HAS_NAV_NOT_INGESTED"
    elif rec.get("jbgk_err") and rec.get("lsjz_err"):
        rec["bucket"] = "FETCH_FAILED"
    else:
        rec["bucket"] = "UNRESOLVED"
    if rec.get("jbgk_estab") and rec["jbgk_estab"] > "2026-12-11":
        rec["bucket"] = "NOT_YET_EFFECTIVE"
    out["funds"].append(rec)
from collections import Counter
out["buckets"] = dict(Counter(f["bucket"] for f in out["funds"]))
out["estab_known"] = sum(1 for f in out["funds"] if f.get("jbgk_estab"))
out["terminated"] = sum(1 for f in out["funds"] if (f.get("jbgk_status") or "").startswith("已"))
print(json.dumps(out, ensure_ascii=False))

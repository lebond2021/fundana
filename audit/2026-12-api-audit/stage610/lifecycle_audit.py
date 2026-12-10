
"""Stage 6.10 P0-2：unknown_lifecycle 基金的真实生命周期核查（只读库 + 只读外网）。

不写 canonical、不改分类、不延长宽限期；只产出证据与四桶分类。
"""
import json, re, sqlite3, sys, time, urllib.request
sys.stdout.reconfigure(encoding="utf-8")

DB = "file:/app/var/db/fundana.db?mode=ro"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)",
       "Referer": "https://fund.eastmoney.com/"}

def get(url, enc="utf-8"):
    req = urllib.request.Request(url, headers=HDR)
    return urllib.request.urlopen(req, timeout=25).read().decode(enc, "ignore")

c = sqlite3.connect(DB, uri=True); c.row_factory = sqlite3.Row
rows = list(c.execute("""
 SELECT f.fcode, f.name, f.type_text, f.fund_status, f.estab_date, f.first_seen_date,
        u.estab_date AS scope_estab, u.lifecycle_state AS scope_class, u.included,
        u.disclosure_expected
 FROM fund f
 LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode
   AND u.context_id=(SELECT context_id FROM universe_scope_v2 ORDER BY created_at DESC LIMIT 1)
 WHERE f.estab_date IS NULL
   AND NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)
 ORDER BY f.fcode"""))
print("candidates", len(rows), file=sys.stderr)

try:
    lst = get("https://fund.eastmoney.com/js/fundcode_search.js")
    catalog = {m[0]: (m[1], m[2]) for m in re.findall(
        r'\["(\d{6})","([^"]*)","([^"]*)","([^"]*)","([^"]*)"\]', lst)}
except Exception as exc:
    catalog = {}
    print("catalog ERR", exc, file=sys.stderr)

out = {"checked_at": time.strftime("%Y-%m-%dT%H:%M:%S"), "total": len(rows),
       "catalog_size": len(catalog), "funds": [], "buckets": {}}

for r in rows:
    code = r["fcode"]
    rec = {"fcode": code, "name": r["name"], "type_text": r["type_text"],
           "fund_status": r["fund_status"], "estab_fund": r["estab_date"],
           "first_seen": r["first_seen_date"], "scope_estab": r["scope_estab"],
           "scope_class": r["scope_class"], "disclosure_expected": r["disclosure_expected"],
           "in_universe": r["included"], "catalog_present": code in catalog,
           "catalog_name": catalog.get(code, (None,))[0], "catalog_type": catalog.get(code, (None, None))[1]}
    try:
        html = get("https://fundf10.eastmoney.com/jbgk_%s.html" % code)
        m = re.search(r"成立日期：<span>\s*(\d{4}-\d{2}-\d{2})", html)
        rec["jbgk_estab"] = m.group(1) if m else None
        rec["jbgk_no_estab_marker"] = bool(re.search(r"成立日期：<span>\s*(?:---|--|暂无)", html))
        rec["jbgk_scale_marker"] = bool(re.search(r"资产规模：<span>\s*(?:---|--|暂无)", html))
        st = re.search(r"基金状态：<span>([^<]{1,20})</span>", html)
        rec["jbgk_status"] = st.group(1).strip() if st else None
        rec["jbgk_bytes"] = len(html)
    except Exception as exc:
        rec["jbgk_error"] = "%s:%s" % (type(exc).__name__, str(exc)[:60])
    time.sleep(0.15)
    try:
        js = get("https://fund.eastmoney.com/pingzhongdata/%s.js" % code)
        trend = re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", js, re.S)
        rec["pzd_points"] = trend.group(1).count("x:") if trend else 0
        nm = re.search(r'fS_name\s*=\s*"([^"]*)"', js)
        rec["pzd_name"] = nm.group(1) if nm else None
        rec["pzd_bytes"] = len(js)
    except Exception as exc:
        rec["pzd_error"] = "%s:%s" % (type(exc).__name__, str(exc)[:60])
    time.sleep(0.15)
    pts = rec.get("pzd_points")
    if rec.get("jbgk_estab"):
        bucket = "established_no_nav"
    elif pts and pts > 0:
        bucket = "has_nav_upstream_not_ingested"
    elif rec.get("catalog_present") and rec.get("jbgk_no_estab_marker") and pts == 0:
        bucket = "not_yet_established"
    elif rec.get("jbgk_error") and rec.get("pzd_error"):
        bucket = "unresolved_fetch_failed"
    elif rec.get("catalog_present") and pts == 0:
        bucket = "not_yet_established_unconfirmed"
    else:
        bucket = "unresolved"
    rec["bucket"] = bucket
    out["funds"].append(rec)
    out["buckets"][bucket] = out["buckets"].get(bucket, 0) + 1

json.dump(out, sys.stdout, ensure_ascii=False)
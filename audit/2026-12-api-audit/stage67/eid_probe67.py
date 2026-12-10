# EID-01 轻量轮换抽样：只读生产库 + 官方接口，不写任何表
import json, sqlite3, time, urllib.request, urllib.parse, hashlib, datetime
AS_OF = "2026-12-09"
N = 25
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c = conn.cursor()
rows = c.execute("""SELECT fcode, unit_nav FROM fund_nav_daily WHERE nav_date=?""", (AS_OF,)).fetchall()
rows.sort(key=lambda r: hashlib.sha256(r[0].encode()).hexdigest())
sample = rows[:N]
canon = dict(rows)
def eid(code, start, end):
    pairs = [
        ("sEcho", "1"), ("iColumns", "4"), ("sColumns", ""), ("iDisplayStart", "0"),
        ("iDisplayLength", "50"), ("mDataProp_0", "fundCode"), ("mDataProp_1", "fundName"),
        ("mDataProp_2", "shareNetValue"), ("mDataProp_3", "totalNetValue"),
        ("mDataProp_4", "valuationDate"), ("fundType", ""), ("fundCompanyShortName", ""),
        ("fundCode", code), ("fundName", ""), ("startDate", start), ("endDate", end),
    ]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    url = ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
           + urllib.parse.quote(ao))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    body = urllib.request.urlopen(req, timeout=20).read()
    return json.loads(body.decode("utf-8", "ignore")), hashlib.sha256(body).hexdigest()
out = {"as_of": AS_OF, "sample": len(sample), "started": datetime.datetime.now().isoformat(timespec="seconds"), "items": []}
for code, nav in sample:
    try:
        data, sha = eid(code, "2026-12-01", "2026-12-09")
        recs = data.get("aaData") or []
        vals = []
        for r in recs:
            if isinstance(r, dict):
                d = str(r.get("valuationDate") or "")[:10]
                v = str(r.get("shareNetValue") or "").strip()
            elif isinstance(r, list) and len(r) >= 5:
                d = str(r[4])[:10]
                v = str(r[2]).strip()
            else:
                continue
            if v and v not in ("--", "0.0000", ""):
                vals.append((d, v))
        same = [(d, v) for d, v in vals if d == AS_OF]
        verdict = "no_record" if not recs else ("value_match" if same and abs(float(same[0][1]) - float(nav)) < 5e-4 else ("value_differs" if same else "date_only"))
        out["items"].append({"code": code, "canonical": nav, "verdict": verdict,
                             "same_day": same[:1], "records": len(recs), "raw_sha256": sha})
    except Exception as exc:
        out["items"].append({"code": code, "error": "%s: %s" % (type(exc).__name__, exc)})
    time.sleep(6)
from collections import Counter
out["summary"] = dict(Counter(i.get("verdict", "error") for i in out["items"]))
print(json.dumps(out, ensure_ascii=False))

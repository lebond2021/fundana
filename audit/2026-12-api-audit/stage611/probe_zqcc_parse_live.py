import urllib.request, re, json
from fundana.fetch import parsers
out = {}
for code in ("003155", "006896", "017509"):
    url = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=zqcc&code=%s&topline=10&year=2026" % code
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"})
    txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
    p = parsers.parse_zqcc_year(txt)
    out[code] = [{"period": b["period"], "n": len(b["rows"]),
                  "sum_pct": round(sum(r["pct_nav"] or 0 for r in b["rows"]), 2)} for b in p["blocks"]]
print(json.dumps(out, ensure_ascii=False, indent=1))

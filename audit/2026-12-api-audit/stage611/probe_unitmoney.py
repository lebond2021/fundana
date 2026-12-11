import urllib.request, re, json
codes = ["003155","000003","050027","110027","213907","070009","100018","040003"]
for code in codes:
    url = "https://fund.eastmoney.com/pingzhongdata/%s.js" % code
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fund.eastmoney.com/"})
    try:
        txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
    except Exception as e:
        print(code, "ERR", e); continue
    m = re.search(r"var Data_netWorthTrend = (\[.*?\]);", txt, re.S)
    if not m: print(code, "no nav"); continue
    arr = json.loads(m.group(1))
    wd = [p for p in arr if (p.get("unitMoney") or "").strip()]
    texts = sorted({(p.get("unitMoney") or "").strip() for p in wd})
    print(code, "points", len(arr), "with_money", len(wd), "distinct_text", len(texts))
    for t in texts[:5]:
        print("    ", repr(t))

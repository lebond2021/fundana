import urllib.request, re
for code in ("003155", "000003", "213907"):
    url = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=fhpg&code=%s" % code
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"})
    try:
        txt = urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
    except Exception as e:
        print(code, "ERR", e); continue
    m = re.search(r'content:"(.*?)",\s*arryear:', txt, re.S)
    c = (m.group(1) if m else txt).replace("\\'", "'").replace('\\"', '"')
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", c, re.S)
    print("==", code, "len", len(txt), "trs", len(trs))
    for tr in trs[:4]:
        print("   ", re.sub(r"<[^>]+>", "|", tr)[:200])

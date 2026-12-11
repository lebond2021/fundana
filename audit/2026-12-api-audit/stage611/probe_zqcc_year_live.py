import urllib.request, re
url = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=zqcc&code=003155&topline=10&year=2026"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"})
txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
m = re.search(r'content:"(.*?)",\s*arryear:', txt, re.S)
c = m.group(1).replace("\\'", "'").replace('\\"', '"')
starts = [mm.start() for mm in re.finditer(r"<div class=['\"]boxitem", c)]
print("blocks", len(starts), "len", len(c))
for i, s in enumerate(starts):
    e = starts[i+1] if i+1 < len(starts) else len(c)
    b = c[s:e]
    pm = re.search(r"(\d{4})年(\d)季度债券投资明细", b)
    trs = re.findall(r"<tr[^>]*>(.*?)</tr>", b, re.S)
    print("=== block", i, pm.group(0) if pm else "?", "trs", len(trs))
    if pm and pm.group(1) == "2026" and pm.group(2) == "3":
        for tr in trs:
            print(repr(tr[:300]))

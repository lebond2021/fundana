import urllib.request, re
def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"})
    return urllib.request.urlopen(req, timeout=25).read().decode("utf-8", "ignore")
for url in ["https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=fhpg&code=000003&year=2024",
            "https://fundf10.eastmoney.com/fhpg_000003.html"]:
    try:
        txt = get(url)
        print("==", url[:70], "len", len(txt))
        print("  head:", re.sub(r"\s+", " ", re.sub(r"<[^>]+>", "|", txt))[:220])
    except Exception as e:
        print("==", url[:70], "ERR", e)

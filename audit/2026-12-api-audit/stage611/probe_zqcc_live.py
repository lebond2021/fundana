import urllib.request, re
url = "https://fundf10.eastmoney.com/FundArchivesDatas.aspx?type=zqcc&code=003155&topline=10"
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://fundf10.eastmoney.com/"})
txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
print("len", len(txt))
m = re.search(r'content:"(.*?)",\s*arryear:', txt, re.S)
print("has content", bool(m))
c = m.group(1).replace("\\'", "'").replace('\\"', '"') if m else txt
# 找到 019792 所在 <tr>
i = c.find("019792")
print("idx 019792", i)
print(c[max(0, i-700):i+500])

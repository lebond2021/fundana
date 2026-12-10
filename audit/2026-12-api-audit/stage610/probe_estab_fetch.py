
import urllib.request, re, json
hdr = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)", "Referer": "https://fund.eastmoney.com/"}
codes = ["006922", "029492", "027265", "000003"]

def get(url, enc="utf-8"):
    req = urllib.request.Request(url, headers=hdr)
    return urllib.request.urlopen(req, timeout=25).read().decode(enc, "ignore")

# 1) full code list
try:
    lst = get("https://fund.eastmoney.com/js/fundcode_search.js")
    codes_in = {m[0] for m in re.findall(r'\["(\d{6})","([^"]*)","([^"]*)","([^"]*)","([^"]*)"\]', lst)}
    print("list size", len(codes_in))
    for c in codes:
        print("  in-list", c, c in codes_in)
except Exception as exc:
    print("list ERR", type(exc).__name__, str(exc)[:100])

# 2) pingzhongdata
for c in codes:
    try:
        js = get("https://fund.eastmoney.com/pingzhongdata/%s.js" % c)
        name = re.search(r'fS_name\s*=\s*"([^"]*)"', js)
        trend = re.search(r'Data_netWorthTrend\s*=\s*(\[.*?\]);', js, re.S)
        n = trend.group(1).count("x:") if trend else 0
        est = re.findall(r'\{"(?:x|d)":\d+', trend.group(1)) if trend else []
        print("pzd", c, "len", len(js), "name", name.group(1) if name else None, "nav_points", n)
    except Exception as exc:
        print("pzd", c, "ERR", type(exc).__name__, str(exc)[:100])

# 3) fundgz
for c in codes:
    try:
        txt = get("https://fundgz.1234567.com.cn/js/%s.js" % c)
        print("gz", c, txt[:120])
    except Exception as exc:
        print("gz", c, "ERR", type(exc).__name__, str(exc)[:100])

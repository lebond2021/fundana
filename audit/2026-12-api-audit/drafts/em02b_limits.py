import json, time, urllib.parse, urllib.request, pathlib
OUT = pathlib.Path("audit/2026-12-api-audit/evidence/EM-02b")
BASE = "https://api.fund.eastmoney.com/f10/lsjz"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
       "Referer": "https://fundf10.eastmoney.com/"}
def call(tag, params):
    url = BASE + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers=HDR)
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read()
    (OUT / ("%s.body" % tag)).write_bytes(body)
    try: j = json.loads(body.decode("utf-8"))
    except Exception as e: print(tag, "parse_fail", len(body)); return None
    lst = (j.get("Data") or {}).get("LSJZList") or []
    print("%-18s bytes=%-5d rows=%-3d first=%s last=%s" % (tag, len(body), len(lst),
          lst[0]["FSRQ"] if lst else None, lst[-1]["FSRQ"] if lst else None))
    return lst
for ps in (50, 100, 200):
    call("ps%d" % ps, {"fundCode": "000003", "pageIndex": 1, "pageSize": ps}); time.sleep(1.5)
for pi in (100, 200, 300):
    call("pi%d_ps20" % pi, {"fundCode": "000003", "pageIndex": pi, "pageSize": 20}); time.sleep(1.5)

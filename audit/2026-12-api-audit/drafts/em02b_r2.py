import json, time, urllib.parse, urllib.request, hashlib, pathlib
OUT = pathlib.Path("audit/2026-12-api-audit/evidence/EM-02b")
OUT.mkdir(parents=True, exist_ok=True)
BASE = "https://api.fund.eastmoney.com/f10/lsjz"
HDR = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/120 Safari/537.36",
       "Referer": "https://fundf10.eastmoney.com/"}
def call(tag, params):
    q = urllib.parse.urlencode(params)
    url = BASE + "?" + q
    req = urllib.request.Request(url, headers=HDR)
    t0 = time.time()
    with urllib.request.urlopen(req, timeout=20) as r:
        body = r.read()
    dt = (time.time()-t0)*1000
    (OUT / ("%s.body" % tag)).write_bytes(body)
    try:
        j = json.loads(body.decode("utf-8"))
    except Exception as e:
        print(tag, "parse_fail", e, len(body)); return
    d = j.get("Data") or {}
    lst = d.get("LSJZList") or []
    print("%-22s bytes=%-6d ms=%-5.0f TotalCount=%-5s rows=%-3d first=%s last=%s" % (
        tag, len(body), dt, d.get("TotalCount"), len(lst),
        (lst[0].get("FSRQ") if lst else None), (lst[-1].get("FSRQ") if lst else None)))
    if lst:
        print("      row0:", {k: lst[0].get(k) for k in ("FSRQ","DWJZ","LJJZ","JZZZL")})
for code in ("000003", "000198"):
    call("%s_p1" % code, {"fundCode": code, "pageIndex": 1, "pageSize": 20})
    call("%s_p2" % code, {"fundCode": code, "pageIndex": 2, "pageSize": 20})
    call("%s_daterange" % code, {"fundCode": code, "pageIndex": 1, "pageSize": 20,
                                 "startDate": "2026-11-20", "endDate": "2026-12-08"})
    call("%s_bigpage" % code, {"fundCode": code, "pageIndex": 1, "pageSize": 500})
    call("%s_pageidx_big" % code, {"fundCode": code, "pageIndex": 500, "pageSize": 20})
    time.sleep(2)

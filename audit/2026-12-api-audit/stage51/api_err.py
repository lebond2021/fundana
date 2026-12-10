import json,urllib.request,urllib.error
for p in ["/api/v1/health/daily","/api/v1/publications/current","/api/v1/publications/summary","/api/v1/rankings?board=bond_stable","/api/v1/search?q=%E6%98%93%E6%96%B9%E8%BE%BE"]:
    try:
        r=urllib.request.urlopen("http://127.0.0.1:8091"+p, timeout=30); b=r.read()
        print(p, r.status, b[:400].decode("utf-8","replace"))
    except urllib.error.HTTPError as e:
        print(p, e.code, e.read()[:600].decode("utf-8","replace"))
    except Exception as e:
        print(p, "ERR", type(e).__name__, e)

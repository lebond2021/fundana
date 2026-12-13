
import json, urllib.request, urllib.error
for p in ('/api/v1/forward/summary','/api/v1/strategy/evidence','/api/v1/forward/cohorts'):
    try:
        with urllib.request.urlopen('http://127.0.0.1:8091'+p, timeout=180) as f:
            raw=f.read().decode('utf-8')
        print('==',p,'len',len(raw)); print(raw[:600])
    except urllib.error.HTTPError as e:
        print('==',p,'HTTP',e.code, e.read().decode('utf-8')[:300])
    except Exception as e:
        print('==',p,'ERR',repr(e)[:200])


import json,sys,urllib.request
sys.stdout.reconfigure(encoding='utf-8')
raw = urllib.request.urlopen('http://127.0.0.1:8091/api/v1/health/daily', timeout=30).read()
d = json.loads(raw.decode('utf-8'))['data']
print('status', d['status'], '| stale_minutes', d.get('stale_minutes'))
for k,v in d['checks'].items():
    print('--', k, v.get('status'), str(v.get('detail'))[:180].replace(chr(10),' '))
nav = d['checks']['nav']
print('conflicts:', json.dumps(nav.get('conflicts'), ensure_ascii=False)[:800])
print('stall:', json.dumps(d['checks'].get('stall'), ensure_ascii=False)[:600])
print('scheduler:', json.dumps(d['checks'].get('scheduler'), ensure_ascii=False)[:400])

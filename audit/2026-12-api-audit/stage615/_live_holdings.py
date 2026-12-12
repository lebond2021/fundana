import json, urllib.request
d = json.load(urllib.request.urlopen('http://127.0.0.1:8091/api/v1/funds/472007'))['data']
print(json.dumps({'rows': len(d.get('holdings') or []), 'meta': d.get('holding_meta'), 'summary': d.get('holding_summary')}, ensure_ascii=False)[:1200])

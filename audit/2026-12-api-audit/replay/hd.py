import json
d=json.load(open('audit/2026-12-api-audit/replay/hd.json',encoding='utf-8'))['data']
print('overall',d['status'])
for k,v in d['checks'].items():
    print(k, v.get('status'), '|', str(v.get('detail'))[:130])

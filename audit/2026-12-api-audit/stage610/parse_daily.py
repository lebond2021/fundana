import json
lines=open('audit/2026-12-api-audit/stage610/daily_after_deploy.out',encoding='utf-8').read().splitlines()
start=next(i for i,l in enumerate(lines) if l.strip()=='{')
data=json.loads(chr(10).join(lines[start:]))
for st in data.get('stages',[]):
    if st.get('stage') in ('multi_source','forward','publish','publish_verify','screen','coverage_gate','run_context','fuse','metrics'):
        print(json.dumps(st,ensure_ascii=False)[:800])
print('TOP', json.dumps({k:v for k,v in data.items() if k not in ('stages','tracker')},ensure_ascii=False)[:1500])
import json
txt=open('audit/2026-12-api-audit/replay/daily_prod1.log',encoding='utf-8',errors='replace').read()
body=txt[txt.index('{'):txt.rindex('}')+1]
d=json.loads(body)
print('status',d.get('status'),'run',d.get('run_id'),'gen',d.get('generation'))
st=d.get('stages',[])
bad=[(s['stage'],s.get('error') or s.get('reason')) for s in st if not s.get('ok')]
print('stages',len(st),'not_ok',bad)
for s in st:
    if s['stage'] in ('run_context','metrics','screen','publish_precheck','publish','publish_verify','cross_check','cross_sample'):
        keep={k:v for k,v in s.items() if k in ('ok','nav_as_of','metric_as_of','universe','coverage_pct','universe_hash','lookahead_rows','funds','computed','formal','published','counts','problems','generation','base_pass','locked')}
        print(s['stage'], json.dumps(keep,ensure_ascii=False)[:400])

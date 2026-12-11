
import json
p='C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage611/forward611.json'
d=json.load(open(p,encoding='utf-8'))
c=d['cohorts'][0]
print('cohort keys',list(c.keys()))
print(json.dumps({k:(v if not isinstance(v,list) else f'list[{len(v)}]') for k,v in c.items()},ensure_ascii=False)[:1200])
print('--- totals ---')
print(json.dumps(d['pooled'],ensure_ascii=False)[:800])
print('--- boards keys ---',list(d['boards'].keys()))
print('--- sum matured per cohort ---')
tot=0
for c in d['cohorts']:
    print(c.get('cohort_id'), c.get('business_date'), c.get('matured'), c.get('n_members'), c.get('observations') if not isinstance(c.get('observations'),list) else len(c['observations']))

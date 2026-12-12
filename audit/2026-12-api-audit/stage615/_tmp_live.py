
import json, urllib.request
u='http://127.0.0.1:8091/api/v1/funds/472007'
d=json.load(urllib.request.urlopen(u, timeout=20))['data']
print('holdings rows', len(d['holdings']))
print('periods', sorted({r['report_period'] for r in d['holdings']}))
print('summary', [(x['bond_class'], x['count'], round(x['pct_nav'],2)) for x in d['holding_summary']])
print('has holding_meta', 'holding_meta' in d)

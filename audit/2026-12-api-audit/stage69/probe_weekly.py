import json, sqlite3, collections
from pathlib import Path
from fundana import config, coverage_policy
cfg = config.load_config()
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
rows = coverage_policy.classify_funds(conn, cfg, '2026-12-09', '2026-12-09')
out = {}
wk = [r for r in rows if r['schedule_class']=='weekly']
out['weekly_n'] = len(wk)
out['weekly_cadence_wd'] = collections.Counter(str(r['cadence_weekday']) for r in wk).most_common()
out['weekly_nav_on'] = sum(1 for r in wk if r['nav_on_date'])
out['weekly_due'] = sum(1 for r in wk if r['due'])
out['weekly_last_nav_month'] = collections.Counter((r['last_nav_date'] or 'none')[:7] for r in wk).most_common()
out['weekly_td_since'] = collections.Counter(
    ('0-7' if (r['nav_td_since'] or 999)<=7 else '8-14' if (r['nav_td_since'] or 999)<=14 else '15-30' if (r['nav_td_since'] or 999)<=30 else '>30')
    for r in wk).most_common()
# 按 cadence_weekday=None 分组
nw = [r for r in wk if r['cadence_weekday'] is None]
out['weekly_no_cadence'] = len(nw)
out['no_cadence_nav_on'] = sum(1 for r in nw if r['nav_on_date'])
out['no_cadence_over10'] = sum(1 for r in nw if (r['nav_td_since'] or 0) > 10)
# 携带到期：cadence 有值且 last_nav < 最近应披露日
carry = []
for r in wk:
    if r['cadence_weekday'] is None: continue
    from datetime import date, timedelta
    d = date(2026,12,9)
    last_exp = None
    cur = d
    while cur >= d - timedelta(days=30):
        if cur.weekday()==int(r['cadence_weekday']):
            last_exp = cur; break
        cur -= timedelta(days=1)
    if last_exp and r['last_nav_date'] and r['last_nav_date'] < last_exp.isoformat():
        carry.append({'fcode':r['fcode'],'wd':r['cadence_weekday'],'last_nav':r['last_nav_date'],'last_exp':last_exp.isoformat(),'nav_on':r['nav_on_date']})
out['weekly_missed_last_expected'] = len(carry)
out['weekly_missed_sample'] = carry[:10]
# 全部类别的 due 现状
out['by_class_due'] = collections.Counter((r['schedule_class'], r['due']) for r in rows).most_common()
json.dump(out, open('/tmp/weekly.json','w'), ensure_ascii=False)
print(json.dumps(out, ensure_ascii=False)[:4000])

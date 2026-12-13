
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
ASOF='2026-12-11'
rows=[dict(r) for r in c.execute("""
select f.fcode,f.name,f.estab_date,f.fund_status,
 (select count(*) from fund_nav_daily n where n.fcode=f.fcode) nav_rows,
 (select max(nav_date) from fund_nav_daily n where n.fcode=f.fcode) nav_last
from fund f
where substr(f.fcode,1,2) in ('15','16','50','51','58')
""")]
print('exchange-prefix funds:', len(rows))
from collections import Counter
print('by prefix:', Counter([r['fcode'][:2] for r in rows]))
zero=[r for r in rows if r['nav_rows']==0]
stale=[r for r in rows if r['nav_rows']>0 and (r['nav_last'] is None or r['nav_last']<ASOF)]
sparse=[r for r in rows if 0<r['nav_rows']<=5]
print('nav_rows=0:', len(zero), 'stale(last<asof):', len(stale), 'rows<=5:', len(sparse))
print('last date dist:', Counter([str(r['nav_last']) for r in rows]).most_common(8))
print('zero list:', [(r['fcode'],r['name']) for r in zero][:60])
json.dump(rows, open('/tmp/l_exch.json','w'), ensure_ascii=False)
# also: how many 后端/H classes across whole fund table, and nav rows
back=[dict(r) for r in c.execute("""
select f.fcode,f.name,(select count(*) from fund_nav_daily n where n.fcode=f.fcode) nav_rows
from fund f where f.name like '%后端%' or f.name like '%(后端)%'""")]
print('\n后端-named funds:', len(back), 'with 0 nav:', sum(1 for r in back if r['nav_rows']==0))
h=[dict(r) for r in c.execute("""
select f.fcode,f.name,(select count(*) from fund_nav_daily n where n.fcode=f.fcode) nav_rows
from fund f where substr(f.fcode,1,3)='960'""")]
print('960-prefix (H class):', len(h), [(r['fcode'],r['name'],r['nav_rows']) for r in h][:20])

import sys; sys.path.insert(0,'/app')
import sqlite3, json
from fundana import runcontext
c=sqlite3.connect('/app/var/db/fundana.db'); c.row_factory=sqlite3.Row
rid="20261208T121930-screen-b9d8c0"
run=dict(c.execute("select * from screen_run where run_id=?",(rid,)).fetchone())
print('run.business_date', run.get('business_date'), 'nav_as_of', run.get('nav_as_of'), 'metric_as_of', run.get('metric_as_of'))
ctx=runcontext.load_by_run(c, rid)
print('ctx by run:', {k:ctx.get(k) for k in ('business_date','run_id','nav_as_of','metric_as_of','universe_size','coverage_pct')} if ctx else None)
ctx2=runcontext.load(c, run.get('business_date'))
print('ctx by biz:', bool(ctx2))
rows=c.execute("select business_date,run_id,nav_as_of from run_context order by created_at desc limit 3").fetchall()
print('recent ctx:', [dict(r) for r in rows])


import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
for t in ('fund_holding_bond','fund_holding_policy'):
    print('==',t,[x[1]+':'+x[2] for x in c.execute(f"PRAGMA table_info({t})")])
    print(' rows',c.execute(f"SELECT count(*) FROM {t}").fetchone()[0])
print('--- bond by period ---')
for r in c.execute("SELECT report_period,count(*),count(DISTINCT fcode) FROM fund_holding_bond GROUP BY 1 ORDER BY 1 DESC LIMIT 12"):
    print(tuple(r))
print('--- policy by period ---')
for r in c.execute("SELECT report_period,count(*),count(DISTINCT fcode) FROM fund_holding_policy GROUP BY 1 ORDER BY 1 DESC LIMIT 8"):
    print(tuple(r))
print('--- sample bond row ---')
print(json.dumps(dict(c.execute("SELECT * FROM fund_holding_bond LIMIT 1").fetchone()),ensure_ascii=False,default=str)[:600])
print('--- sample policy row ---')
print(json.dumps(dict(c.execute("SELECT * FROM fund_holding_policy LIMIT 1").fetchone()),ensure_ascii=False,default=str)[:600])
print('--- gen97 ctx by_class 12-09 ---')
r=c.execute("SELECT pools_json FROM run_context_v2 WHERE context_id='16af610b70776fe0f9f7842af22ee374'").fetchone()
if r:
    pj=json.loads(r['pools_json']); cp=pj['coverage_policy']
    print('target',cp.get('target_date'),'due',cp.get('due_universe_size'),'strict',cp.get('params',{}).get('strict_due_covered'),'exact',cp.get('exact_date_coverage'))
    print('by_class',json.dumps(cp.get('by_class'),ensure_ascii=False)[:900])

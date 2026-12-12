
import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); conn.row_factory=sqlite3.Row
def keys(d, prefix=''):
    out={}
    for k,v in (d or {}).items():
        if isinstance(v,(dict,list)):
            out[prefix+k]=type(v).__name__+('/',str(len(v)) if isinstance(v,list) else '')
        else:
            out[prefix+k]=v
    return out
pub = dict(conn.execute("SELECT * FROM publication ORDER BY generation DESC LIMIT 1").fetchone())
print('PUB keys:', sorted(pub.keys()))
pj = json.loads(pub.get('pools_json') or '{}')
print('PUB pools_json top keys:', sorted(pj.keys()))
cp = pj.get('coverage_policy') or {}
print('PUB coverage_policy:', json.dumps(keys(cp), ensure_ascii=False)[:2000])
print('PUB screen_pools', json.dumps({k:(v if not isinstance(v,(dict,list)) else type(v).__name__) for k,v in pj.items()}, ensure_ascii=False)[:1200])
ctx = dict(conn.execute("SELECT * FROM run_context_v2 WHERE context_id=?", (pub.get('context_id'),)).fetchone())
cj = json.loads(ctx.get('pools_json') or '{}')
ccp = cj.get('coverage_policy') or {}
print('CTX coverage_policy keys:', sorted(ccp.keys()))
print('CTX cp sample:', json.dumps({k:ccp[k] for k in ccp if k in ('full_pass','due_pass','due_threshold','full_threshold','qualified','blocked_by','business_date','as_of')}, ensure_ascii=False))
print('CTX cp due keys:', sorted([k for k in ccp if 'due' in k]))
sr = dict(conn.execute("SELECT * FROM screen_run WHERE run_id=?", (pub.get('run_id'),)).fetchone())
print('SCREEN_RUN cols:', sorted(sr.keys()))
print('SR coverage:', {k:sr.get(k) for k in ('coverage_as_of','coverage_pct','coverage_evidence_id','coverage_qualified','coverage_basis','context_id','nav_as_of','metric_as_of','universe_count')})
print('SR freshness keys:', sorted(json.loads(sr.get('freshness_json') or '{}').keys()))
print('SR freshness nav:', json.dumps(json.loads(sr.get('freshness_json') or '{}').get('nav'), ensure_ascii=False)[:800])

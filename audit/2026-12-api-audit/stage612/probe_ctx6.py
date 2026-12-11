
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
ctxs=[('gen98','62e958de536df62c5e8fb566743f2632'),('gen99','6c70ba020251bbfb2a43aed646a161bf'),('gen100','fa94fec445ca93e832e239f00a77bf48')]
for g,ctx in ctxs:
    r=c.execute("SELECT pools_json FROM run_context_v2 WHERE context_id=?",(ctx,)).fetchone()
    pj=json.loads(r['pools_json'])
    print('='*20,g)
    print('COVERAGE_POLICY:', json.dumps(pj['coverage_policy'],ensure_ascii=False)[:3000])
    print('SHOULD_DISCLOSE:', json.dumps(pj['should_disclose'],ensure_ascii=False)[:2000])
    print('DATE_EVIDENCE:', json.dumps(pj['date_evidence'],ensure_ascii=False)[:1200])
    print('SCREENING:', json.dumps(pj['screening'],ensure_ascii=False)[:600])
    print('MONITOR:', json.dumps(pj['monitor'],ensure_ascii=False)[:600])
    print('NOT_BEFORE:', pj.get('not_before'), 'PRIMARY:', pj.get('primary_pool'))

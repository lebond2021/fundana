import json, sqlite3, hashlib
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def eid(p): return hashlib.sha256(json.dumps(p, ensure_ascii=False, sort_keys=True, separators=(',',':')).encode()).hexdigest()[:32]
for cid in ('fb1f4b9a9d294d31010faafceec68d6b','0b52fa3767a4f30ace88b1caea24aaae','9e1bf771'[:8]):
    row = c.execute('select coverage_evidence_json from run_context_v2 where context_id like ?',(cid+'%',)).fetchone()
    if not row: print(cid,'missing'); continue
    ev = json.loads(row['coverage_evidence_json'])
    stored = ev.get('evidence_id')
    base = {k:v for k,v in ev.items() if k not in ('computed_at','evidence_id')}
    inner = eid(base)
    chained = eid(dict(base, evidence_id=inner))
    print(cid[:8], 'stored', stored, 'inner', inner, 'chained', chained, 'match', chained==stored)

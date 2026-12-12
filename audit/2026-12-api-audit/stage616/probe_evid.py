import json, sqlite3, hashlib
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
def canon(p): return json.dumps(p, ensure_ascii=False, sort_keys=True, separators=(',',':'))
def eid(p): return hashlib.sha256(canon(p).encode()).hexdigest()[:32]
for cid in ('fb1f4b9a9d294d31010faafceec68d6b','0b52fa3767a4f30ace88b1caea24aaae'):
    row = c.execute('select coverage_evidence_json from run_context_v2 where context_id=?', (cid,)).fetchone()
    ev = json.loads(row['coverage_evidence_json'])
    stored = ev.get('evidence_id')
    proper = eid({k:v for k,v in ev.items() if k not in ('computed_at','evidence_id')})
    chained = eid({k:v for k,v in ev.items() if k != 'computed_at'})
    print(cid[:8], 'stored', stored, 'proper', proper, 'chained', chained,
          'keys', len(ev), 'match_proper', proper==stored, 'match_chained', chained==stored)

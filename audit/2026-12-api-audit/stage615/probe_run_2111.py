
import sqlite3, json
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
r = conn.execute("SELECT notes FROM run WHERE run_id='20261211T213000-daily-4351d5'").fetchone()
n = json.loads(r['notes'])
print(json.dumps({k:v for k,v in n.items() if k!='by_date'}, ensure_ascii=False, indent=1)[:1500])
print('by_date head:', json.dumps(n.get('by_date',[])[:3], ensure_ascii=False))
print('keys:', list(n.keys()))

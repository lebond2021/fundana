import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
cur = con.cursor()
tabs = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
print("TABLES", len(tabs))
print(json.dumps(tabs, ensure_ascii=False))
for t in ['fund','fund_lifecycle_state','universe_scope_v2','fund_nav_daily','fund_share_class','fund_family','publication','run_context_v2']:
    try:
        cols = cur.execute(f'PRAGMA table_info("{t}")').fetchall()
        print('\n==', t, 'cols ==')
        print(', '.join(f"{c[1]}:{c[2]}" for c in cols))
        n = cur.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
        print('rows', n)
    except Exception as e:
        print(t, 'ERR', e)

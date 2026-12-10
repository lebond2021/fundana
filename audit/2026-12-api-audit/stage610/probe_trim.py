import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True)
row=c.execute("select board_trim_json, board_diff_path from screen_run where run_id='20261210T171730-screen-b1afd9'").fetchone()
d=json.loads(row[0] or '{}')
print('keys', list(d)[:20] if isinstance(d, dict) else type(d))
s=json.dumps(d, ensure_ascii=False); print('len', len(s)); print(s[:1500])
print('diffpath', row[1])

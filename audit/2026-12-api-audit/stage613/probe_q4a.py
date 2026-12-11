import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
pj = json.loads(cur.execute("SELECT pools_json FROM run_context_v2 WHERE context_id=?", (CTX,)).fetchone()[0])
s = json.dumps(pj, ensure_ascii=False, indent=1)
print('TOTAL LEN', len(s))
print(s[5600:])
print('\n== tables with coverage/class in name ==')
print([r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%coverage%' OR name LIKE '%class%' OR name LIKE '%scope%')")])
print('\n== disclosure_expected distribution (included) ==')
for x in cur.execute("""SELECT pool, disclosure_expected, COUNT(*) n, SUM(nav_on_date) navyes FROM universe_scope_v2 WHERE context_id=? AND included=1 GROUP BY 1,2""", (CTX,)):
    print(dict(x))
print('\n== A min nav date distribution ==')
for x in cur.execute("""SELECT mn, COUNT(*) n FROM (SELECT f.fcode, MIN(d.nav_date) mn FROM fund f JOIN fund_nav_daily d ON d.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY f.fcode) GROUP BY mn ORDER BY mn"""):
    print(dict(x))
print('\n== A nav count distribution ==')
for x in cur.execute("""SELECT c, COUNT(*) n FROM (SELECT f.fcode, COUNT(*) c FROM fund f JOIN fund_nav_daily d ON d.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY f.fcode) GROUP BY c ORDER BY c"""):
    print(dict(x))
print('\n== fee/holding cols ==')
for t in ('fund_fee_meta','fund_profile','fund_holding_policy','fund_share_class'):
    try: print(t, [c[1] for c in cur.execute(f'PRAGMA table_info("{t}")')])
    except Exception as e: print(t, e)

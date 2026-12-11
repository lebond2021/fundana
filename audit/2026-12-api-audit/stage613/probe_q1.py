import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
print('== gen100 context ==')
for r in cur.execute("SELECT context_id, business_date, nav_as_of, universe_size, screening_size, unknown_lifecycle, pending_size, stale_size, pools_json FROM run_context_v2 WHERE context_id=?", (CTX,)):
    d=dict(r)
    pj=d.pop('pools_json')
    print(json.dumps(d, ensure_ascii=False))
    print('pools_json:', pj[:1500])
print('\n== universe_scope_v2 distinct pool/reason for gen100 ==')
for r in cur.execute("SELECT pool, reason, included, COUNT(*) n FROM universe_scope_v2 WHERE context_id=? GROUP BY pool, reason, included ORDER BY n DESC", (CTX,)):
    print(dict(r))
print('\n== A: first_seen 2026-12-08 ==')
print(cur.execute("SELECT COUNT(*) FROM fund WHERE first_seen_date='2026-12-08'").fetchone()[0])
print('\n== A by type_group ==')
for r in cur.execute("SELECT type_group, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' GROUP BY type_group ORDER BY n DESC"):
    print(dict(r))
print('\n== A by type_text ==')
for r in cur.execute("SELECT type_text, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' GROUP BY type_text ORDER BY n DESC"):
    print(dict(r))
print('\n== A name suffix (last char) ==')
for r in cur.execute("SELECT substr(name,-1,1) s, COUNT(*) n FROM fund WHERE first_seen_date='2026-12-08' GROUP BY s ORDER BY n DESC LIMIT 15"):
    print(dict(r))
print('\n== A lifecycle_state ==')
for r in cur.execute("SELECT l.lifecycle_state, l.disclosure_state, l.availability_state, COUNT(*) n FROM fund f LEFT JOIN fund_lifecycle_state l ON l.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY 1,2,3 ORDER BY n DESC"):
    print(dict(r))
print('\n== A nav presence ==')
for r in cur.execute("""SELECT CASE WHEN n.fcode IS NULL THEN 'no_nav' ELSE 'has_nav' END k, COUNT(*) n,
  SUM(CASE WHEN substr(f.name,-1,1)='T' THEN 1 ELSE 0 END) t_suffix
  FROM fund f LEFT JOIN (SELECT DISTINCT fcode FROM fund_nav_daily) n ON n.fcode=f.fcode
  WHERE f.first_seen_date='2026-12-08' GROUP BY k"""):
    print(dict(r))
print('\n== A nav point distribution (has nav) ==')
for r in cur.execute("""SELECT cnt, COUNT(*) n FROM (
 SELECT f.fcode, (SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=f.fcode) cnt
 FROM fund f WHERE f.first_seen_date='2026-12-08') GROUP BY cnt ORDER BY cnt LIMIT 20"""):
    print(dict(r))
print('\n== A in scope gen100 by pool ==')
for r in cur.execute("""SELECT COALESCE(u.pool,'NOT_IN_SCOPE') pool, COUNT(*) n,
 SUM(CASE WHEN substr(f.name,-1,1)='T' THEN 1 ELSE 0 END) t_suffix
 FROM fund f LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=?
 WHERE f.first_seen_date='2026-12-08' GROUP BY pool ORDER BY n DESC""", (CTX,)):
    print(dict(r))
print('\n== A scope included/reason ==')
for r in cur.execute("""SELECT COALESCE(CAST(u.included AS TEXT),'none') inc, COALESCE(u.reason,'-') reason, COUNT(*) n
 FROM fund f LEFT JOIN universe_scope_v2 u ON u.fcode=f.fcode AND u.context_id=?
 WHERE f.first_seen_date='2026-12-08' GROUP BY inc, reason ORDER BY n DESC""", (CTX,)):
    print(dict(r))

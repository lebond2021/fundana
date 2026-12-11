import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
CTX='fa94fec445ca93e832e239f00a77bf48'
RUN='20261211T073000-daily-62d1fd'
print('== fund_coverage flags for 221 (latest run) ==')
for x in cur.execute("""SELECT flags_json, COUNT(*) n FROM fund_coverage WHERE run_id=? AND fcode IN (SELECT fcode FROM fund WHERE first_seen_date='2026-12-08') GROUP BY 1 ORDER BY n DESC LIMIT 10""",(RUN,)):
    print(dict(x))
print('\n== fund_coverage for a known pending (first_seen 12-08, nav 1-4 pts) ==')
for x in cur.execute("""SELECT c.fcode, f.name, c.nav_points, c.flags_json FROM fund_coverage c JOIN fund f ON f.fcode=c.fcode
 WHERE c.run_id=? AND f.first_seen_date='2026-12-08' AND c.nav_points BETWEEN 1 AND 4 LIMIT 5""",(RUN,)):
    print(dict(x))
print('\n== nav_points distribution for A on latest run ==')
for x in cur.execute("""SELECT c.nav_points, COUNT(*) n FROM fund_coverage c JOIN fund f ON f.fcode=c.fcode WHERE c.run_id=? AND f.first_seen_date='2026-12-08' GROUP BY 1 ORDER BY 1""",(RUN,)):
    print(dict(x))

print('\n== T detail: 15 pairs with nav equality ==')
q = """
SELECT t.fcode tf, t.name tn, s.fcode sf, s.name sn, s.estab_date s_estab,
 (SELECT MIN(nav_date) FROM fund_nav_daily WHERE fcode=t.fcode) t_firstnav,
 (SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=t.fcode) t_n,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date AND b.unit_nav=a.unit_nav WHERE a.fcode=t.fcode) eq_days,
 (SELECT COUNT(*) FROM fund_nav_daily a JOIN fund_nav_daily b ON b.fcode=s.fcode AND b.nav_date=a.nav_date WHERE a.fcode=t.fcode) common_days,
 sc.family_id, sc.class_letter,
 hp_t.lockup_type t_lock, hp_t.effective_days t_days,
 hp_s.lockup_type s_lock, hp_s.effective_days s_days
FROM fund t
JOIN fund s ON s.fcode = (
  SELECT f2.fcode FROM fund f2 WHERE f2.fcode<>t.fcode
   AND (f2.name = substr(t.name,1,length(t.name)-1) OR f2.name = substr(t.name,1,length(t.name)-1)||'A')
   AND f2.name NOT LIKE '%T'
  ORDER BY CASE WHEN substr(f2.name,-1,1)='A' THEN 0 ELSE 1 END, f2.fcode LIMIT 1)
LEFT JOIN fund_share_class sc ON sc.fcode=t.fcode
LEFT JOIN fund_holding_policy hp_t ON hp_t.fcode=t.fcode
LEFT JOIN fund_holding_policy hp_s ON hp_s.fcode=s.fcode
WHERE t.first_seen_date='2026-12-08' AND substr(t.name,-1,1)='T'
ORDER BY t.fcode LIMIT 18
"""
for x in cur.execute(q):
    print(dict(x))

print('\n== holding policy distribution for T vs non-T in A ==')
for x in cur.execute("""SELECT CASE WHEN substr(f.name,-1,1)='T' THEN 'T' ELSE 'other' END k, hp.lockup_type, hp.effective_days, COUNT(*) n
 FROM fund f LEFT JOIN fund_holding_policy hp ON hp.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY 1,2,3"""):
    print(dict(x))

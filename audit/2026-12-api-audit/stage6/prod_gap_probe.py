
import json, statistics, sqlite3
c = sqlite3.connect('/app/var/db/fundana.db')
c.row_factory = sqlite3.Row
out = {}
r = c.execute("SELECT fcode,name,type_text,type_group,fund_status,identity_status,first_seen_date FROM fund WHERE fcode='213907'").fetchone()
out['fund_213907'] = dict(r) if r else None
out['nav_213907'] = list(c.execute("SELECT COUNT(*) n, MIN(nav_date) a, MAX(nav_date) b FROM fund_nav_daily WHERE fcode='213907'").fetchone())
out['scope_213907'] = [dict(x) for x in c.execute("SELECT business_date,reason,last_nav_date,nav_on_date FROM universe_scope WHERE fcode='213907' ORDER BY business_date DESC LIMIT 3")]
out['state_213907'] = [dict(x) for x in c.execute("SELECT source_id,key,last_status,last_success_at FROM source_state WHERE key='213907' LIMIT 6")]
out['queue'] = [dict(x) for x in c.execute("SELECT reason, COUNT(*) n, SUM(gave_up_at IS NOT NULL) gu, SUM(attempts>0) tried FROM nav_gap_queue GROUP BY reason")]
rows = list(c.execute("""
SELECT q.fcode, q.gap_date,
 (SELECT COUNT(*) FROM fund_nav_daily n WHERE n.fcode=q.fcode
    AND n.nav_date>=date(q.gap_date,'-60 day') AND n.nav_date<=q.gap_date AND n.unit_nav IS NOT NULL) dens60
FROM nav_gap_queue q WHERE q.reason='historical_gap'"""))
dens = [int(r[2] or 0) for r in rows]
out['hist_gap_rows'] = len(rows)
out['dens_hist'] = {'lt10': sum(1 for d in dens if d < 10), 'lt20': sum(1 for d in dens if d < 20),
                    'ge20': sum(1 for d in dens if d >= 20), 'median': statistics.median(dens) if dens else None}
rows2 = list(c.execute("""SELECT fcode, COUNT(*) n FROM fund_nav_daily
WHERE nav_date>='2026-10-09' AND nav_date<='2026-12-08' AND unit_nav IS NOT NULL GROUP BY fcode"""))
counts = [int(r[1]) for r in rows2]
out['fund_cadence_60d'] = {'funds': len(counts), 'le10': sum(1 for x in counts if x <= 10),
                           'le20': sum(1 for x in counts if x <= 20), 'median': statistics.median(counts) if counts else None}
out['missing_attempts'] = [dict(x) for x in c.execute("""SELECT fcode,gap_date,attempts,last_status,gave_up_at
FROM nav_gap_queue WHERE reason='missing_on_as_of' ORDER BY attempts DESC LIMIT 6""")]
print(json.dumps(out, ensure_ascii=False, indent=2, default=str))

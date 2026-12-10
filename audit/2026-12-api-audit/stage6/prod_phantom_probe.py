
import json, statistics, sqlite3
c = sqlite3.connect('/app/var/db/fundana.db')
out = {}
q = list(c.execute("""SELECT fcode, gap_date FROM nav_gap_queue WHERE reason='historical_gap'"""))
out['rows'] = len(q)
out['funds'] = len({r[0] for r in q})
span = []
for fcode, gd in q:
    prev = c.execute("SELECT MAX(nav_date) FROM fund_nav_daily WHERE fcode=? AND nav_date<? AND unit_nav IS NOT NULL", (fcode, gd)).fetchone()[0]
    nxt = c.execute("SELECT MIN(nav_date) FROM fund_nav_daily WHERE fcode=? AND nav_date>? AND unit_nav IS NOT NULL", (fcode, gd)).fetchone()[0]
    if prev and nxt:
        import datetime as dt
        d1 = dt.date.fromisoformat(prev); d2 = dt.date.fromisoformat(nxt)
        span.append((d2 - d1).days)
    else:
        span.append(None)
ok = [s for s in span if s is not None]
out['with_neighbors'] = len(ok)
out['span_gt5'] = sum(1 for s in ok if s > 5)
out['span_gt3'] = sum(1 for s in ok if s > 3)
out['span_le3'] = sum(1 for s in ok if s <= 3)
out['span_median'] = statistics.median(ok) if ok else None
out['span_hist'] = {k: sum(1 for s in ok if s == k) for k in range(2, 9)}
out['span_gt8'] = sum(1 for s in ok if s > 8)
# 应披露未取当日净值：按披露节奏分层
rows = list(c.execute("""
SELECT u.fcode,
 (SELECT COUNT(*) FROM fund_nav_daily n WHERE n.fcode=u.fcode
    AND n.nav_date>='2026-10-09' AND n.nav_date<='2026-12-08' AND n.unit_nav IS NOT NULL) dens60
FROM universe_scope u WHERE u.business_date='2026-12-07' AND u.reason='included'
  AND u.nav_on_date=0"""))
dens = [int(r[1]) for r in rows]
out['missing_today'] = {'n': len(rows), 'daily_ge30': sum(1 for d in dens if d >= 30),
                        'weekly_10_29': sum(1 for d in dens if 10 <= d < 30),
                        'sparse_lt10': sum(1 for d in dens if d < 10),
                        'zero': sum(1 for d in dens if d == 0)}
print(json.dumps(out, ensure_ascii=False, indent=2))

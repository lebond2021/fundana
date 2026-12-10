
import json, sqlite3
c = sqlite3.connect('/app/var/db/fundana.db')
c.row_factory = sqlite3.Row
BD = '2026-12-07'
AS_OF = '2026-12-08'
rows = list(c.execute("""
SELECT u.fcode, u.nav_on_date, u.last_nav_date,
 (SELECT COUNT(*) FROM fund_nav_daily n WHERE n.fcode=u.fcode
    AND n.nav_date>='2026-10-09' AND n.nav_date<='2026-12-08' AND n.unit_nav IS NOT NULL) dens60
FROM universe_scope u WHERE u.business_date=? AND u.reason='included'""", (BD,)))
def bucket(d):
    if d >= 30: return 'daily'
    if d >= 10: return 'weekly'
    if d > 0: return 'sparse'
    return 'zero'
out = {'business_date': BD, 'as_of': AS_OF, 'total': len(rows), 'buckets': {}}
import datetime as dt
for b in ('daily', 'weekly', 'sparse', 'zero'):
    sub = [r for r in rows if bucket(int(r['dens60'])) == b]
    cov = sum(1 for r in sub if r['nav_on_date'])
    out['buckets'][b] = {'n': len(sub), 'covered_on_as_of': cov,
                         'pct': round(100.0 * cov / len(sub), 2) if sub else None}
out['covered_total'] = sum(1 for r in rows if r['nav_on_date'])
out['coverage_pct'] = round(100.0 * out['covered_total'] / len(rows), 2)
# 有效覆盖：净值日期落在「自身披露节奏」窗口内（daily 3 天 / weekly 10 天 / sparse 45 天）
def eff(r):
    ln = r['last_nav_date']
    if not ln: return False
    b = bucket(int(r['dens60']))
    win = {'daily': 3, 'weekly': 10, 'sparse': 45, 'zero': 0}[b]
    if win == 0: return False
    return (dt.date.fromisoformat(AS_OF) - dt.date.fromisoformat(ln)).days <= win
eff_n = sum(1 for r in rows if eff(r))
out['effective_covered'] = eff_n
out['effective_pct'] = round(100.0 * eff_n / len(rows), 2)
# 缺口主因：未覆盖中，last_nav 距今 > 7 天 / <= 7 天
gap = [r for r in rows if not r['nav_on_date']]
out['uncovered'] = len(gap)
out['uncovered_last_nav_le7d'] = sum(1 for r in gap if r['last_nav_date'] and (dt.date.fromisoformat(AS_OF) - dt.date.fromisoformat(r['last_nav_date'])).days <= 7)
out['uncovered_never'] = sum(1 for r in gap if not r['last_nav_date'])
print(json.dumps(out, ensure_ascii=False, indent=2))


import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
def one(sql, *a): return c.execute(sql, a).fetchone()
def q(sql, *a): return [dict(r) for r in c.execute(sql, a)]

print('== A. 池口径（2026-12-07 universe_scope）==')
for r in q("select reason, count(*) n, sum(included) inc from universe_scope where business_date='2026-12-07' group by reason order by n desc"):
    print('  ', r)

print('== B. 514 只新发现基金（first_seen=2026-12-08）==')
print('  total', one("select count(*) from fund where first_seen_date='2026-12-08'")[0])
for r in q("""select
  sum(case when estab_date is null then 1 else 0 end) estab_null,
  sum(case when last_nav is null then 1 else 0 end) no_nav,
  sum(case when last_nav='2026-12-07' then 1 else 0 end) nav_1207,
  sum(case when last_nav='2026-12-04' then 1 else 0 end) nav_1204,
  sum(case when last_nav<'2026-12-01' then 1 else 0 end) older
  from (select f.fcode, f.estab_date,
          (select max(nav_date) from fund_nav_daily n where n.fcode=f.fcode) last_nav
        from fund f where f.first_seen_date='2026-12-08')"""):
    print('  ', r)

print('== C. 模拟 bd=2026-12-09 的分类（纯 SQL 复刻 classify 规则，grace=90 stale=365）==')
rows = q("""
select f.fcode, f.fund_status, f.estab_date, f.first_seen_date,
  (select min(nav_date) from fund_nav_daily n where n.fcode=f.fcode) first_nav,
  (select max(nav_date) from fund_nav_daily n where n.fcode=f.fcode) last_nav,
  (select count(*) from fund_nav_daily n where n.fcode=f.fcode and n.nav_date='2026-12-09' and n.unit_nav is not null) nav_on
from fund f""")
from datetime import date
def d(s):
    try: return date.fromisoformat(s)
    except Exception: return None
bd = date(2026,12,9); grace=90; stale=365
from collections import Counter
cnt = Counter(); inc=0
for r in rows:
    st=(r['fund_status'] or '')
    if st in ('liquidated','merged'): cnt['lifecycle_'+st]+=1; continue
    e=d(r['estab_date'])
    if e and e>bd: cnt['not_yet_effective']+=1; continue
    if r['first_seen_date'] and d(r['first_seen_date']) and d(r['first_seen_date'])>=bd: cnt['discovered_today']+=1; continue
    ln=d(r['last_nav'])
    if not ln:
        if e and (bd-e).days<=grace: cnt['grace_new_fund']+=1; inc+=1
        else: cnt['no_nav_never']+=1
        continue
    if (bd-ln).days>stale: cnt['stale_no_nav']+=1; continue
    cnt['included']+=1; inc+=1
print('  ', dict(cnt), 'included=', inc)
print('  其中 12-08 新发现 514 只的归类：')
new = [r for r in rows if r['first_seen_date']=='2026-12-08']
c2=Counter()
for r in new:
    st=(r['fund_status'] or '')
    if st in ('liquidated','merged'): c2['lifecycle_'+st]+=1; continue
    e=d(r['estab_date']); ln=d(r['last_nav'])
    if e and e>bd: c2['not_yet_effective']+=1; continue
    if not ln:
        c2['grace_new_fund' if (e and (bd-e).days<=grace) else 'no_nav_never']+=1; continue
    if (bd-ln).days>stale: c2['stale_no_nav']+=1; continue
    c2['included']+=1
print('  ', dict(c2))

print('== D. 139 no_nav_never / 28 stale_no_nav 明细（12-07 池）==')
for r in q("""select reason, count(*) n,
   sum(case when estab_date is null then 1 else 0 end) estab_null,
   min(estab_date) min_estab, max(estab_date) max_estab,
   sum(case when last_nav_date is null then 1 else 0 end) null_lastnav,
   min(last_nav_date) min_last, max(last_nav_date) max_last
   from universe_scope where business_date='2026-12-07' and reason in ('no_nav_never','stale_no_nav') group by reason"""):
    print('  ', r)
print('  no_nav_never 中确实从无任何净值的：', one("""select count(*) from universe_scope s where s.business_date='2026-12-07' and s.reason='no_nav_never'
   and not exists(select 1 from fund_nav_daily n where n.fcode=s.fcode)""")[0])
print('  stale_no_nav 的 last_nav 分布：', q("select last_nav_date, count(*) n from universe_scope where business_date='2026-12-07' and reason='stale_no_nav' group by last_nav_date order by last_nav_date desc limit 8"))

print('== E. 覆盖率口径 ==')
tot = one("select count(*) from fund")[0]
active = one("select count(*) from fund where coalesce(fund_status,'') not in ('liquidated','merged')")[0]
pool = one("select count(*) from universe_scope where business_date='2026-12-07' and included=1")[0]
nav_pool = one("""select count(distinct n.fcode) from fund_nav_daily n join universe_scope s on s.fcode=n.fcode
   and s.business_date='2026-12-07' and s.included=1 where n.nav_date='2026-12-07' and n.unit_nav is not null""")[0]
nav_all = one("select count(distinct fcode) from fund_nav_daily where nav_date='2026-12-07' and unit_nav is not null")[0]
print('  全部 fund', tot, '| active', active, '| 池', pool, '| 池内 12-07 有净值', nav_pool,
      '| 覆盖率(池)', round(100.0*nav_pool/pool,2), '| 全市场 12-07 有净值', nav_all,
      '| 覆盖率(active)', round(100.0*nav_all/active,2))

print('== F. 连续未取得净值 / 待补全 ==')
print('  active 中 last_nav < 2026-12-07 的：', one("""select count(*) from fund f where coalesce(f.fund_status,'') not in ('liquidated','merged')
  and coalesce((select max(nav_date) from fund_nav_daily n where n.fcode=f.fcode),'') < '2026-12-07'""")[0])
print('  active 中从无净值的：', one("""select count(*) from fund f where coalesce(f.fund_status,'') not in ('liquidated','merged')
  and not exists(select 1 from fund_nav_daily n where n.fcode=f.fcode)""")[0])
print('  12-04→12-07 池内缺口(fcode,date) 估算：', one("""select count(*) from universe_scope s
  where s.business_date='2026-12-07' and s.included=1
  and exists(select 1 from fund_nav_daily n where n.fcode=s.fcode and n.nav_date='2026-12-04')
  and not exists(select 1 from fund_nav_daily n2 where n2.fcode=s.fcode and n2.nav_date='2026-12-07')""")[0])

print('== G. nav_gap_queue ==')
print('  rows', one("select count(*) from nav_gap_queue")[0], 'open', one("select count(*) from nav_gap_queue where resolved_at is null")[0],
      'resolved', one("select count(*) from nav_gap_queue where resolved_at is not null")[0])
for r in q("select last_status, count(*) n, min(gap_date) mn, max(gap_date) mx from nav_gap_queue group by last_status order by n desc limit 8"): print('  ', r)
print('  oldest open:', q("select fcode,gap_date,attempts,first_seen_at from nav_gap_queue where resolved_at is null order by gap_date limit 5"))

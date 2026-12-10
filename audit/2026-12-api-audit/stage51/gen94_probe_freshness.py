#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen94_probe_freshness.py -- STAGE51 只读取证：freshness_json 关键字段 / nav_cross_check 旧口径 / 指标覆盖池。

用法：
  docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_freshness.py
"""
import json, sqlite3

DB = 'file:/app/var/db/fundana.db?mode=ro'
A = '20261208T073224-screen-75f289'
B = '20261208T132728-screen-4553f3'
CONTRA = 'fundana-risk-2026.11.6'

con = sqlite3.connect(DB, uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()


def rows(sql, args=()):
    cur.execute(sql, args)
    return [dict(r) for r in cur.fetchall()]


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


print('===== 1. freshness_json 关键字段（A vs B） =====')
out = {}
for tag, rid in (('A', A), ('B', B)):
    fj = one('select freshness_json from screen_run where run_id=?', (rid,))['freshness_json']
    d = json.loads(fj)
    nav, met = d.get('nav') or {}, d.get('metric') or {}
    out[tag] = {
        'status': d.get('status'),
        'as_of': d.get('as_of'),
        'business_date': d.get('business_date'),
        'nav.status': nav.get('status'),
        'nav.effective_date': nav.get('effective_date'),
        'nav.effective_coverage_pct': nav.get('effective_coverage_pct'),
        'nav.max_date': nav.get('max_date'),
        'nav.max_coverage_pct': nav.get('max_coverage_pct'),
        'nav.universe': nav.get('universe'),
        'nav.lag_days': nav.get('lag_days'),
        'nav.business_lag_days': nav.get('business_lag_days'),
        'nav.as_of_frozen': nav.get('as_of_frozen'),
        'nav.recomputed_effective_date': nav.get('recomputed_effective_date'),
        'metric.status': met.get('status'),
        'metric.as_of': met.get('as_of'),
        'metric.current_pct': met.get('current_pct'),
        'metric.fresh_pct': met.get('fresh_pct'),
        'metric.missing_pct': met.get('missing_pct'),
        'metric.current': met.get('current'),
        'metric.missing': met.get('missing'),
        'metric.denominator': met.get('denominator'),
        'metric.lookahead_rows': met.get('lookahead_rows'),
        'warnings': d.get('warnings'),
        'publication_ok': d.get('publication_ok'),
        'universe_source': d.get('universe_source'),
    }
print(json.dumps(out, ensure_ascii=False, indent=1))

print('===== 2. nav_cross_check 旧口径（business_date 分布） =====')
print(json.dumps(rows(
    'select business_date, count(*) n from nav_cross_check group by 1 order by 1 desc limit 10'),
    ensure_ascii=False, indent=1))
print(json.dumps(rows(
    "select status, count(*) n from nav_cross_check where business_date='2026-12-08' group by 1 order by n desc"),
    ensure_ascii=False, indent=1))
print(json.dumps(rows(
    "select status, count(*) n from nav_cross_check where business_date='2026-12-07' group by 1 order by n desc"),
    ensure_ascii=False, indent=1))

print('===== 3. 指标覆盖池（B 的 metric.denominator=7763 拆解） =====')
pool = """
 with pool as (
   select distinct n.fcode from fund_nav_daily n join fund f on f.fcode=n.fcode
   where n.nav_date='2026-12-07' and n.unit_nav is not null and f.type_group='bond'
     and coalesce(f.fund_status,'') not in ('liquidated','merged'))
"""
print(json.dumps(one(pool + """
 select (select count(*) from pool) pool_n,
        (select count(*) from pool where fcode in
           (select fcode from fund_metric_daily where as_of='2026-12-07' and formula_contract='%s')) with_metric,
        (select count(*) from pool where fcode not in
           (select fcode from fund_metric_daily where as_of='2026-12-07' and formula_contract='%s')) no_metric
""" % (CONTRA, CONTRA)), ensure_ascii=False, indent=1))

print('===== 4. 净值与指标表的最新日期 =====')
print(json.dumps({
    'fund_nav_daily_max': one('select max(nav_date) d from fund_nav_daily'),
    'rows_12_07': one("select count(*) n from fund_nav_daily where nav_date='2026-12-07' and unit_nav is not null"),
    'rows_12_04': one("select count(*) n from fund_nav_daily where nav_date='2026-12-04' and unit_nav is not null"),
    'fund_metric_daily_max_1207': one(
        "select count(*) n, count(distinct fcode) codes from fund_metric_daily where as_of='2026-12-07'"),
    'fund_metric_daily_contract': rows(
        "select formula_contract, count(*) n from fund_metric_daily where as_of='2026-12-07' group by 1"),
    'fund_metric_snapshot_latest': one('select as_of, count(*) n from fund_metric_snapshot group by 1 order by 1 desc limit 1'),
    'fund_metric_max_end_date': one('select max(end_date) d, count(*) n from fund_metric where period_days=365'),
}, ensure_ascii=False, indent=1))

print('===== 5. A 的 universe=8770 与 B 的 pool=8089 对账 =====')
print(json.dumps({
    'universe_scope_1207': rows(
        "select reason, count(*) n from universe_scope where business_date='2026-12-07' group by 1 order by n desc"),
    'universe_scope_1208': one("select count(*) n from universe_scope where business_date='2026-12-08'"),
    'active_bond_fund_table': one(
        "select count(*) n from fund where type_group='bond' and coalesce(fund_status,'') not in ('liquidated','merged')"),
    'fund_total': one('select count(*) n from fund'),
}, ensure_ascii=False, indent=1))

print('===== 6. A 的 reason_codes 与 lookahead 佐证 =====')
print(json.dumps({
    'a_input_by_layer': rows(
        'select layer_reached, passed, count(*) n from screen_run_input where run_id=? group by 1,2 order by 1', (A,)),
    'a_metric_lookahead_rows': one(
        "select count(*) n from screen_run_input where run_id=? and reason_codes_json like '%metric_lookahead%'", (A,)),
    'a_metric_json_end_date_1207': one(
        """select count(*) n from screen_run_input where run_id=?
           and metric_json like '%"end_date": "2026-12-07"%'""", (A,)),
    'a_nav_last_date': rows(
        'select nav_last_date, count(*) n from screen_run_input where run_id=? group by 1 order by n desc limit 6', (A,)),
    'b_input_by_layer': rows(
        'select layer_reached, passed, count(*) n from screen_run_input where run_id=? group by 1,2 order by 1', (B,)),
}, ensure_ascii=False, indent=1))

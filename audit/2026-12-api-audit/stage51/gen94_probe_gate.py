#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen94_probe_gate.py -- STAGE51 只读取证：生产版 publication_gate 存量 + 新版 gate.py 各 check 的输入事实。

用法：
  docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_gate.py

注意：本脚本只读。新版门禁（工作树 fund/fundana/publish/gate.py）在 0045 库上无法原样运行
（screen_run 无 context_id 列），这里逐条给出它需要的输入事实，判定见 gen94_evidence.md。
"""
import json, sqlite3

DB = 'file:/app/var/db/fundana.db?mode=ro'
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


print('===== 1. 生产版 publication_gate（Gen94）逐条 check =====')
g = one('select * from publication_gate where run_id=?', (B,))
print(json.dumps({'status': g['status'],
                  'blocks': json.loads(g['blocks_json']),
                  'warnings': json.loads(g['warnings_json']),
                  'created_at': g['created_at']}, ensure_ascii=False, indent=1))
for ch in json.loads(g['checks_json']):
    print('%-26s | %-5s | %-14s | %s' % (
        ch.get('code'), ch.get('severity'), ch.get('status'), ch.get('detail')))

print('===== 2. 新版门禁前置：0046 结构存在性 =====')
tabs = [r['name'] for r in rows("select name from sqlite_master where type='table'")]
print(json.dumps({
    'run_context_v2': 'run_context_v2' in tabs,
    'validation_batch': 'validation_batch' in tabs,
    'universe_scope_v2': 'universe_scope_v2' in tabs,
    'screen_run_has_context_id': 'context_id' in [r['name'] for r in rows('pragma table_info(screen_run)')],
    'run_context_has_context_id': 'context_id' in [r['name'] for r in rows('pragma table_info(run_context)')],
    'nav_cross_check_has_batch_id': 'batch_id' in [r['name'] for r in rows('pragma table_info(nav_cross_check)')],
    'nav_cross_check_has_date_class': 'date_class' in [r['name'] for r in rows('pragma table_info(nav_cross_check)')],
    'publication_has_context_id': 'context_id' in [r['name'] for r in rows('pragma table_info(publication)')],
    'migrations_max': rows('select version, applied_at from schema_migration order by version desc limit 2'),
}, ensure_ascii=False, indent=1))

print('===== 3. validation_context 的输入（runcontext.load_by_run 命中哪张表） =====')
print(json.dumps({
    'legacy_run_context_for_screen_run': rows(
        'select * from run_context where screen_run_id=? or run_id=?', (B, B)),
}, ensure_ascii=False, indent=1))

print('===== 4. validation_batch / validation_hard_block 的输入 =====')
print(json.dumps({
    'batch_for_nav_as_of': rows(
        "select pair_kind, basis, status, count(*) n from nav_cross_check "
        "where business_date='2026-12-07' group by 1,2,3"),
    'batch_for_business_date': rows(
        "select pair_kind, basis, status, count(*) n from nav_cross_check "
        "where business_date='2026-12-08' group by 1,2,3 order by n desc"),
    'cross_source_12_07': one(
        "select count(*) n, count(distinct date_a) d from nav_cross_check "
        "where business_date='2026-12-07' and pair_kind='cross_source'"),
}, ensure_ascii=False, indent=1))

print('===== 5. pit_provenance 的输入（metric PIT 来源） =====')
print(json.dumps({
    'snapshot_as_of_1207': one(
        "select count(*) n from fund_metric_snapshot where as_of='2026-12-07' and formula_contract=?", (CONTRA,)),
    'snapshot_latest': rows(
        'select as_of, formula_contract, count(*) n from fund_metric_snapshot group by 1,2 order by 1 desc limit 3'),
    'daily_as_of_1207': one(
        "select count(*) n, count(distinct fcode) codes from fund_metric_daily "
        "where as_of='2026-12-07' and formula_contract=?", (CONTRA,)),
    'fund_metric_max_end_date': one(
        'select max(end_date) d, count(*) n from fund_metric where period_days=365 and formula_contract=?', (CONTRA,)),
    'fund_metric_end_date_gt_1207': one(
        "select count(*) n from fund_metric where period_days=365 and end_date>'2026-12-07' and formula_contract=?", (CONTRA,)),
}, ensure_ascii=False, indent=1))

print('===== 6. stale_publication / comparability_freshness 的输入 =====')
print(json.dumps({
    'fund_nav_daily_max': one('select max(nav_date) d from fund_nav_daily'),
    'fund_metric_daily_max': one('select max(as_of) d from fund_metric_daily'),
    'comparability_latest': rows(
        'select as_of, formula_contract, count(*) n from fund_metric_comparability '
        'where period_days=365 group by 1,2 order by 1 desc limit 3'),
}, ensure_ascii=False, indent=1))

print('===== 7. data_staleness / benchmark_index / forward_not_ready 的输入 =====')
print(json.dumps({
    'holding_period': one('select max(report_period) d from fund_holding_bond'),
    'fee_meta': one('select max(observed_at) d from fund_fee_meta'),
    'scale_history': one('select max(report_period) d from fund_scale_history'),
    'profile_updated': one('select max(updated_at) d from fund_profile'),
    'cbc_index_max': one("select max(trade_date) d from market_index_daily where index_code='CBC_CFZS_00'"),
    'forward_obs': rows("select status, count(*) n from forward_observation group by 1 order by n desc limit 5"),
}, ensure_ascii=False, indent=1))

print('===== 8. source_state（source_incomplete / source_disabled 输入） =====')
print(json.dumps(rows(
    'select source_id, max(last_success_at) last_success_at, max(last_status) last_status, count(*) n '
    'from source_state group by 1 order by 1'), ensure_ascii=False, indent=1))

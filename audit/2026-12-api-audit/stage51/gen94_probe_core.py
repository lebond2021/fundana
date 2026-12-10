#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gen94_probe_core.py -- STAGE51 只读取证：screen_run / run / publication / revision 目录 / run_context。

用法（只读，不写库）：
  docker exec -i fundana-api python - < audit/2026-12-api-audit/stage51/gen94_probe_core.py

对照的两次 screen_run：
  A = 20261208T073224-screen-75f289  早间失败轮（daily 20261208T073001-daily-ab8b5c failed）
  B = 20261208T132728-screen-4553f3  真正 Gen94 成功轮（daily 20261208T132458-daily-d710f9 success）
"""
import json, os, sqlite3

DB = 'file:/app/var/db/fundana.db?mode=ro'
A = '20261208T073224-screen-75f289'
B = '20261208T132728-screen-4553f3'
RUN_A = '20261208T073001-daily-ab8b5c'
RUN_B = '20261208T132458-daily-d710f9'
REV = '/app/reports/runs/%s/revisions/48069f312c1548bea388553e2815cfc2' % B

con = sqlite3.connect(DB, uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()


def rows(sql, args=()):
    cur.execute(sql, args)
    return [dict(r) for r in cur.fetchall()]


def one(sql, args=()):
    r = rows(sql, args)
    return r[0] if r else None


print('===== 1. screen_run 全列 =====')
print(json.dumps({
    'A': one('select * from screen_run where run_id=?', (A,)),
    'B': one('select * from screen_run where run_id=?', (B,)),
}, ensure_ascii=False, indent=1))

print('===== 2. run 表对应行 =====')
print(json.dumps(rows(
    'select * from run where run_id in (?,?,?,?)',
    (RUN_A, A, RUN_B, B)), ensure_ascii=False, indent=1))

print('===== 3. run_stage publish_precheck =====')
print(json.dumps(rows(
    "select run_id, seq, stage, status, recorded_at, detail_json from run_stage "
    "where stage='publish_precheck' and run_id in (?,?)", (RUN_A, RUN_B)),
    ensure_ascii=False, indent=1))

print('===== 4. publication / publication_attempt（Gen94） =====')
print(json.dumps({
    'publication_gen94': rows(
        'select * from publication where generation=94'),
    'publication_prev3': rows(
        'select generation, publication_id, run_id, created_at, nav_as_of, metric_as_of, status '
        'from publication where generation>=91 order by generation desc'),
    'attempt_all': rows(
        'select attempt_id, run_id, started_at, finished_at, status, generation, '
        'revision_id, stage, detail from publication_attempt order by attempt_id'),
    'attempt_for_A_run': rows(
        'select * from publication_attempt where run_id=?', (RUN_A,)),
}, ensure_ascii=False, indent=1))

print('===== 5. revision 目录文件清单 =====')
if os.path.isdir(REV):
    top = sorted(os.listdir(REV))
    cnt = {}
    for d in top:
        p = os.path.join(REV, d)
        cnt[d] = len(os.listdir(p)) if os.path.isdir(p) else os.path.getsize(p)
    total = 0
    for root, dirs, files in os.walk(REV):
        total += len(files)
    print(json.dumps({'path': REV, 'top_level': top, 'per_entry': cnt,
                      'total_files_recursive': total}, ensure_ascii=False, indent=1))
else:
    print(json.dumps({'path': REV, 'exists': False}))

print('===== 6. validated.json / publication_state.json 关键字段 =====')
for fn in ('validated.json',):
    p = os.path.join(REV, fn)
    if os.path.exists(p):
        d = json.load(open(p, encoding='utf-8'))
        g = d.get('gate') or {}
        print(json.dumps({
            'file': fn,
            'schema_version': d.get('schema_version'),
            'publication_id': d.get('publication_id'),
            'gate_status': g.get('status'),
            'gate_checks': len(g.get('checks') or []),
            'gate_created_at': g.get('created_at'),
        }, ensure_ascii=False, indent=1))
    else:
        print(json.dumps({'file': fn, 'exists': False}))
for p in ('/app/reports/publication_state.json',):
    if os.path.exists(p):
        print(json.dumps({'file': p, 'content': json.load(open(p, encoding='utf-8'))},
                         ensure_ascii=False, indent=1))
    else:
        print(json.dumps({'file': p, 'exists': False}))

print('===== 7. run_context（全库） =====')
print(json.dumps(rows('select * from run_context'), ensure_ascii=False, indent=1))

print('===== 8. universe_scope reason 分布 =====')
print(json.dumps(rows(
    'select business_date, reason, count(*) n from universe_scope '
    'group by 1,2 order by 1, n desc'), ensure_ascii=False, indent=1))
print(json.dumps(rows(
    'select business_date, count(*) n, count(distinct fcode) codes, min(created_at) c0, max(created_at) c1 '
    'from universe_scope group by 1'), ensure_ascii=False, indent=1))

print('===== 9. 表/列存在性（0046 新增物是否已上线） =====')
tabs = [r['name'] for r in rows("select name from sqlite_master where type='table' order by 1")]
print(json.dumps({
    'tables_total': len(tabs),
    'has_run_context_v2': 'run_context_v2' in tabs,
    'has_universe_scope_v2': 'universe_scope_v2' in tabs,
    'has_validation_batch': 'validation_batch' in tabs,
    'has_daily_lock': 'daily_lock' in tabs,
    'screen_run_cols': [r['name'] for r in rows('pragma table_info(screen_run)')],
    'nav_cross_check_cols': [r['name'] for r in rows('pragma table_info(nav_cross_check)')],
    'schema_migration_cols': [r['name'] for r in rows('pragma table_info(schema_migration)')],
    'schema_migration_rows': rows('select * from schema_migration order by rowid desc limit 3'),
}, ensure_ascii=False, indent=1))

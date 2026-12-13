
import sqlite3, json
DB = 'file:/app/var/db/fundana.db?mode=ro'
c = sqlite3.connect(DB, uri=True); c.row_factory = sqlite3.Row
q = lambda s, p=(): [dict(r) for r in c.execute(s, p).fetchall()]
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
CUT = '2026-12-12'   # as-of 边界：computed_at < CUT == 2026-12-11 快照（与 stage616 同口径）

out = {'generated_at': one("SELECT datetime('now','localtime')"), 'db': DB, 'asof_cut': CUT}

out['meta'] = {
    'schema_version': one("SELECT MAX(version) FROM schema_migration"),
    'max_nav_date': one("SELECT MAX(nav_date) FROM fund_nav_daily"),
    'cohort_count': one("SELECT COUNT(*) FROM forward_cohort"),
    'publication_latest': q("SELECT publication_id, generation, created_at, nav_as_of, status FROM publication ORDER BY generation DESC LIMIT 3"),
}

tables = ['forward_cohort', 'forward_member', 'forward_observation', 'forward_observation_revision']
schema = {}
for t in tables:
    cols = q("PRAGMA table_info(%s)" % t)
    idx = q("PRAGMA index_list(%s)" % t)
    idx_detail = []
    for i in idx:
        idx_detail.append({'name': i['name'], 'unique': i['unique'], 'origin': i['origin'],
                           'cols': [x['name'] for x in q("PRAGMA index_info(%s)" % i['name'])]})
    schema[t] = {
        'rows': one("SELECT COUNT(*) FROM %s" % t),
        'pk_cols': [x['name'] for x in cols if x['pk']],
        'columns': [{'name': x['name'], 'type': x['type'], 'notnull': x['notnull'],
                     'dflt': x['dflt_value'], 'pk': x['pk']} for x in cols],
        'indexes': idx_detail,
        'ddl': one("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,)),
    }
out['schema'] = schema

out['cohorts'] = {
    'rows': one("SELECT COUNT(*) FROM forward_cohort"),
    'distinct_cohort_id': one("SELECT COUNT(DISTINCT cohort_id) FROM forward_cohort"),
    'by_business_date': q("SELECT business_date, COUNT(*) n, SUM(COALESCE(is_revision,0)) revisions FROM forward_cohort GROUP BY 1 ORDER BY 1"),
    'by_created_date': q("SELECT substr(created_at,1,10) d, COUNT(*) n FROM forward_cohort GROUP BY 1 ORDER BY 1"),
    'revision_flag': q("SELECT COALESCE(is_revision,0) is_rev, COUNT(*) n FROM forward_cohort GROUP BY 1"),
    'source': q("SELECT source, COUNT(*) n FROM forward_cohort GROUP BY 1"),
    'dup_cohort_id': one("SELECT COUNT(*) FROM (SELECT cohort_id FROM forward_cohort GROUP BY 1 HAVING COUNT(*)>1)"),
}

out['members'] = {
    'rows': one("SELECT COUNT(*) FROM forward_member"),
    'distinct_pairs': one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id, fcode FROM forward_member)"),
    'distinct_cohorts': one("SELECT COUNT(DISTINCT cohort_id) FROM forward_member"),
    'distinct_codes': one("SELECT COUNT(DISTINCT fcode) FROM forward_member"),
    'role_dist': q("SELECT role, COUNT(*) rows, COUNT(DISTINCT cohort_id||'|'||fcode) pairs FROM forward_member GROUP BY 1 ORDER BY 2 DESC"),
    'role_combo_per_pair': q("SELECT combo, COUNT(*) pairs FROM (SELECT cohort_id, fcode, GROUP_CONCAT(role,'+') combo FROM (SELECT cohort_id, fcode, role FROM forward_member GROUP BY cohort_id, fcode, role ORDER BY role) GROUP BY cohort_id, fcode) GROUP BY 1 ORDER BY 2 DESC"),
    'mult_dist': q("SELECT k mult, COUNT(*) pairs, SUM(k-1) extra FROM (SELECT cohort_id, fcode, COUNT(*) k FROM forward_member GROUP BY 1,2) GROUP BY 1 ORDER BY 1"),
    'dup_pairs': one("SELECT COUNT(*) FROM (SELECT cohort_id,fcode FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)"),
    'dup_extra_rows': one("SELECT COALESCE(SUM(k-1),0) FROM (SELECT cohort_id,fcode,COUNT(*) k FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)"),
    'max_mult': one("SELECT COALESCE(MAX(k),0) FROM (SELECT COUNT(*) k FROM forward_member GROUP BY cohort_id,fcode)"),
    'dup_codes': one("SELECT COUNT(DISTINCT fcode) FROM (SELECT cohort_id,fcode FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)"),
    'top_mult': q("SELECT cohort_id, fcode, COUNT(*) k, GROUP_CONCAT(role||':'||matched_to,' | ') detail FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1 ORDER BY k DESC LIMIT 12"),
    'top_codes_by_extra': q("SELECT fcode, SUM(k-1) extra, MAX(k) maxk, COUNT(*) pairs FROM (SELECT cohort_id,fcode,COUNT(*) k FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1) GROUP BY 1 ORDER BY 2 DESC LIMIT 12"),
    'matched_to_nonempty': one("SELECT COUNT(*) FROM forward_member WHERE COALESCE(matched_to,'')<>''"),
    'formal_per_cohort': q("SELECT cohort_id, COUNT(*) n FROM forward_member WHERE role='formal' GROUP BY 1 ORDER BY 1"),
}

out['observations'] = {
    'rows': one("SELECT COUNT(*) FROM forward_observation"),
    'distinct_pk': one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode,horizon_days FROM forward_observation)"),
    'distinct_cohorts': one("SELECT COUNT(DISTINCT cohort_id) FROM forward_observation"),
    'distinct_codes': one("SELECT COUNT(DISTINCT fcode) FROM forward_observation"),
    'by_horizon_status': q("SELECT horizon_days, status, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 1,2"),
    'by_horizon': q("SELECT horizon_days, COUNT(*) n FROM forward_observation GROUP BY 1"),
    'revision_no_dist': q("SELECT revision_no, COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 1"),
    'computed_at_range': one("SELECT MIN(computed_at)||' .. '||MAX(computed_at) FROM forward_observation"),
    'last_computed_at_range': one("SELECT COALESCE(MIN(last_computed_at),'(null)')||' .. '||COALESCE(MAX(last_computed_at),'(null)') FROM forward_observation"),
    'end_date_range': one("SELECT MIN(end_date)||' .. '||MAX(end_date) FROM forward_observation"),
    'obs_without_member': one("SELECT COUNT(*) FROM forward_observation o WHERE NOT EXISTS (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)"),
    'obs_without_cohort': one("SELECT COUNT(*) FROM forward_observation o WHERE NOT EXISTS (SELECT 1 FROM forward_cohort c WHERE c.cohort_id=o.cohort_id)"),
    'member_without_obs': one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member) d WHERE NOT EXISTS (SELECT 1 FROM forward_observation o WHERE o.cohort_id=d.cohort_id AND o.fcode=d.fcode)"),
}

out['grid'] = {
    'member_x_horizon': one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member) d JOIN (SELECT DISTINCT cohort_id,horizon_days FROM forward_observation) h ON h.cohort_id=d.cohort_id"),
    'observation_rows': one("SELECT COUNT(*) FROM forward_observation"),
    'join_rows': one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode"),
    'join_distinct_pk': one("SELECT COUNT(*) FROM (SELECT DISTINCT o.cohort_id,o.fcode,o.horizon_days FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode)"),
    'horizons_per_cohort': q("SELECT cohort_id, COUNT(DISTINCT horizon_days) h, COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 1"),
}
out['grid']['cartesian_minus_obs'] = out['grid']['member_x_horizon'] - out['grid']['observation_rows']

out['fanout'] = {
    'extra_total': one("WITH mult AS (SELECT o.cohort_id,o.fcode,o.horizon_days,(SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) m FROM forward_observation o) SELECT COALESCE(SUM(m-1),0) FROM mult WHERE m>1"),
    'by_horizon_status': q("WITH mult AS (SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,(SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) m FROM forward_observation o) SELECT horizon_days, status, COALESCE(reason_code,'(none)') reason_code, SUM(m-1) extra, COUNT(*) rows_with_mult FROM mult WHERE m>1 GROUP BY 1,2,3 ORDER BY 1,4 DESC"),
    'by_mult': q("WITH mult AS (SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,(SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) m FROM forward_observation o) SELECT m mult, COUNT(*) rows, SUM(m-1) extra FROM mult WHERE m>1 GROUP BY 1 ORDER BY 1"),
    'role_attribution': q("WITH d AS (SELECT cohort_id,fcode,COUNT(*) k FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1) SELECT m.role, COUNT(*) member_rows, SUM(d.k-1) extra_attrib FROM d JOIN forward_member m ON m.cohort_id=d.cohort_id AND m.fcode=d.fcode GROUP BY 1"),
}

SQL_201192 = "SELECT COUNT(*) FROM forward_observation"
SQL_224620 = "SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode"
SQL_23428 = "SELECT (SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode) - (SELECT COUNT(*) FROM forward_observation)"
def num(sql, params=()):
    return one(sql, params)
out['reproduced_numbers'] = {
    'sql': {'201192': SQL_201192, '224620': SQL_224620, '23428': SQL_23428},
    'asof_2026_12_11': {
        'obs': num(SQL_201192 + " WHERE computed_at<?", (CUT,)),
        'join': num(SQL_224620 + " WHERE o.computed_at<?", (CUT,)),
        'delta': num(SQL_224620 + " WHERE o.computed_at<?", (CUT,)) - num(SQL_201192 + " WHERE computed_at<?", (CUT,)),
        'matured': num("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND computed_at<?", (CUT,)),
        'matured_30d': num("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND horizon_days=30 AND computed_at<?", (CUT,)),
        'matured_30d_join': num("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured' AND o.horizon_days=30 AND o.computed_at<?", (CUT,)),
        'cohorts': num("SELECT COUNT(*) FROM forward_cohort WHERE created_at<?", (CUT,)),
        'codes': num("SELECT COUNT(DISTINCT fcode) FROM forward_observation WHERE computed_at<?", (CUT,)),
    },
    'current': {
        'obs': num(SQL_201192),
        'join': num(SQL_224620),
        'delta': num(SQL_23428),
        'matured': num("SELECT COUNT(*) FROM forward_observation WHERE status='matured'"),
        'matured_30d': num("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND horizon_days=30"),
        'matured_30d_join': num("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured' AND o.horizon_days=30"),
        'cohorts': num("SELECT COUNT(*) FROM forward_cohort"),
        'codes': num("SELECT COUNT(DISTINCT fcode) FROM forward_observation"),
        'member_rows': num("SELECT COUNT(*) FROM forward_member"),
        'member_pairs': num("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)"),
    },
}

# 台账与当前行的对账改在 Python 侧做：observation_id 是拼接串，SQL 里做 NOT EXISTS 会退化成全表笛卡尔
led = {(r['cohort_id'], r['fcode'], r['horizon_days']): r['n'] for r in q(
    "SELECT cohort_id, fcode, horizon_days, COUNT(*) n FROM forward_observation_revision GROUP BY 1,2,3")}
obs_keys = set()
mismatch = 0
checked = 0
for r in c.execute("SELECT cohort_id, fcode, horizon_days, revision_no FROM forward_observation WHERE revision_no>0"):
    k = (r['cohort_id'], r['fcode'], r['horizon_days'])
    checked += 1
    if int(r['revision_no'] or 0) != int(led.get(k, 0)):
        mismatch += 1
for r in c.execute("SELECT cohort_id, fcode, horizon_days FROM forward_observation"):
    obs_keys.add((r['cohort_id'], r['fcode'], r['horizon_days']))
orphans = sum(1 for k in led if k not in obs_keys)

out['revisions'] = {
    'rows': one("SELECT COUNT(*) FROM forward_observation_revision"),
    'distinct_obs': one("SELECT COUNT(DISTINCT observation_id) FROM forward_observation_revision"),
    'distinct_cohorts': one("SELECT COUNT(DISTINCT cohort_id) FROM forward_observation_revision"),
    'by_reason': q("SELECT COALESCE(reason,'(null)') reason, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC"),
    'by_cohort': q("SELECT cohort_id, COUNT(*) n, MIN(computed_at) mn, MAX(computed_at) mx FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC"),
    'by_computed_date': q("SELECT substr(computed_at,1,10) d, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 1"),
    'revision_no_dist': q("SELECT revision_no, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 1"),
    'is_initial': q("SELECT is_initial, COUNT(*) n FROM forward_observation_revision GROUP BY 1"),
    'transition': q("SELECT COALESCE(prev_status,'(null)') p, new_status, COUNT(*) n FROM forward_observation_revision GROUP BY 1,2 ORDER BY 3 DESC"),
    'same_day_chain': one("SELECT COUNT(*) FROM forward_observation_revision WHERE same_day_revision_of IS NOT NULL"),
    'inputs_version_top': q("SELECT COALESCE(inputs_version,'(null)') v, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC LIMIT 10"),
    'computed_at_distinct': one("SELECT COUNT(DISTINCT computed_at) FROM forward_observation_revision"),
    'per_obs_dist': q("SELECT k, COUNT(*) obs FROM (SELECT observation_id, COUNT(*) k FROM forward_observation_revision GROUP BY 1) GROUP BY 1 ORDER BY 1"),
    'orphans': orphans,
    'revno_mismatch': mismatch,
    'revno_checked': checked,
    'columns': [x['name'] for x in q("PRAGMA table_info(forward_observation_revision)")],
}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))

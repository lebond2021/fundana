
import sqlite3, json, sys, math
from pathlib import Path
sys.path.insert(0, '/app')
from fundana import config, universe, coverage_policy, navcadence
from fundana.fetch import parsers

def log(*a):
    print(' '.join(str(x) for x in a), file=sys.stderr)

CID = '9e1bf771e70f5d8d77fdee306db2986c'
RID = '20261211T213000-daily-4351d5'
BD = '2026-12-11'
PREV = '2026-12-10'
TYPES = 'bond'

conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
cfg = config.load_config(Path('/app'))

ctx_row = conn.execute("SELECT * FROM run_context_v2 WHERE context_id=?", (CID,)).fetchone()
stored = json.loads(ctx_row['pools_json'])
stored_pol = stored['coverage_policy']
stored_by_class = stored_pol['by_class']
log('stored due', stored_pol['due_universe_size'], 'cov', stored_pol['verified_due_covered'])

# ---- reproduce ----
pools = universe.build_pools(conn, cfg, BD, TYPES)
log('pools universe_hash', pools['universe_hash'], 'stored', ctx_row['universe_hash'],
    'match', pools['universe_hash'] == ctx_row['universe_hash'])
log('pools sizes', pools['monitor_size'], pools['should_disclose_size'], pools['screening_size'])

rows = coverage_policy.classify_funds(conn, cfg, BD, BD, types=TYPES, pools=pools)
summ = coverage_policy.summarize(rows, BD, BD)
log('reproduced due', summ['due_universe_size'], 'cov', summ['verified_due_covered'])
diff = {}
for k in ('due_universe_size','verified_due_covered','unknown_or_unverified_due','full_universe_size','unknown_schedule_count'):
    if summ[k] != stored_pol[k]:
        diff[k] = {'stored': stored_pol[k], 'reproduced': summ[k]}
for cls, b in stored_by_class.items():
    rb = summ['by_class'].get(cls)
    if rb != b:
        diff['class_' + cls] = {'stored': b, 'reproduced': rb}
for cls in summ['by_class']:
    if cls not in stored_by_class:
        diff['class_new_' + cls] = {'stored': None, 'reproduced': summ['by_class'][cls]}
log('DIFF', json.dumps(diff, ensure_ascii=False)[:2000])


# ---- reference data ----
snap_sha = conn.execute("SELECT raw_sha256 FROM fetch_log WHERE run_id=? AND source_id='em_nav_snapshot'", (RID,)).fetchone()[0]
blob = conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?", (snap_sha,)).fetchone()[0]
import gzip
txt = gzip.decompress(blob).decode('utf-8', 'replace')
parsed = parsers.parse_nav_snapshot(txt)
snap = {}
for r in parsed['rows']:
    snap[r['code']] = r
log('snapshot showday', parsed['showday'], 'rows', len(parsed['rows']), 'declared', parsed['declared_total'])

canon = {}
for r in conn.execute("SELECT fcode, unit_nav, date_evidence FROM fund_nav_daily WHERE nav_date=?", (PREV,)):
    canon[str(r['fcode'])] = (r['unit_nav'], r['date_evidence'])

meta = {}
for r in conn.execute("SELECT fcode, name, type_text, type_group, fund_status, estab_date, first_seen_date FROM fund"):
    meta[str(r['fcode'])] = dict(r)
sc = {}
for r in conn.execute("SELECT fcode, family_id, class_letter, is_primary FROM fund_share_class"):
    sc[str(r['fcode'])] = dict(r)
life = {}
for r in conn.execute("SELECT fcode, lifecycle_state, disclosure_state, availability_state, obs_freq_days, last_nav_date, evidence FROM fund_lifecycle_state"):
    life[str(r['fcode'])] = dict(r)

gap_q = {}
for r in conn.execute("SELECT * FROM nav_gap_queue ORDER BY gap_date"):
    f = str(r['fcode'])
    gap_q.setdefault(f, []).append(dict(r))
tx_codes = set()
for r in conn.execute("SELECT key FROM fetch_log WHERE run_id=? AND source_id='tx_nav_batch'", (RID,)):
    k = str(r['key'])
    if 'codes=' in k:
        for tok in k.split('codes=', 1)[1].split(','):
            tok = tok.strip()
            if tok.startswith('jj'):
                tx_codes.add(tok[2:])
pzd_codes = set()
for r in conn.execute("SELECT key, status FROM fetch_log WHERE run_id=? AND source_id='em_pzd'", (RID,)):
    pzd_codes.add(str(r['key']))
log('tx batch codes', len(tx_codes), 'pzd codes', len(pzd_codes))


def last_nav(fcode):
    r = conn.execute("SELECT nav_date, unit_nav, acc_nav, date_evidence, nav_source FROM fund_nav_daily WHERE fcode=? AND nav_date<=? ORDER BY nav_date DESC LIMIT 1", (fcode, BD)).fetchone()
    return dict(r) if r else None

def snap_verdict(fcode, has_row):
    row = snap.get(fcode)
    c = canon.get(fcode)
    base = c[0] if c else None
    if row is None:
        return {'in_snapshot': False, 'cause': ('has_row_ok' if has_row else 'not_listed_in_snapshot')}
    u = row.get('unit_nav')
    p = row.get('prev_unit_nav')
    out = {'in_snapshot': True, 'snap_unit_nav': u, 'snap_prev_unit_nav': p,
           'snap_acc_nav': row.get('acc_nav'), 'snap_growth_pct': row.get('growth_pct'),
           'canon_prev_day_unit_nav': base, 'snap_purchase_status': row.get('purchase_status'),
           'snap_redemption_status': row.get('redemption_status')}
    if has_row:
        out['cause'] = 'has_row'
        return out
    if u is None:
        out['cause'] = 'provider_null_value'
    elif base is not None and abs(u - base) <= 1e-6:
        if p is None or abs(p - base) > 1e-6:
            out['cause'] = 'provider_lagged_undisclosed'
        else:
            out['cause'] = 'flat_all_three_inconsistent'
    else:
        out['cause'] = 'provider_has_value_not_written'
    return out

def mk(r):
    f = str(r['fcode'])
    m = meta.get(f, {})
    s = sc.get(f, {})
    l = life.get(f, {})
    ln = last_nav(f)
    q = gap_q.get(f) or []
    qlast = q[-1] if q else None
    has_row = bool(r['nav_on_date'])
    sv = snap_verdict(f, has_row)
    ev_on = None
    if has_row:
        ev_on = conn.execute("SELECT date_evidence, nav_source FROM fund_nav_daily WHERE fcode=? AND nav_date=?", (f, BD)).fetchone()
        ev_on = {'date_evidence': ev_on['date_evidence'], 'nav_source': ev_on['nav_source']} if ev_on else None
    if has_row:
        cause = 'has_nav_row_but_unproven_date' if r['evidence_kind'] == 'unproven' else 'has_nav_row'
    else:
        cause = sv.get('cause')
    return {
        'code': f, 'name': m.get('name'), 'type_text': m.get('type_text'),
        'fund_status': m.get('fund_status'), 'estab_date': m.get('estab_date'),
        'first_seen_date': m.get('first_seen_date'),
        'family_id': s.get('family_id'), 'class_letter': s.get('class_letter'),
        'is_primary': s.get('is_primary'),
        'pool': r['pool'], 'pool_reason': r['pool_reason'],
        'schedule_class': r['schedule_class'], 'schedule_reason': r['schedule_reason'],
        'due_basis': r['due_basis'], 'expected_on_date': r['expected_on_date'],
        'latest_expected': r['latest_expected'], 'cadence_weekday': r['cadence_weekday'],
        'evidence_level': r['evidence_level'], 'date_evidence_on_target': ev_on,
        'nav_on_target': has_row, 'last_nav_date': r['last_nav_date'],
        'last_nav_row': ln, 'nav_td_since': r['nav_td_since'],
        'obs': r['obs'], 'median_gap_td': r['median_gap_td'],
        'share_le3_td': r['share_le3_td'], 'share_4_7_td': r['share_4_7_td'],
        'cadence_strength': r['cadence_strength'], 'usable': r['usable'],
        'lifecycle_state_db': l.get('lifecycle_state'),
        'disclosure_state': l.get('disclosure_state'),
        'availability_state': l.get('availability_state'),
        'obs_freq_days': l.get('obs_freq_days'),
        'snapshot': sv,
        'gap_queue_rows': len(q),
        'gap_queue_last': ({k: qlast.get(k) for k in ('gap_date','gap_state','state_reason','attempts','last_status','last_attempt_at','gave_up_at','reason','schedule_class','evidence_level','next_check_at')} if qlast else None),
        'requested_tx_batch': f in tx_codes,
        'requested_pzd': f in pzd_codes,
        'cause': cause,
    }

gap_rows = [r for r in rows if r['due'] and not (r['nav_on_date'] and r['evidence_kind'] != 'unproven')]
log('gap rows', len(gap_rows))
gaps = [mk(r) for r in gap_rows]


def counts(items, key):
    out = {}
    for it in items:
        k = str(it.get(key))
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: -kv[1]))

by_class_counts = {}
for cls in ('daily','weekly','irregular','unknown_schedule','lifecycle_pending'):
    sub = [g for g in gaps if g['schedule_class'] == cls]
    by_class_counts[cls] = {'n': len(sub),
                            'cause': counts(sub, 'cause'),
                            'evidence_level': counts(sub, 'evidence_level'),
                            'due_basis': counts(sub, 'due_basis')}
log('by_class_counts', json.dumps(by_class_counts, ensure_ascii=False))

# cross tab cause x class
cross = {}
for g in gaps:
    k = g['schedule_class'] + '|' + str(g['cause'])
    cross[k] = cross.get(k, 0) + 1


# weekly not_due (the 9 that make 8374 + 359 = 8733 vs 8742)
weekly_not_due = []
for r in rows:
    if r['in_pool'] and r['schedule_class'] == 'weekly' and not r['due']:
        m = meta.get(str(r['fcode']), {})
        weekly_not_due.append({'code': r['fcode'], 'cadence_weekday': r['cadence_weekday'],
                               'excluded_reason': r['excluded_reason'],
                               'expected_on_date': r['expected_on_date'],
                               'last_nav_date': r['last_nav_date'], 'nav_on_target': r['nav_on_date'],
                               'obs': r['obs'], 'schedule_reason': r['schedule_reason'],
                               'name': m.get('name')})
daily_not_due = []
for r in rows:
    if r['in_pool'] and r['schedule_class'] == 'daily' and not r['due']:
        daily_not_due.append({'code': r['fcode'], 'excluded_reason': r['excluded_reason'],
                              'expected_on_date': r['expected_on_date'], 'last_nav_date': r['last_nav_date']})
pending = []
for r in rows:
    if r['in_pool'] and r['schedule_class'] == 'lifecycle_pending':
        m = meta.get(str(r['fcode']), {})
        pending.append({'code': r['fcode'], 'excluded_reason': r['excluded_reason'],
                        'schedule_reason': r['schedule_reason'], 'obs': r['obs'],
                        'last_nav_date': r['last_nav_date'], 'nav_on_target': r['nav_on_date'],
                        'estab_date': m.get('estab_date'), 'fund_status': m.get('fund_status'),
                        'first_seen_date': m.get('first_seen_date')})
log('weekly_not_due', len(weekly_not_due), 'daily_not_due', len(daily_not_due), 'pending', len(pending))


# unknown_schedule detail (72)
unknown_detail = []
for r in rows:
    if r['in_pool'] and r['schedule_class'] == 'unknown_schedule':
        f = str(r['fcode'])
        m = meta.get(f, {})
        sv = snap_verdict(f, bool(r['nav_on_date']))
        unknown_detail.append({'code': f, 'name': m.get('name'), 'estab_date': m.get('estab_date'),
                               'first_seen_date': m.get('first_seen_date'),
                               'fund_status': m.get('fund_status'),
                               'obs': r['obs'], 'last_nav_date': r['last_nav_date'],
                               'nav_on_target': r['nav_on_date'], 'due': r['due'],
                               'due_basis': r['due_basis'], 'evidence_level': r['evidence_level'],
                               'snapshot': sv, 'schedule_reason': r['schedule_reason']})

# math
den = summ['due_universe_size']; num = summ['verified_due_covered']
need = math.ceil(den * 0.97)
wk = summ['by_class'].get('weekly', {})
un = summ['by_class'].get('unknown_schedule', {})
ir = summ['by_class'].get('irregular', {})
da = summ['by_class'].get('daily', {})
full_den = summ['full_universe_size']; full_num = summ['exact_date_coverage']['num']
pending_n = summ['by_class'].get('lifecycle_pending', {}).get('n', 0)
mathblk = {
  'due_den': den, 'due_num': num, 'due_pct': round(100.0*num/den, 4),
  'need_97': need, 'short_of_97': need - num,
  'need_97_if_den_excl_weekly': math.ceil((den - wk.get('due', 0)) * 0.97),
  'num_if_weekly_filled': num + wk.get('unknown_or_unverified', 0),
  'pct_if_weekly_filled': round(100.0*(num + wk.get('unknown_or_unverified',0))/den, 4),
  'den_excl_weekly': den - wk.get('due', 0),
  'num_excl_weekly': num - wk.get('due_covered', 0),
  'pct_excl_weekly': round(100.0*(num - wk.get('due_covered',0))/(den - wk.get('due',0)), 4),
  'pct_if_all_354_filled': round(100.0*(num + len(gaps))/den, 4),
  'pct_if_daily271_filled_only': round(100.0*(num + da.get('unknown_or_unverified',0))/den, 4),
  'full_den': full_den, 'full_num': full_num, 'full_pct': round(100.0*full_num/full_den, 4),
  'full_need_88': math.ceil(full_den*0.88), 'full_short_88': math.ceil(full_den*0.88) - full_num,
  'pending_plus_due': pending_n + den, 'full_minus_pending_plus_due': full_den - (pending_n + den),
  'pct_due_den_plus_pending': round(100.0*num/(den+pending_n), 4),
  'pct_due_if_num_plus_pending_covered': round(100.0*(num)/den, 4),
  'classes_sum_check': {k: summ['by_class'][k]['n'] for k in summ['by_class']},
  'classes_sum_total': sum(summ['by_class'][k]['n'] for k in summ['by_class']),
  'due_sum_check': sum(summ['by_class'][k]['due'] for k in summ['by_class']),
  'due_covered_sum_check': sum(summ['by_class'][k]['due_covered'] for k in summ['by_class']),
  'unknown_sum_check': sum(summ['by_class'][k]['unknown_or_unverified'] for k in summ['by_class']),
}
log('math', json.dumps(mathblk, ensure_ascii=False))


out = {
  'generated_at': conn.execute("SELECT datetime('now')").fetchone()[0],
  'target': {'context_id': CID, 'run_id': RID, 'business_date': BD, 'prev_date': PREV, 'types': TYPES},
  'reproduction': {
     'code_version_note': 'stored run code_version=1.0.24; container now runs config code_version 1.0.26',
     'universe_hash_match': pools['universe_hash'] == ctx_row['universe_hash'],
     'pools': {'monitor': pools['monitor_size'], 'should_disclose': pools['should_disclose_size'],
               'screening': pools['screening_size'], 'unknown': pools['unknown_lifecycle'],
               'pending': pools['pending_size'], 'stale': pools['stale_size'],
               'lifecycle': pools['lifecycle_size']},
     'reproduced_due_den': den, 'reproduced_due_num': num,
     'reproduced_by_class': summ['by_class'],
     'stored_by_class': stored_by_class,
     'diff': diff,
     'params_compare': {'stored': stored_pol.get('params'), 'reproduced': summ.get('params')},
  },
  'stored_policy': {k: stored_pol.get(k) for k in ('due_universe_size','verified_due_covered','unknown_or_unverified_due','exact_date_coverage','expected_disclosure_coverage','usable_nav_coverage','overdue_disclosure_rate','unknown_schedule_count','due_threshold','full_threshold','blocked_by','reason','policy_version','mode')},
  'classification_counts': {'by_class': by_class_counts, 'cross': dict(sorted(cross.items(), key=lambda kv: -kv[1]))},
  'math': mathblk,
  'weekly_not_due': weekly_not_due,
  'daily_not_due': daily_not_due,
  'lifecycle_pending': pending,
  'unknown_schedule_detail': unknown_detail,
  'gaps': gaps,
  'snapshot_meta': {'showday': parsed['showday'], 'rows': len(parsed['rows']),
                    'declared_total': parsed['declared_total'], 'sha256': snap_sha},
}
print(json.dumps(out, ensure_ascii=False, default=str))

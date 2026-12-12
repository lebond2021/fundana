# -*- coding: utf-8 -*-
"""F-94 stage616：为 corporate_action_gap.json 汇总最终输入（只读，无文件依赖）。"""
import json, sqlite3

PAIRS = [
    ("000402","2026-11-27","2026-11-26"),("021220","2026-11-27","2026-11-26"),
    ("008411","2026-11-24","2026-11-23"),("014721","2026-11-24","2026-11-23"),
    ("022142","2026-11-23","2026-11-20"),("003039","2026-11-20","2026-11-19"),
    ("007616","2026-11-18","2026-11-16"),("021430","2026-11-18","2026-11-16"),
    ("015771","2026-11-12","2026-11-11"),("005019","2026-11-04","2026-11-03"),
    ("021808","2026-11-03","2026-11-02"),("022413","2026-10-30","2026-10-29"),
    ("016210","2026-10-23","2026-10-22"),("020569","2026-10-21","2026-10-20"),
    ("020083","2026-10-19","2026-10-16"),
]

conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row

out = {'nav': [], 'share_class': [], 'raw_object': [], 'events': [], 'state': [],
       'metric': [], 'family': [], 'gap': []}
codes = sorted({p[0] for p in PAIRS})

for fc, d, pd_ in PAIRS:
    for dt in (pd_, d):
        r = conn.execute(
            "SELECT fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source, raw_sha256,"
            " revision_no, date_evidence FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
            (fc, dt)).fetchone()
        out['nav'].append(dict(r) if r else {'fcode': fc, 'nav_date': dt, 'missing': True})

cols = [r[1] for r in conn.execute("PRAGMA table_info(fund_share_class)")]
fams = []
for c in codes:
    r = conn.execute("SELECT * FROM fund_share_class WHERE fcode=?", (c,)).fetchone()
    if r:
        d = dict(r); out['share_class'].append(d)
        if d.get('family_id'): fams.append(d['family_id'])
fams = sorted(set(fams))
if fams:
    qm = ','.join('?' * len(fams))
    for r in conn.execute("SELECT * FROM fund_share_class WHERE family_id IN (%s) ORDER BY family_id, class_letter" % qm, fams):
        out['family'].append(dict(r))

shas = sorted({n['raw_sha256'] for n in out['nav'] if n.get('raw_sha256')})
for s in shas:
    r = conn.execute("SELECT sha256, length(bytes_gz) AS bytes_gz, raw_size, content_type, url, http_status, fetched_at, origin"
                     " FROM raw_object WHERE sha256=?", (s,)).fetchone()
    out['raw_object'].append(dict(r) if r else {'sha256': s, 'missing': True})

for c in codes:
    for r in conn.execute("SELECT * FROM fund_corporate_action WHERE fcode=? ORDER BY ex_date", (c,)):
        out['events'].append(dict(r))
    r = conn.execute("SELECT * FROM fund_corporate_action_state WHERE fcode=?", (c,)).fetchone()
    if r: out['state'].append(dict(r))
    r = conn.execute("SELECT fcode, period_days, return_basis, total_return_pct, end_date FROM fund_metric"
                     " WHERE fcode=? AND period_days=365", (c,)).fetchone()
    if r: out['metric'].append(dict(r))
    for r in conn.execute("SELECT * FROM corporate_action_gap WHERE fcode=?", (c,)):
        out['gap'].append(dict(r))

out['meta'] = {
    'share_class_cols': cols,
    'fca_total': conn.execute("SELECT COUNT(*) FROM fund_corporate_action").fetchone()[0],
    'fca_state_total': conn.execute("SELECT COUNT(*) FROM fund_corporate_action_state").fetchone()[0],
    'cag_total': conn.execute("SELECT COUNT(*) FROM corporate_action_gap").fetchone()[0],
    'cag_rev_total': conn.execute("SELECT COUNT(*) FROM corporate_action_gap_revision").fetchone()[0],
    'raw_object_total': conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0],
}
print(json.dumps(out, ensure_ascii=False, default=str))
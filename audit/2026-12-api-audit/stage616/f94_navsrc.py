# F-94：队列行的净值原始来源与修订史（只读）
import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
def rows(sql, a=()):
    return [dict(r) for r in conn.execute(sql, a)]
out = {}
out['nav_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")]
q = rows("SELECT * FROM corporate_action_gap ORDER BY date DESC")
detail = []
for g in q:
    d = {'gap_id': g['gap_id'], 'fcode': g['fcode'], 'date': g['date'], 'prev_date': g['prev_date']}
    d['nav'] = rows("SELECT * FROM fund_nav_daily WHERE fcode=? AND nav_date IN (?,?)", (g['fcode'], g['prev_date'], g['date']))
    d['rev'] = rows("SELECT * FROM fund_nav_revision WHERE fcode=? AND nav_date IN (?,?) ORDER BY detected_at", (g['fcode'], g['prev_date'], g['date']))
    # 该基金窗口内其它疑似事件日（acc 差 > 0.0015 且未登记）
    d['window'] = rows("SELECT nav_date, unit_nav, acc_nav, growth_pct, nav_source FROM fund_nav_daily WHERE fcode=? AND nav_date BETWEEN date(?, '-90 days') AND ? ORDER BY nav_date", (g['fcode'], g['date'], g['date']))
    detail.append(d)
out['detail'] = detail
out['run_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(run)")]
out['runs_1212'] = rows("SELECT * FROM run WHERE started_at LIKE '2026-12-12%' ORDER BY started_at")
out['raw_object_for_shas'] = []
shas = sorted({r['raw_sha256'] for d in detail for r in d['nav'] if r['raw_sha256']})
for s in shas:
    out['raw_object_for_shas'] += rows("SELECT sha256, raw_size, content_type, url, http_status, fetched_at, origin FROM raw_object WHERE sha256=?", (s,))
out['nav_source_mix'] = rows("SELECT nav_source, COUNT(*) n FROM fund_nav_daily WHERE fcode IN (%s) GROUP BY 1" % ','.join('?'*len(q)), [g['fcode'] for g in q])
print(json.dumps(out, ensure_ascii=False, default=str)[:20000])

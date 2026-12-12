# F-94：raw_object / fetch_log / share_class 取证（只读）
import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
def rows(sql, a=()):
    return [dict(r) for r in conn.execute(sql, a)]
codes = [r[0] for r in conn.execute("SELECT fcode FROM corporate_action_gap")]
ph = ','.join('?'*len(codes))
out = {'codes': codes}
out['share_class_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(fund_share_class)")]
out['share_class'] = rows("SELECT * FROM fund_share_class WHERE fcode IN (%s)" % ph, codes)
out['fca_state'] = rows("SELECT * FROM fund_corporate_action_state WHERE fcode IN (%s)" % ph, codes)
out['fetch_log_sources'] = rows("SELECT source_id, COUNT(*) n, MAX(started_at) last FROM fetch_log GROUP BY source_id ORDER BY n DESC LIMIT 20")
out['fetch_log_nav_recent'] = rows("SELECT * FROM fetch_log WHERE source_id LIKE '%nav%' OR source_id LIKE '%b1%' ORDER BY started_at DESC LIMIT 10")
out['fetch_log_for_codes'] = rows("SELECT * FROM fetch_log WHERE key LIKE ? OR url LIKE ? ORDER BY started_at DESC LIMIT 20",
                                  ('%000402%', '%000402%'))
out['raw_object_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(raw_object)")]
out['raw_object_nav_recent'] = rows("SELECT sha256, bytes_gz, raw_size, content_type, url, http_status, fetched_at, origin FROM raw_object WHERE url LIKE '%nav%' ORDER BY fetched_at DESC LIMIT 10")
out['raw_object_total'] = conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0]
out['nav_cross_check_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(nav_cross_check)")]
out['nav_cross_check'] = rows("SELECT * FROM nav_cross_check WHERE fcode IN (%s)" % ph, codes) if out['nav_cross_check_cols'] else []
out['fund_nav_revision'] = rows("SELECT * FROM fund_nav_revision WHERE fcode IN (%s) ORDER BY rowid DESC LIMIT 20" % ph, codes)
print(json.dumps(out, ensure_ascii=False, default=str)[:16000])

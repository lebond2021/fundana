# F-94：raw 证据表与 announcement 相关表盘点（只读）
import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
def rows(sql, a=()):
    return [dict(r) for r in conn.execute(sql, a)]
out = {}
out['tables'] = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name")]
out['rawish'] = [t for t in out['tables'] if any(k in t.lower() for k in ('raw','fetch','log','evidence','announce','corp'))]
for t in out['rawish']:
    out['cols_'+t] = [r[1] for r in conn.execute("PRAGMA table_info(%s)" % t)]
    try:
        out['count_'+t] = conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
    except Exception as e:
        out['count_'+t] = str(e)
out['fca_total'] = conn.execute("SELECT COUNT(*) FROM fund_corporate_action").fetchone()[0]
out['fca_by_type'] = rows("SELECT event_type, verification_status, COUNT(*) n FROM fund_corporate_action GROUP BY 1,2")
out['fca_sample'] = rows("SELECT * FROM fund_corporate_action ORDER BY ex_date DESC LIMIT 8")
# 队列15只的 fca 是否有任何事件
codes = [r[0] for r in conn.execute("SELECT fcode FROM corporate_action_gap")]
out['queue_fca'] = rows("SELECT * FROM fund_corporate_action WHERE fcode IN (%s)" % ','.join('?'*len(codes)), codes)
# 是否有 share class 表
out['shareish'] = [t for t in out['tables'] if 'share' in t.lower() or 'class' in t.lower() or 'alias' in t.lower()]
print(json.dumps(out, ensure_ascii=False, default=str)[:20000])

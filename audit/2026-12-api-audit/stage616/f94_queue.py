# F-94 取证：corporate_action_gap 队列逐条明细（只读）
import json, sqlite3, os

conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row

def rows(sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]

def cols(t):
    return [r[1] for r in conn.execute("PRAGMA table_info(%s)" % t)]

out = {}
out['schema_version'] = [dict(r) for r in conn.execute(
    "SELECT * FROM schema_migration ORDER BY rowid DESC LIMIT 3")]
out['cag_cols'] = cols('corporate_action_gap')
out['cag_rev_cols'] = cols('corporate_action_gap_revision')
out['fca_cols'] = cols('fund_corporate_action')
out['fund_cols'] = cols('fund')

out['status_counts'] = rows("SELECT status, COUNT(*) n FROM corporate_action_gap GROUP BY status")
out['signal_counts'] = rows("SELECT signal, COUNT(*) n FROM corporate_action_gap GROUP BY signal")
out['amount_unknown_by_signal'] = rows(
    "SELECT signal, amount_unknown, COUNT(*) n FROM corporate_action_gap GROUP BY signal, amount_unknown")
out['au_total'] = conn.execute("SELECT COUNT(*) FROM corporate_action_gap WHERE amount_unknown=1").fetchone()[0]
out['total'] = conn.execute("SELECT COUNT(*) FROM corporate_action_gap").fetchone()[0]
out['rev_counts'] = rows("SELECT gap_id, COUNT(*) n, MIN(revision) rmin, MAX(revision) rmax FROM corporate_action_gap_revision GROUP BY gap_id")
out['rev_all'] = rows("SELECT * FROM corporate_action_gap_revision ORDER BY created_at, gap_id, revision")

out['queue'] = rows("SELECT * FROM corporate_action_gap ORDER BY date DESC, fcode")

# 逐条：净值原始点 + 同基金全部已登记事件 + 基金名称/份额
detail = []
for g in out['queue']:
    f = g['fcode']
    d = {'gap': g}
    d['fund'] = rows("SELECT * FROM fund WHERE fcode=?", (f,)) or rows("SELECT * FROM fund WHERE code=?", (f,))
    try:
        d['nav_points'] = rows("SELECT nav_date, unit_nav, acc_nav FROM fund_nav_daily WHERE fcode=? AND nav_date BETWEEN ? AND ? ORDER BY nav_date",
                               (f, g['prev_date'], g['date']))
    except Exception as e:
        d['nav_points'] = [{'error': str(e)}]
    try:
        d['events'] = rows("SELECT * FROM fund_corporate_action WHERE fcode=? ORDER BY ex_date", (f,))
    except Exception as e:
        d['events'] = [{'error': str(e)}]
    # 同基金其它份额（按名称前缀近似 + fund 表字段）
    d['siblings'] = rows("SELECT fcode, name FROM fund WHERE name LIKE (SELECT substr(name,1,length(name)-1) FROM fund WHERE fcode=?) || '%'", (f,)) if d['fund'] else []
    detail.append(d)
out['detail'] = detail
print(json.dumps(out, ensure_ascii=False, default=str))

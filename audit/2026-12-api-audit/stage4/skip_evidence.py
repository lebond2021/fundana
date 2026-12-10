
import sqlite3, json
c = sqlite3.connect('/app/var/db/fundana.db'); c.row_factory = sqlite3.Row
for rid in ('20261205T073001-daily-39c768','20261205T213000-daily-ce4f2e','20261206T073001-daily-7a58ea',
            '20261206T213002-daily-dda3f7','20261207T073001-daily-df120a','20261207T213002-daily-424c05'):
    row = c.execute("select detail_json from run_stage where run_id=? and stage='snapshot'", (rid,)).fetchone()
    n = c.execute("select count(*) from run_stage where run_id=?", (rid,)).fetchone()[0]
    d = json.loads(row[0]) if row else {}
    det = d.get('detail') or {}
    print(rid, '| stages=%d' % n, '| nav_date=%s' % det.get('nav_date'), '| showday=%s' % (det.get('showday'),),
          '| written=%s' % det.get('written'), '| universe=%s' % det.get('universe'))
    sk = c.execute("select detail_json from run_stage where run_id=? and stage in ('controlled_skip','run_context')", (rid,)).fetchall()
    print('    skip/ctx stages:', [s[0][:200] for s in sk])

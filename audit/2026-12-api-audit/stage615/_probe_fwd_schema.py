import sqlite3, json
c = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c.row_factory = sqlite3.Row
for t in ('forward_observation','forward_observation_revision','forward_cohort','forward_member'):
    print('==', t)
    for r in c.execute('PRAGMA table_info(%s)' % t):
        print('  ', r['cid'], r['name'], r['type'], 'notnull=%s' % r['notnull'], 'dflt=%s' % r['dflt_value'])
    try:
        print('  rows=', c.execute('SELECT COUNT(*) FROM %s' % t).fetchone()[0])
    except Exception as e:
        print('  ERR', e)
print('== indexes')
for r in c.execute("SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name LIKE 'forward%'"):
    print(r['name'], '|', r['sql'])
import sqlite3, json, os
p='/app/var/db/fundana-backup-20261208T1320.db'
out={'path':p,'bytes':os.path.getsize(p),'mtime':__import__('time').strftime('%Y-%m-%dT%H:%M:%S',__import__('time').localtime(os.path.getmtime(p)))}
try:
    con=sqlite3.connect('file:%s?mode=ro'%p, uri=True)
    c=con.cursor()
    out['migrations']=c.execute("select count(*), max(version) from schema_migration").fetchone()
    out['last3']=c.execute("select version, applied_at from schema_migration order by version desc limit 3").fetchall()
    out['publication']=c.execute("select generation, publication_id, nav_as_of from publication order by generation desc limit 1").fetchone()
    out['nav_max']=c.execute("select max(nav_date) from fund_nav_daily").fetchone()
    con.close()
except Exception as e:
    out['error']=repr(e)
print(json.dumps(out, ensure_ascii=False, default=str))

import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
c = con.cursor()
def one(q):
    try:
        return c.execute(q).fetchone()
    except Exception as e:
        return ('ERR', str(e))
mig = c.execute("select version, applied_at from schema_migration order by version desc limit 8").fetchall()
cnt = one("select count(*) from schema_migration")
pub = one("select generation, publication_id, status from publication order by generation desc limit 1")
nav = one("select max(date) from fund_nav_daily")
funds = one("select count(*) from fund")
navrows = one("select count(*) from fund_nav_daily")
print(json.dumps({"migration_count": cnt, "last8": mig, "publication": pub, "nav_max": nav, "funds": funds, "nav_rows": navrows}, ensure_ascii=False, default=str))
con.close()

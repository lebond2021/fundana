
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}
print(q("select id,run_id,source_id,key,http_status,business_ok,status,substr(error_msg,1,160) em,started_at from fetch_log where key like '%213907%' or key like '%000108%' or key like '%041009%' order by id desc limit 8"))
print("== src_pzd_profile ==")
print(q("select * from src_pzd_profile where code in ('213907','000108','001002','051011','041009')"))
print("== src_snapshot_status sample ==")
print(q("select * from src_snapshot_status limit 2"))

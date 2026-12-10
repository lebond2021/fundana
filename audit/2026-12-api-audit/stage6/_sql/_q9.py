
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}
print("== em_pzd fetch_log for the 5 ==")
print(q("""select id,run_id,key,http_status,business_ok,status,substr(error_msg,1,80) em,started_at
 from fetch_log where source_id='em_pzd' and key in ('213907','000108','001002','051011','041009') order by id desc limit 10"""))
print("== snapshot_status for backend codes ==")
print(q("select code,name,unit_nav,nav_date_md,purchase_status,business_date from src_snapshot_status where code in ('213907','000108','001002','051011','041009') order by business_date desc limit 10"))
print("== source_state ==")
print(q("select * from source_state where source_id like '%pzd%' or source_id like '%danjuan%' limit 6"))

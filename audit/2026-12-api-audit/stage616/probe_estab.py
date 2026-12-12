
import json, sqlite3, sys
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
def rows(sql,args=()):
    try: return [dict(r) for r in conn.execute(sql,args)]
    except Exception as e: return [{'error':str(e)}]
out={}
out['fund_cols']=[r[1] for r in conn.execute("PRAGMA table_info(fund)")]
out['lifecycle_cols']=[r[1] for r in conn.execute("PRAGMA table_info(fund_lifecycle_state)")] if conn.execute("SELECT 1 FROM sqlite_master WHERE name='fund_lifecycle_state'").fetchone() else None
out['future_estab']=rows("SELECT fcode,name,estab_date,fund_status,first_seen_date FROM fund WHERE estab_date > '2026-12-11' ORDER BY estab_date, fcode")
out['future_estab_20270101']=rows("SELECT COUNT(*) n FROM fund WHERE estab_date LIKE '2027-01-01%'")
out['lifecycle_future']=rows("SELECT * FROM fund_lifecycle_state WHERE estab_date > '2026-12-11' ORDER BY estab_date LIMIT 60") if out['lifecycle_cols'] else None
out['status_counts']=rows("SELECT fund_status, COUNT(*) n FROM fund GROUP BY 1 ORDER BY 2 DESC")
print(json.dumps(out, ensure_ascii=False, default=str)[:20000])

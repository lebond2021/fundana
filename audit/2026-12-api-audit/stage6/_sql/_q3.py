
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}

codes = ('213907','213007','000108','000107','001002','001001','051011','050011','041009','040009')

for t in ['universe_scope','universe_scope_v2','run_context','run_context_v2','fund_share_class','fund_nav_daily','nav_gap_queue','fund_coverage','fund_profile']:
    print("==",t,"schema==")
    print([r[1] for r in cur.execute("pragma table_info(%s)"%t)])

print("== universe_scope rows for codes ==")
print(q("select * from universe_scope where fcode in (?,?,?,?,?,?,?,?,?,?)", codes))
print("== universe_scope_v2 rows ==")
print(q("select * from universe_scope_v2 where fcode in (?,?,?,?,?,?,?,?,?,?)", codes))
print("== nav counts ==")
for c in codes:
    r = q("select count(*) n, min(trade_date) mn, max(trade_date) mx from fund_nav_daily where fcode=?", (c,))
    print(c, r)
print("== nav_gap_queue ==")
print(q("select * from nav_gap_queue where fcode in (?,?,?,?,?,?,?,?,?,?)", codes))
print("== share_class ==")
print(q("select * from fund_share_class where fcode in (?,?,?,?,?,?,?,?,?,?)", codes))

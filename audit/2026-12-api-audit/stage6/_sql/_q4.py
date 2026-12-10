
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}
codes = ('213907','213007','000108','000107','001002','001001','051011','050011','041009','040009')
print("== nav counts ==")
for c in codes:
    print(c, q("select count(*) n, min(nav_date) mn, max(nav_date) mx, group_concat(distinct nav_source) src from fund_nav_daily where fcode=?", (c,)))
print("== gap_queue ==")
print(q("select fcode,count(*) n,min(gap_date) mn,max(gap_date) mx,group_concat(distinct last_status) st from nav_gap_queue where fcode in (?,?,?,?,?,?,?,?,?,?) group by fcode", codes))
print("== share_class ==")
print(q("select * from fund_share_class where fcode in (?,?,?,?,?,?,?,?,?,?)", codes))
print("== latest run_context_v2 ==")
print(q("select context_id,business_date,nav_as_of,universe_size,covered_on_as_of,coverage_pct,pools_json from run_context_v2 order by created_at desc limit 1"))
print("== family ==")
print(q("select * from fund_family limit 3"))
print("== fund_coverage ==")
print(q("select fcode,run_id,nav_first_date,nav_last_date,nav_points,gap_max_days,freshness_days,flags_json from fund_coverage where fcode in (?,?,?,?,?,?,?,?,?,?)", codes))


import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}

dates = ['2026-12-08','2026-12-07','2025-06-30','2025-01-02','2024-11-06']
out = {}
for fr in ['213007','000107','001001','050011','040009']:
    rows = q("select nav_date,unit_nav,acc_nav,growth_pct,nav_source from fund_nav_daily where fcode=? and nav_date in (?,?,?,?,?) order by nav_date", (fr,)+tuple(dates))
    out[fr] = rows
print(json.dumps(out, ensure_ascii=False, indent=1))

print("== backend rows anywhere? ==")
print(q("select fcode,count(*) n from fund_nav_daily where fcode in ('213907','000108','001002','051011','041009') group by fcode"))
print("== universe_scope_v2 distinct pools ==")
print(q("select pool, disclosure_expected, count(*) n from universe_scope_v2 where context_id='b1799ce03464e95a2640773c833799d2' group by pool, disclosure_expected"))
print("== should_disclose incl backend codes ==")
print(q("select fcode,included,reason,pool,disclosure_expected,lifecycle_state from universe_scope_v2 where context_id='b1799ce03464e95a2640773c833799d2' and fcode in ('213907','000108','001002','051011','041009')"))
print("== metric rows for backend codes ==")
print(q("select fcode,count(*) n from fund_metric where fcode in ('213907','000108','001002','051011','041009') group by fcode"))
print("== fund_metric_daily rows ==")
print(q("select fcode,count(*) n from fund_metric_daily where fcode in ('213907','000108','001002','051011','041009') group by fcode"))


import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}
fams = ('富国基金::富国稳健增强债券A/','富国基金::富国稳健增强债券A/B(后端)','华夏基金::华夏债券A/','华夏基金::华夏债券A/B(后端)','华安基金::华安稳定收益债券','华安基金::华安稳定收益债券A(后端)','博时基金::博时信用债券A/','博时基金::博时信用债券A/B(后端)','宝盈基金::宝盈增强收益债券A/','宝盈基金::宝盈增强收益债券A/B(后端)')
print(q("select family_id, canonical_name, member_count from fund_family where family_id in (?,?,?,?,?,?,?,?,?,?)", fams))
print("== no_nav_never total / backend share ==")
print(q("select count(*) n from universe_scope_v2 where context_id='b1799ce03464e95a2640773c833799d2' and reason='no_nav_never'"))
print(q("""select count(*) n from universe_scope_v2 u join fund f on f.fcode=u.fcode
 where u.context_id='b1799ce03464e95a2640773c833799d2' and u.reason='no_nav_never' and (f.name like '%后端%')"""))
print("== em_pzd fetch_log for backend codes ==")
print(q("select * from fetch_log where fcode in ('213907','000108','001002','051011','041009') order by rowid desc limit 10") if q("pragma table_info(fetch_log)") else "")


import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql, args=()):
    try: return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e: return {"ERR": str(e)}
ctx='b1799ce03464e95a2640773c833799d2'
print("== all backend funds in v2 pool ==")
print(json.dumps(q("""select f.fcode, f.name, u.pool, u.reason, u.included, u.disclosure_expected
 from fund f left join universe_scope_v2 u on u.fcode=f.fcode and u.context_id=?
 where (f.name like '%(后端)%' or f.name like '%后端%') order by f.fcode""", (ctx,)), ensure_ascii=False, indent=0))
print("== backend count by pool ==")
print(q("""select u.pool, u.reason, count(*) n from fund f join universe_scope_v2 u on u.fcode=f.fcode and u.context_id=?
 where (f.name like '%(后端)%' or f.name like '%后端%') group by u.pool,u.reason""", (ctx,)))
print("== should_disclose by reason ==")
print(q("select reason, count(*) n from universe_scope_v2 where context_id=? and pool='should_disclose' group by reason", (ctx,)))
print("== dup nav_sig across fcodes (top) ==")
print(q("select nav_sig, count(distinct fcode) c from fund_metric where nav_sig is not null group by nav_sig having c>1 order by c desc limit 5"))

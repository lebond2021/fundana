
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()

def q(sql, args=()):
    try:
        return [dict(r) for r in cur.execute(sql, args)]
    except Exception as e:
        return {"ERR": str(e)}

print("== tables ==")
print([r[0] for r in cur.execute("select name from sqlite_master where type='table' order by name")])

print("== 213907 ==")
print(q("select fcode,name,type_text,estab_date,fund_status,identity_status,quarantine_reason from fund where fcode='213907'"))

print("== backend count ==")
print(q("select count(*) c from fund where name like '%(后端)%' or name like '%后端%'"))

for kw in ['宝盈增强收益','富国稳健增强','华夏债券','博时信用债券','富国天利增长','大成债券','华安稳定收益']:
    print("== "+kw+" ==")
    print(q("select fcode,name,estab_date,fund_status from fund where name like ? order by fcode", ('%'+kw+'%',)))

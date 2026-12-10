import sqlite3
c=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True)
for r in c.execute("select field,status,count(*) from nav_cross_check group by 1,2 order by 1,3 desc"):
    print(r)
print("---- sample nav_date detail")
for r in c.execute("select business_date,fcode,status,detail_json from nav_cross_check where field='nav_date' limit 3"):
    print(r)

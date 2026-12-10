import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
q = lambda s, *a: list(c.execute(s, a))
print("type_group:")
for g, n in q("select type_group, count(*) from fund group by 1 order by 2 desc"):
    print("  ", g, n)
print("\ntype_text top 25:")
for g, n in q("select type_text, count(*) from fund group by 1 order by 2 desc limit 25"):
    print("  ", g, n)
print("\ntables with nav/estimate/health:")
for (t,) in q("select name from sqlite_master where type='table' and (name like '%nav%' or name like '%estimat%' or name like '%health%' or name like '%quote%' or name like '%cross%' or name like '%source%') order by 1"):
    print("  ", t, q("select count(*) from %s" % t)[0][0])

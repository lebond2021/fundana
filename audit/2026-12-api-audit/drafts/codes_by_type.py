import sqlite3, json, collections
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
rows = list(c.execute("select fcode, type_text from fund order by fcode"))
by = collections.defaultdict(list)
for f, t in rows:
    by[t].append(f)
print(json.dumps({t: v[:40] for t, v in by.items()}, ensure_ascii=False))

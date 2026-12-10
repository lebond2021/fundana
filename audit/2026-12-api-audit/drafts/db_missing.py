import sqlite3, json
con = sqlite3.connect("/app/var/db/fundana.db")
miss = json.load(open("/tmp/missing.json")) if False else None
codes = ["000087","000108","000113","000140","000160","000202","000225","000237","000246","000247","000269","000316","000400","000421","000435","000463","000466","000502","000510","000582","000798","000951","001859","002048","002476","002719","002948","003083","003085","003488"]
q = "select fcode, name, type_text, status, inception_date from fund where fcode in (%s)" % ",".join("?"*len(codes))
rows = con.execute(q, codes).fetchall()
print("found", len(rows), "of", len(codes))
for r in rows: print("  ", r)
print("not in fund table:", sorted(set(codes) - {r[0] for r in rows}))

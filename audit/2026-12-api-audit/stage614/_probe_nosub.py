
import sqlite3, json, re
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
q="""SELECT p.fcode,f.name,f.type_text,p.recurring_fee_pct,p.max_sub_fee_pct,m.has_discount
FROM fund_profile p JOIN fund f ON f.fcode=p.fcode LEFT JOIN fund_fee_meta m ON m.fcode=p.fcode
WHERE p.recurring_fee_pct IS NOT NULL AND p.max_sub_fee_pct IS NULL"""
rows=[dict(r) for r in cur.execute(q)]
print("n",len(rows))
import collections
cls=collections.Counter()
for r in rows:
    n=r["name"] or ""
    m=re.search(r"([A-E])$",n)
    cls[m.group(1) if m else "?"]+=1
print("name_suffix",dict(cls))
print("type",dict(collections.Counter(r["type_text"] for r in rows)))
print("sample",[(r["fcode"],r["name"][:24],r["recurring_fee_pct"]) for r in rows[:12]])
# those with a purchase tier table that has positive rate
pos=[]
for r in rows:
    mx=cur.execute("SELECT MAX(rate_pct) FROM fund_fee_tier WHERE fcode=? AND kind='purchase'",(r["fcode"],)).fetchone()[0]
    if mx: pos.append((r["fcode"],mx))
print("with_positive_tier_rate",len(pos),pos[:5])

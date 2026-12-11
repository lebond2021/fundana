import sqlite3
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
rows = c.execute("select nav_date, unit_nav, acc_nav, growth_pct, date_evidence from fund_nav_daily where fcode='007488' and nav_date>='2025-12-10' order by nav_date").fetchall()
print("rows", len(rows))
prev = None
for r in rows:
    if prev is not None:
        ratio = (r["unit_nav"] or 0)/prev["unit_nav"]-1 if prev["unit_nav"] else None
        if ratio is not None and ratio < -0.3:
            print("BIGDROP", prev["nav_date"], prev["unit_nav"], "->", r["nav_date"], r["unit_nav"], "acc", prev["acc_nav"], r["acc_nav"], "growth", r["growth_pct"], r["date_evidence"])
    prev = r
print("first/last", rows[0]["nav_date"], rows[0]["unit_nav"], rows[-1]["nav_date"], rows[-1]["unit_nav"])
zeros = [r["nav_date"] for r in rows if not r["unit_nav"] or r["unit_nav"] <= 0]
print("zeros", zeros[:5])

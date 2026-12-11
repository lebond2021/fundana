
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
F=["008659","010502","016314","016315","020351"]
print("global 2026Q3",dict(cur.execute("SELECT COUNT(*) n,COUNT(DISTINCT fcode) f,SUM(CASE WHEN pct_nav<=0 THEN 1 ELSE 0 END) le0,SUM(CASE WHEN pct_nav>100 THEN 1 ELSE 0 END) gt100 FROM fund_holding_bond WHERE report_period='2026Q3'").fetchone()))
for f in F:
    hist=[]
    for p in ("2026Q2","2026Q1","2025Q4"):
        rows=[dict(r) for r in cur.execute("SELECT pct_nav,market_value_wan FROM fund_holding_bond WHERE fcode=? AND report_period=?",(f,p))]
        if not rows: hist.append((p,None)); continue
        s=sum(r["pct_nav"] or 0 for r in rows); mv=sum(r["market_value_wan"] or 0 for r in rows)
        imp=[r["market_value_wan"]/(r["pct_nav"]/100.0) for r in rows if r["pct_nav"] and r["pct_nav"]>0 and r["market_value_wan"]]
        hist.append((p,len(rows),round(s,2),round(mv,2),round(sorted(imp)[len(imp)//2],2) if imp else None,
                     round(max((r["pct_nav"] or 0) for r in rows),2)))
    sc=[dict(r) for r in cur.execute("SELECT report_period,asset_scale_billion,src FROM fund_scale_history WHERE fcode=? ORDER BY report_period DESC LIMIT 4",(f,))]
    nav=cur.execute("SELECT COUNT(*) FROM fund_nav_daily WHERE fcode=?",(f,)).fetchone()[0]
    print(f,"hist",hist,"scale",sc,"nav_rows",nav)

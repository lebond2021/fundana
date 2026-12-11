
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
# distribution of max pct_nav per fund in 2026Q3
rows=[dict(r) for r in cur.execute("""SELECT fcode, MAX(pct_nav) mx, SUM(pct_nav) s, COUNT(*) n FROM fund_holding_bond
WHERE report_period='2026Q3' GROUP BY fcode""")]
import collections
bins=collections.Counter()
for r in rows:
    v=r["mx"] or 0
    if v>100: bins[">100"]+=1
    elif v>80: bins["80-100"]+=1
    elif v>60: bins["60-80"]+=1
    elif v>40: bins["40-60"]+=1
    elif v>20: bins["20-40"]+=1
    else: bins["<=20"]+=1
print("max_pct_hist",dict(bins))
gt=[r for r in rows if (r["mx"] or 0)>50]
print("funds_max_gt50",len(gt),"sum_gt140",sum(1 for r in rows if (r["s"] or 0)>140),"sum_gt200",sum(1 for r in rows if (r["s"] or 0)>200))
# implied NAV consistency for funds with max>50
ok=0; bad=0; noscale=0; samples=[]
for r in gt:
    f=r["fcode"]
    sc=cur.execute("SELECT asset_scale_billion FROM fund_scale_history WHERE fcode=? AND report_period='2026-09-30'",(f,)).fetchone()
    if not sc or not sc[0]: noscale+=1; continue
    imp=[x[0]/(x[1]/100.0) for x in cur.execute("SELECT market_value_wan,pct_nav FROM fund_holding_bond WHERE fcode=? AND report_period='2026Q3' AND pct_nav>0 AND market_value_wan IS NOT NULL",(f,)) if x[1]]
    if not imp: noscale+=1; continue
    imp.sort(); med=imp[len(imp)//2]; nav=sc[0]*10000.0  # 亿->万
    ratio=med/nav if nav else None
    if ratio and 0.8<=ratio<=1.25: ok+=1
    else:
        bad+=1
        if len(samples)<8: samples.append((f,round(med,1),round(nav,1),round(ratio,3) if ratio else None))
print("max>50 funds: implied_nav_ok",ok,"bad",bad,"no_scale",noscale,"bad_sample",samples)

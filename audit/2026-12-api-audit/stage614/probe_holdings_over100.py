
import sqlite3, json
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
F=["008659","010502","016314","016315","020351"]
out={}
for f in F:
    rows=[dict(r) for r in cur.execute("SELECT bond_code,bond_name,pct_nav,market_value_wan,bond_class FROM fund_holding_bond WHERE fcode=? AND report_period='2026Q3' ORDER BY pct_nav DESC",(f,))]
    name=cur.execute("SELECT name FROM fund WHERE fcode=?",(f,)).fetchone()
    sc=cur.execute("SELECT report_period,asset_scale_billion FROM fund_scale_history WHERE fcode=? AND report_period<='2026-09-30' ORDER BY report_period DESC LIMIT 1",(f,)).fetchone()
    sc2=cur.execute("SELECT report_period,asset_scale_billion FROM fund_scale_history WHERE fcode=? ORDER BY report_period DESC LIMIT 1",(f,)).fetchone()
    tot_pct=sum(r["pct_nav"] or 0 for r in rows)
    tot_mv=sum(r["market_value_wan"] or 0 for r in rows)
    implied=[ (r["market_value_wan"]/(r["pct_nav"]/100.0)) for r in rows if r["pct_nav"] and r["market_value_wan"] and r["pct_nav"]>0]
    implied.sort()
    out[f]={"name":name[0] if name else None,"rows":len(rows),"sum_pct_nav":round(tot_pct,4),
            "max_pct":round(max((r["pct_nav"] or 0) for r in rows),4),
            "sum_mv_wan":round(tot_mv,2),
            "implied_nav_wan_median":round(implied[len(implied)//2],2) if implied else None,
            "implied_nav_wan_min":round(implied[0],2) if implied else None,
            "implied_nav_wan_max":round(implied[-1],2) if implied else None,
            "scale_0930":dict(sc) if sc else None,"scale_latest":dict(sc2) if sc2 else None,
            "top8":[(r["bond_code"],(r["bond_name"] or "")[:20],r["pct_nav"],r["market_value_wan"],r["bond_class"]) for r in rows[:8]],
            "bottom3":[(r["bond_code"],(r["bond_name"] or "")[:20],r["pct_nav"],r["market_value_wan"]) for r in rows[-3:]]}
print(json.dumps(out,ensure_ascii=True,indent=1))

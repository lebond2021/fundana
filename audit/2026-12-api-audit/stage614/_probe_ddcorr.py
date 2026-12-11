
import sqlite3, json, sys
sys.path.insert(0,"/app")
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); conn.row_factory=sqlite3.Row; cur=conn.cursor()
RUN=cur.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()[0]
rows=[dict(r) for r in cur.execute("""SELECT m.annual_dec,m.raw_sortino,m.sortino,m.vol_dec,m.total_return_pct,m.n_obs
FROM screen_decision d JOIN fund_metric m ON m.fcode=d.fcode AND m.period_days=365 AND m.formula_contract='fundana-risk-2026.12.1'
WHERE d.run_id=? AND d.style_code='bond_short' AND json_extract(d.scores_json,'$.composite') IS NOT NULL""",(RUN,))]
def ranks(v):
    o=sorted(range(len(v)),key=lambda i:(v[i] if v[i] is not None else -9e9)); r=[0]*len(v)
    for p,i in enumerate(o): r[i]=p+1
    return r
def sp(x,y):
    pr=[(a,b) for a,b in zip(x,y) if a is not None and b is not None]
    rx,ry=ranks([a for a,_ in pr]),ranks([b for _,b in pr]); n=len(rx)
    mx=sum(rx)/n; my=sum(ry)/n
    cov=sum((a-mx)*(b-my) for a,b in zip(rx,ry)); vx=sum((a-mx)**2 for a in rx)**.5; vy=sum((b-my)**2 for b in ry)**.5
    return round(cov/(vx*vy),4) if vx and vy else None
dd=[(r["annual_dec"]/r["raw_sortino"]) if (r["raw_sortino"] and r["annual_dec"] is not None) else None for r in rows]
ann=[r["annual_dec"] for r in rows]; vol=[r["vol_dec"] for r in rows]; so=[r["sortino"] for r in rows]; raw=[r["raw_sortino"] for r in rows]
print(json.dumps({"n":len(rows),"dd_vs_annual":sp(dd,ann),"dd_vs_vol":sp(dd,vol),"dd_vs_sortino":sp(dd,so),
 "dd_vs_raw":sp(dd,raw),"annual_vs_sortino":sp(ann,so),"vol_vs_sortino":sp(vol,so),
 "dd_median":round(sorted([x for x in dd if x is not None])[len(dd)//2],6)},ensure_ascii=True))

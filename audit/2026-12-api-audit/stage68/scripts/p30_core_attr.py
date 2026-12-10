
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
cur="20261209T073753-screen-a6bbca"
picks={}
for x in q("SELECT board,fcode FROM screen_pick WHERE run_id=?",(cur,)):
    picks.setdefault(x["board"],set()).add(x["fcode"])
rows=q("SELECT fcode, style_code, scores_json FROM screen_decision WHERE run_id=? AND layer_reached='L9' ORDER BY fcode",(cur,))
print("manager cols:", [c[1] for c in q("PRAGMA table_info(fund_manager_tenure)")][:12])
print("scale cols:", [c[1] for c in q("PRAGMA table_info(fund_scale_history)")][:12])
def share_of(fc):
    r=q("SELECT share_scale_billion FROM fund_scale_history WHERE fcode=? AND as_of <= '2026-10-24' ORDER BY as_of DESC LIMIT 1",(fc,))
    return float(r[0][0]) if r and r[0][0] is not None else None
def tenure_of(fc):
    r=q("SELECT MIN(tenure_days) m FROM fund_manager_tenure WHERE fcode=?",(fc,))
    return r[0]["m"] if r else None
fam={}
comp={}
for x in q("SELECT fcode, family_id, company_name FROM fund"):
    fam[x["fcode"]]=x["family_id"]; comp[x["fcode"]]=x["company_name"]
CAP={"bond_short":10,"bond_credit":6,"bond_rate":4,"bond_index":6}
cnt=Counter(); detail=[]
seen_style=Counter(); seen_fam=set(); seen_comp=Counter()
core=set(picks.get("bond_core",()))
for x in rows:
    fc=x["fcode"]; st=x["style_code"]
    if fc in core:
        cnt["__in_core"]+=1
        seen_style[st]+=1; seen_fam.add(fam.get(fc) or fc)
        if comp.get(fc): seen_comp[comp[fc]]+=1
        continue
    sh=share_of(fc); te=tenure_of(fc)
    if sh is None or sh<2.0: cnt["core_share_scale<2亿"]+=1; detail.append((fc,st,"share",sh)); continue
    if te is None or te<730: cnt["core_manager_tenure<730"]+=1; detail.append((fc,st,"tenure",te)); continue
    cap=CAP.get(st)
    if cap is not None and seen_style.get(st,0)>=cap: cnt["core_style_cap("+st+")"]+=1; continue
    f=fam.get(fc) or fc
    if f in seen_fam: cnt["family_cap"]+=1; continue
    c=comp.get(fc) or ""
    if c and seen_comp.get(c,0)>=2: cnt["company_cap"]+=1; continue
    cnt["其他(未解释,应入core但未入)"]+=1; detail.append((fc,st,"other",None)); continue
print(dict(cnt))
print("unexplained:", detail[:10])
print("L9 n:", len(rows))

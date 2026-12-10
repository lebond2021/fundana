
import sqlite3, json
from collections import Counter
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(s,a=()): return conn.execute(s,a).fetchall()
cur="20261209T073753-screen-a6bbca"
picks={}
for x in q("SELECT board,fcode FROM screen_pick WHERE run_id=?",(cur,)):
    picks.setdefault(x["board"],set()).add(x["fcode"])
rows=q("SELECT fcode, style_code, scores_json FROM screen_decision WHERE run_id=? AND layer_reached='L9'",(cur,))
fam={x["fcode"]:x["family_id"] for x in q("SELECT fcode,family_id FROM fund_share_class")}
comp={x["fcode"]:x["company_name"] for x in q("SELECT fcode,company_name FROM fund")}
def share(fc):
    r=q("SELECT share_scale_billion v FROM fund_scale_history WHERE fcode=? AND report_period<='2026-10-24' ORDER BY report_period DESC LIMIT 1",(fc,))
    return r[0]["v"] if r else None
def tenure(fc):
    r=q("SELECT MAX(days) v FROM fund_manager_tenure WHERE fcode=? AND is_current=1",(fc,))
    return r[0]["v"] if r else None
core=set(picks["bond_core"]); long_=set(picks.get("bond_long",set()))
c5=Counter(); c=Counter()
for x in rows:
    fc=x["fcode"]; sc=json.loads(x["scores_json"] or "{}")
    cov=sc.get("coverage") or {}
    c5["cov5>=0.6"] += 1 if float(cov.get("coverage_ratio_5y") or 0)>=0.6 else 0
    c5["has5y"] += 1 if cov.get("has_5y_annual") else 0
    if fc in core: continue
    sh=share(fc); te=tenure(fc)
    if sh is None or sh<2.0: c["core_share<2亿"]+=1
    elif te is None or te<730: c["core_tenure<730"]+=1
    else: c["符合静态门槛但未入core"]+=1
print("long条件:", dict(c5), "L9 n", len(rows))
print("非core归因:", dict(c))
print("L9 styles:", Counter(x["style_code"] for x in rows))
print("core styles:", Counter(x["style_code"] for x in rows if x["fcode"] in core))
sh_missing=sum(1 for x in rows if share(x["fcode"]) is None)
print("share缺失:", sh_missing)

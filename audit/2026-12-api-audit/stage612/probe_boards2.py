
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
RUN="20261211T073802-screen-2e8975"
dec={}
for r in c.execute("SELECT fcode,style_code,layer_reached,scores_json FROM screen_decision WHERE run_id=?",(RUN,)):
    dec[r["fcode"]]=dict(style=r["style_code"],layer=r["layer_reached"],sc=json.loads(r["scores_json"] or "{}"))
picks={}
for r in c.execute("SELECT board,rank,fcode FROM screen_pick WHERE run_id=? ORDER BY board,rank",(RUN,)):
    picks.setdefault(r["board"],[]).append(r["fcode"])
enh={"bond_primary_enhanced","bond_secondary_enhanced","bond_convertible"}
def key(f):
    sc=dec[f]["sc"] or {}
    return (-(sc.get("rank_score") or 0.0), -float(sc.get("formal_score") or 0.0), -(sc.get("composite") or 0.0), f)
pool=sorted([f for f,d in dec.items() if d["layer"]=="L9" and d["style"] not in enh], key=key)
trim=json.loads(c.execute("SELECT board_trim_json FROM screen_run WHERE run_id=?",(RUN,)).fetchone()[0])
ex=trim["formal_target_trim"]["examples"]
idx=[pool.index(f) if f in pool else -1 for f in ex]
print("trim examples n=",len(ex),"idx in pool:",idx)
print("monotonic:", all(a<b for a,b in zip(idx,idx[1:])))
print("all > index of last published:", max(pool.index(f) for f in picks["bond_stable"]))
# F-63
print("share_class cols:",[d[1] for d in c.execute("PRAGMA table_info(fund_share_class)")])
for code in ("020060","020061"):
    rows=[tuple(r) for r in c.execute("SELECT * FROM fund_share_class WHERE fcode=?",(code,))]
    print(code,"share_class:",rows)
    f=c.execute("SELECT fcode,name,company_name,estab_date,fund_status,identity_status FROM fund WHERE fcode=?",(code,)).fetchone()
    print(code,"fund:",tuple(f) if f else None)
    print(code,"boards:",[b for b,v in picks.items() if code in v])
    d=dec.get(code)
    print(code,"decision:",(d["layer"],d["style"],d["sc"].get("rank_score"),d["sc"].get("formal_score")) if d else None)

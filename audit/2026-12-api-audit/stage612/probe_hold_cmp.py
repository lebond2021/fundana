
import sqlite3, sys, collections, json
prod_path=sys.argv[1]
old=r'C:/Users/nick/Documents/fund/fund/backups/20261211T074346-daily/fundana.db'
def load_prod():
    d=collections.defaultdict(dict)
    for line in open(prod_path,encoding='utf-8'):
        f,per,b,p=line.rstrip('\n').split('\t')
        d[(f,per)][b]=float(p)
    return d
prod=load_prod()
c=sqlite3.connect('file:'+old+'?mode=ro',uri=True)
oldd=collections.defaultdict(dict)
for f,per,b,p in c.execute("SELECT fcode,report_period,bond_code,coalesce(pct_nav,-1) FROM fund_holding_bond WHERE report_period IN ('2026Q2','2026Q3')"):
    oldd[(f,per)][b]=float(p)
for per in ('2026Q3','2026Q2'):
    of={k:v for k,v in oldd.items() if k[1]==per}; nf={k:v for k,v in prod.items() if k[1]==per}
    orows=sum(len(v) for v in of.values()); nrows=sum(len(v) for v in nf.values())
    lost=added=0; funds_lost=0; funds_gained=0; funds_same=0
    top1_changed=0; funds_lost_all=0; delta_hist=collections.Counter()
    lost_pct=0.0
    for k,v in of.items():
        nv=nf.get(k,{})
        l=set(v)-set(nv); a=set(nv)-set(v)
        lost+=len(l); added+=len(a)
        if l: funds_lost+=1
        if a: funds_gained+=1
        if not l and not a: funds_same+=1
        if not nv: funds_lost_all+=1
        delta_hist[len(v)-len(nv)]+=1
        lost_pct+=sum(v[b] for b in l)
        if v and nv:
            o1=max(v,key=lambda b:v[b]); n1=max(nv,key=lambda b:nv[b])
            if o1!=n1: top1_changed+=1
    new_funds=len(set(nf)-set(of))
    print(f'== {per}: old rows {orows} funds {len(of)} | new rows {nrows} funds {len(nf)}')
    print(f'   lost pairs {lost} added pairs {added} net {nrows-orows} | funds_lost {funds_lost} funds_gained {funds_gained} funds_unchanged {funds_same} funds_all_rows_gone {funds_lost_all} new_funds {new_funds}')
    print(f'   top1_changed {top1_changed} | sum pct_nav of lost rows {lost_pct:.1f}pp')
    print('   delta hist',sorted(delta_hist.items())[:12],'...tail',sorted(delta_hist.items())[-6:])

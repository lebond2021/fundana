import json, sqlite3, statistics, collections
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
FC='fundana-risk-2026.12.1'
out={}
rows=[dict(r) for r in c.execute("""select fcode, annual_dec, vol_dec, mdd_dec, sharpe, raw_sharpe, sortino, raw_sortino,
 calmar_dec, raw_calmar, sharpe_cap_hit, sortino_cap_hit, calmar_cap_hit, basis_quality, n_obs
 from fund_metric where period_days=365 and formula_contract=?""",(FC,))]
out['n']=len(rows)
def q(vals,p):
    vals=sorted(v for v in vals if v is not None)
    if not vals: return None
    k=(len(vals)-1)*p; f=int(k); c2=min(f+1,len(vals)-1)
    return round(vals[f]+(vals[c2]-vals[f])*(k-f),4)
for k in ('raw_sharpe','raw_sortino','raw_calmar','sharpe','sortino','calmar_dec'):
    vals=[r[k] for r in rows]
    out[k]={'q01':q(vals,0.01),'q25':q(vals,0.25),'q50':q(vals,0.5),'q75':q(vals,0.75),'q99':q(vals,0.99),
            'min':min((v for v in vals if v is not None), default=None),'max':max((v for v in vals if v is not None), default=None),
            'nonnull':sum(1 for v in vals if v is not None)}
for k in ('sharpe_cap_hit','sortino_cap_hit','calmar_cap_hit'):
    out[k]=sum(int(r[k] or 0) for r in rows)
out['sortino_at_cap']=collections.Counter(round(r['sortino'],6) for r in rows if r['sortino'] is not None).most_common(6)
out['sortino_at_10']=sum(1 for r in rows if r['sortino']==10.0)
out['sortino_at_minus10']=sum(1 for r in rows if r['sortino']==-10.0)
out['calmar_at_20']=sum(1 for r in rows if r['calmar_dec']==20.0)
out['sharpe_at_5']=sum(1 for r in rows if r['sharpe']==5.0)
out['raw_sortino_gt10']=sum(1 for r in rows if (r['raw_sortino'] or 0)>10)
out['raw_sortino_lt_minus10']=sum(1 for r in rows if (r['raw_sortino'] or 0)<-10)
out['raw_calmar_gt20']=sum(1 for r in rows if (r['raw_calmar'] or 0)>20)
out['raw_sharpe_gt5']=sum(1 for r in rows if (r['raw_sharpe'] or 0)>5)
out['raw_sharpe_lt_minus5']=sum(1 for r in rows if (r['raw_sharpe'] or 0)<-5)
# 分层：仅母体（有 annual 且 basis primary）
mom=[r for r in rows if r['annual_dec'] is not None and r['basis_quality']=='primary']
out['scored_n']=len(mom)
out['scored_sortino_cap']=sum(1 for r in mom if r['sortino']==10.0)
out['scored_raw_sortino_gt10']=sum(1 for r in mom if (r['raw_sortino'] or 0)>10)
out['scored_mdd_zero']=sum(1 for r in mom if (r['mdd_dec'] or 0)==0)
out['scored_calmar_null']=sum(1 for r in mom if r['calmar_dec'] is None)
# 并列：sortino 相同值的组
cnt=collections.Counter(round(r['sortino'],4) for r in mom if r['sortino'] is not None)
out['tie_groups']=[{'v':k,'n':v} for k,v in cnt.most_common(5)]
out['tie_n_at_10']=cnt.get(10.0,0)
# 决策层分布
run=c.execute("select run_id from publication order by generation desc limit 1").fetchone()[0]
out['layers']=collections.Counter((r[0],r[1]) for r in c.execute("select layer_reached, passed, count(*) from screen_decision where run_id=? group by 1,2",(run,))).most_common()
out['reason_top']=collections.Counter(r[0] for r in c.execute("select reason_codes_json from screen_decision where run_id=? and passed=0",(run,))).most_common(10)
print(json.dumps(out, ensure_ascii=False, default=str))

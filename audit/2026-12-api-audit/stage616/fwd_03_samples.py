
import sqlite3, json, sys, time
DB='file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(DB,uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): (lambda r: r[0] if r is not None else None)(c.execute(s,p).fetchone())
row1=lambda s,p=(): c.execute(s,p).fetchone()
def d(x):
    return dict(x) if x is not None else {}
NEW='20261212T130215-screen-5606b7'
t0=time.time()
def tick(k): print(f"[t {time.time()-t0:6.2f}s] {k}", file=sys.stderr); sys.stderr.flush()

def enrich(rows):
    out=[]
    for r in rows:
        co=d(row1("""SELECT publication_id,formula_contract,strategy_version,source,created_at,
                  json_extract(freeze_json,'$.config_hash') config_hash,
                  json_extract(freeze_json,'$.code_version') code_version,
                  json_extract(freeze_json,'$.risk_free_rate') risk_free_rate
                  FROM forward_cohort WHERE cohort_id=?""",(r['cohort_id'],)))
        mem=q("SELECT role,matched_to,style_code,formal_score FROM forward_member WHERE cohort_id=? AND fcode=? ORDER BY role,matched_to",(r['cohort_id'],r['fcode']))
        lc=d(row1("SELECT lifecycle_state,disclosure_state,availability_state FROM fund_lifecycle_state WHERE fcode=?",(r['fcode'],)))
        fund=d(row1("SELECT name,fund_status,type_group FROM fund WHERE fcode=?",(r['fcode'],)))
        sc=d(row1("SELECT family_id,class_letter,is_primary FROM fund_share_class WHERE fcode=?",(r['fcode'],)))
        buy=d(row1("SELECT buyable_state,purchase_status,redemption_status FROM fund_buyable_daily WHERE fcode=? AND business_date=?",
                (r['fcode'],one("SELECT business_date FROM forward_cohort WHERE cohort_id=?",(r['cohort_id'],)))))
        rev=d(row1("""SELECT revision_no,is_initial,prev_status,new_status,prev_return_pct,new_return_pct,inputs_version,publication_id,computed_at,reason
                   FROM forward_observation_revision WHERE cohort_id=? AND fcode=? AND horizon_days=? ORDER BY revision_no DESC LIMIT 1""",
                (r['cohort_id'],r['fcode'],r['horizon_days'])))
        out.append({**r,'cohort':co,'member_rows':mem,'member_mult':len(mem),'lifecycle':lc,'fund':fund,'share_class':sc,
                    'buyable_at_freeze':buy,'latest_revision':rev})
    return out

base="""SELECT cohort_id,fcode,horizon_days,status,reason_code,start_date,end_date,n_obs,max_gap_days,start_lag_days,
 total_return_pct,annual_dec,mdd_dec,revision_no,computed_at,last_computed_at
 FROM forward_observation WHERE cohort_id<>? """
samples={}
samples['matured']=enrich(q(base+" AND status='matured' ORDER BY cohort_id DESC,fcode LIMIT 5",(NEW,)))
samples['not_ready']=enrich(q(base+" AND status='not_ready' AND horizon_days=90 ORDER BY cohort_id DESC,fcode LIMIT 3",(NEW,))
   + q(base+" AND status='not_ready' AND horizon_days=30 AND reason_code='horizon_not_elapsed' ORDER BY cohort_id DESC,fcode LIMIT 2",(NEW,)))
tick('matured/notready')
grid_only=q("""SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.start_date,o.end_date,o.n_obs,o.max_gap_days,
 o.start_lag_days,o.total_return_pct,o.annual_dec,o.mdd_dec,o.revision_no,o.computed_at,o.last_computed_at,
 (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) member_mult
 FROM forward_observation o WHERE o.cohort_id<>?
 AND (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)>1
 ORDER BY member_mult DESC,o.cohort_id,o.fcode LIMIT 5""",(NEW,))
samples['grid_only_224620']=enrich(grid_only)
tick('grid_only')
ctrl=q("""SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.start_date,o.end_date,o.n_obs,o.max_gap_days,
 o.start_lag_days,o.total_return_pct,o.annual_dec,o.mdd_dec,o.revision_no,o.computed_at,o.last_computed_at,
 1 member_mult
 FROM forward_observation o WHERE o.cohort_id<>? AND o.status='matured'
 AND (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)=1
 ORDER BY o.cohort_id,o.fcode LIMIT 5""",(NEW,))
samples['stock_only_201192_control_mult1']=enrich(ctrl)
samples['stock_only_note']='observed set difference (observation rows without forward_member) = 0; these 5 rows are mult=1 controls'
tick('control')
print(json.dumps({'samples':samples,'obs_only_count':one("""SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id<>? AND NOT EXISTS
 (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)""",(NEW,))},ensure_ascii=False,indent=1,default=str))
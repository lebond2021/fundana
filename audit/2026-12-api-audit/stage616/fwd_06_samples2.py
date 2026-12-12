
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
c.execute("BEGIN")
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): (lambda r: r[0] if r is not None else None)(c.execute(s,p).fetchone())
row1=lambda s,p=(): c.execute(s,p).fetchone()
def d(x): return dict(x) if x is not None else {}
SNAP="o.cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at < '2026-12-12T00:00:00+08:00')"
def enrich(rows):
    res=[]
    for r in rows:
        co=d(row1("""SELECT publication_id,formula_contract,strategy_version,source,created_at,
          json_extract(freeze_json,'$.config_hash') config_hash, json_extract(freeze_json,'$.code_version') code_version
          FROM forward_cohort WHERE cohort_id=?""",(r['cohort_id'],)))
        mem=q("SELECT role,matched_to,style_code FROM forward_member WHERE cohort_id=? AND fcode=? ORDER BY role,matched_to",(r['cohort_id'],r['fcode']))
        lc=d(row1("SELECT lifecycle_state,disclosure_state,availability_state FROM fund_lifecycle_state WHERE fcode=?",(r['fcode'],)))
        fund=d(row1("SELECT name,fund_status,type_group FROM fund WHERE fcode=?",(r['fcode'],)))
        sc=d(row1("SELECT family_id,class_letter FROM fund_share_class WHERE fcode=?",(r['fcode'],)))
        buy=d(row1("SELECT buyable_state,purchase_status,redemption_status FROM fund_buyable_daily WHERE fcode=? AND business_date=?",
             (r['fcode'],one("SELECT business_date FROM forward_cohort WHERE cohort_id=?",(r['cohort_id'],)))))
        rev=d(row1("""SELECT revision_no,is_initial,prev_status,new_status,inputs_version,publication_id,computed_at,reason
             FROM forward_observation_revision WHERE cohort_id=? AND fcode=? AND horizon_days=? ORDER BY revision_no DESC LIMIT 1""",
             (r['cohort_id'],r['fcode'],r['horizon_days'])))
        res.append({**r,'cohort':co,'member_rows':mem,'member_mult':len(mem),'lifecycle':lc,'fund':fund,'share_class':sc,
                    'buyable_at_freeze':buy,'latest_revision':rev})
    return res
BASE="""SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.start_date,o.end_date,o.n_obs,o.max_gap_days,o.start_lag_days,
 o.total_return_pct,o.annual_dec,o.mdd_dec,o.revision_no,o.computed_at,o.last_computed_at FROM forward_observation o WHERE """+SNAP
def one_per_cohort(sql, n=5):
    rows=q(sql); seen=set(); out=[]
    for r in rows:
        if r['cohort_id'] in seen: continue
        seen.add(r['cohort_id']); out.append(r)
        if len(out)>=n: break
    return out
S={}
S['matured_5']=enrich(one_per_cohort(BASE+" AND o.status='matured' ORDER BY o.cohort_id DESC,o.fcode"))
S['not_ready_5']=enrich(
   one_per_cohort(BASE+" AND o.status='not_ready' AND o.horizon_days=90 ORDER BY o.cohort_id DESC,o.fcode",3)
 + one_per_cohort(BASE+" AND o.status='not_ready' AND o.horizon_days=180 ORDER BY o.cohort_id DESC,o.fcode",1)
 + one_per_cohort(BASE+" AND o.status='not_ready' AND o.horizon_days=365 ORDER BY o.cohort_id DESC,o.fcode",1))
S['grid_only_5']=enrich(one_per_cohort("""SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.start_date,o.end_date,o.n_obs,o.max_gap_days,o.start_lag_days,
 o.total_return_pct,o.annual_dec,o.mdd_dec,o.revision_no,o.computed_at,o.last_computed_at,
 (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) member_mult
 FROM forward_observation o WHERE """+SNAP+""" AND (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)>1
 ORDER BY member_mult DESC,o.cohort_id,o.fcode"""))
S['stock_only_5']=enrich(one_per_cohort(BASE+""" AND o.status='matured'
 AND (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)=1
 ORDER BY o.cohort_id,o.fcode"""))
S['note']='stock-only set difference = 0 rows; the 5 rows above are mult=1 controls (present once in both calibers)'
print(json.dumps(S,ensure_ascii=False,indent=1,default=str))

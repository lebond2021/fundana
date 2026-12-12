
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): (lambda r: r[0] if r else None)(c.execute(s,p).fetchone())
print(json.dumps({
 'now':one("SELECT datetime('now','localtime')"),
 'obs_total':one("SELECT COUNT(*) FROM forward_observation"),
 'grid':one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode"),
 'rev_rows':one("SELECT COUNT(*) FROM forward_observation_revision"),
 'cohorts':q("SELECT cohort_id,business_date,created_at,publication_id,formula_contract FROM forward_cohort ORDER BY created_at DESC LIMIT 4"),
 'pub_top':q("SELECT publication_id,generation,created_at,nav_as_of,status,formula_contract FROM publication ORDER BY generation DESC LIMIT 4"),
 'c20261211':q("SELECT substr(computed_at,1,10) d,status,COUNT(*) n FROM forward_observation WHERE cohort_id='20261211T073802-screen-2e8975' GROUP BY 1,2"),
 'c20261211_rev':q("""SELECT is_initial,prev_status,new_status,reason,substr(computed_at,1,19) t,COUNT(*) n FROM forward_observation_revision
   WHERE cohort_id='20261211T073802-screen-2e8975' GROUP BY 1,2,3,4,5"""),
 'sample_ledger':q("""SELECT fcode,horizon_days,is_initial,prev_status,new_status,reason,computed_at,inputs_version FROM forward_observation_revision
   WHERE cohort_id='20261211T073802-screen-2e8975' AND fcode='000016' ORDER BY horizon_days"""),
},ensure_ascii=False,indent=1,default=str))

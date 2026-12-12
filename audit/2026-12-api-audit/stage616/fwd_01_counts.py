
import sqlite3, json, sys, time
DB='file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(DB,uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
CUT='2026-12-12'
t0=time.time()
def tick(k):
    print(f"[t {time.time()-t0:6.2f}s] {k}", file=sys.stderr); sys.stderr.flush()
out={'generated_at':one("SELECT datetime('now','localtime')"),'db':DB,'asof_cut':CUT}
out['meta']={
 'max_nav_date':one("SELECT MAX(nav_date) FROM fund_nav_daily"),
 'publication_latest':q("SELECT publication_id,generation,created_at,nav_as_of,status,formula_contract FROM publication ORDER BY generation DESC LIMIT 3"),
 'cohort_count':one("SELECT COUNT(*) FROM forward_cohort"),
 'revision_rows':one("SELECT COUNT(*) FROM forward_observation_revision"),
 'schema':one("SELECT MAX(version) FROM schema_migration"),
}
tick('meta')
def smap(where='',p=()):
    return {f"{r['status']}|{r['horizon_days']}":r['n'] for r in q(
      "SELECT status,horizon_days,COUNT(*) n FROM forward_observation "+where+" GROUP BY 1,2",p)}
cnt={}
cnt['obs_total']=one("SELECT COUNT(*) FROM forward_observation")
cnt['obs_distinct_pk']=one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode,horizon_days FROM forward_observation)")
cnt['grid_total']=one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode")
cnt['asof_obs_total']=one("SELECT COUNT(*) FROM forward_observation WHERE computed_at<?",(CUT,))
cnt['asof_grid_total']=one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.computed_at<?",(CUT,))
cnt['asof_status']=smap("WHERE computed_at<?",(CUT,))
cnt['cur_status']=smap()
cnt['asof_grid_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q("""
 SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o
 JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
 WHERE o.computed_at<? GROUP BY 1,2""",(CUT,))}
cnt['cur_grid_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q("""
 SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o
 JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode GROUP BY 1,2""")}
tick('counts')
cnt['asof_by_computed_date']=q("SELECT substr(computed_at,1,10) d,status,COUNT(*) n FROM forward_observation WHERE computed_at<? GROUP BY 1,2 ORDER BY 1,2",(CUT,))
cnt['matured_22903']=one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND computed_at<?",(CUT,))
cnt['matured_now']=one("SELECT COUNT(*) FROM forward_observation WHERE status='matured'")
cnt['cohort_rows']=q("SELECT cohort_id,business_date,created_at,publication_id,formula_contract,strategy_version FROM forward_cohort ORDER BY business_date")
out['counts']=cnt
def crosstab(where='',p=()):
    return q("""SELECT horizon_days,status,COALESCE(reason_code,'(none)') reason_code,COUNT(*) n
                FROM forward_observation """+where+""" GROUP BY 1,2,3 ORDER BY 1,2,3""",p)
out['cross_tab']={'asof_stock':crosstab("WHERE computed_at<?",(CUT,)),'current_stock':crosstab()}
tick('crosstab')
r={}
r['rows']=one("SELECT COUNT(*) FROM forward_observation_revision")
r['distinct_obs']=one("SELECT COUNT(DISTINCT observation_id) FROM forward_observation_revision")
r['reason']=q("SELECT COALESCE(reason,'(null)') reason,COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC")
r['horizon']=q("SELECT horizon_days,COUNT(*) n FROM forward_observation_revision GROUP BY 1")
r['cohort']=q("SELECT cohort_id,COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC")
r['is_initial']=q("SELECT is_initial,COUNT(*) n FROM forward_observation_revision GROUP BY 1")
r['revision_no']=q("SELECT revision_no,COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 1")
r['transition']=q("SELECT COALESCE(prev_status,'(null)') p,new_status,COUNT(*) n FROM forward_observation_revision GROUP BY 1,2 ORDER BY 3 DESC")
r['computed_at_distinct']=one("SELECT COUNT(DISTINCT computed_at) FROM forward_observation_revision")
r['computed_at_range']=one("SELECT MIN(computed_at)||' .. '||MAX(computed_at) FROM forward_observation_revision")
r['inputs_version_distinct']=one("SELECT COUNT(DISTINCT inputs_version) FROM forward_observation_revision")
r['inputs_version_top']=q("SELECT inputs_version,COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC LIMIT 5")
r['publication_distinct']=one("SELECT COUNT(DISTINCT publication_id) FROM forward_observation_revision")
r['nulls']={k:one("SELECT COUNT(*) FROM forward_observation_revision WHERE "+k+" IS NULL") for k in
  ['prev_value','new_value','prev_status','prev_return_pct','new_return_pct','inputs_version','publication_id','computed_at','same_day_revision_of']}
tick('rev basic')
r['revno_vs_ledger_mismatch']=one("""
 WITH k AS (SELECT cohort_id,fcode,horizon_days,COUNT(*) k FROM forward_observation_revision GROUP BY 1,2,3)
 SELECT COUNT(*) FROM forward_observation o JOIN k
   ON k.cohort_id=o.cohort_id AND k.fcode=o.fcode AND k.horizon_days=o.horizon_days
 WHERE o.revision_no>0 AND o.revision_no<>k.k""")
r['orphan']=one("""SELECT COUNT(*) FROM forward_observation_revision x WHERE NOT EXISTS (
  SELECT 1 FROM forward_observation o WHERE o.cohort_id=x.cohort_id AND o.fcode=x.fcode AND o.horizon_days=x.horizon_days)""")
r['new_value_current_mismatch']=one("""SELECT COUNT(*) FROM forward_observation_revision x JOIN forward_observation o
  ON o.cohort_id=x.cohort_id AND o.fcode=x.fcode AND o.horizon_days=x.horizon_days
  WHERE json_extract(x.new_value,'$.status')<>o.status
     OR ABS(COALESCE(json_extract(x.new_value,'$.total_return_pct'),-9e9)-COALESCE(o.total_return_pct,-9e9))>1e-9""")
tick('rev joins')
r['obs_revision_no_dist']=q("SELECT revision_no,COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 1")
r['ledger_per_obs_dist']=q("SELECT k,COUNT(*) n FROM (SELECT observation_id,COUNT(*) k FROM forward_observation_revision GROUP BY 1) GROUP BY 1 ORDER BY 1")
r['same_day_links']=one("SELECT COUNT(*) FROM forward_observation_revision WHERE same_day_revision_of IS NOT NULL")
out['revisions']=r
t={}
t['last_null']=one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at IS NULL")
t['eq']=one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at=computed_at")
t['ne']=one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at<>computed_at")
t['computed_range']=one("SELECT MIN(computed_at)||' .. '||MAX(computed_at) FROM forward_observation")
t['last_range']=one("SELECT MIN(last_computed_at)||' .. '||MAX(last_computed_at) FROM forward_observation")
t['drift_rows']=one("""SELECT COUNT(*) FROM forward_observation WHERE revision_no=0 AND last_computed_at>computed_at
   AND status='matured' AND end_date=(SELECT MAX(nav_date) FROM fund_nav_daily)""")
t['drift_examples']=q("""SELECT cohort_id,fcode,horizon_days,status,end_date,n_obs,total_return_pct,computed_at,last_computed_at,revision_no
   FROM forward_observation WHERE revision_no=0 AND last_computed_at>computed_at AND status='matured'
   AND end_date=(SELECT MAX(nav_date) FROM fund_nav_daily) LIMIT 5""")
t['distinct_last_ts']=one("SELECT COUNT(DISTINCT last_computed_at) FROM forward_observation")
t['last_by_date']=q("SELECT substr(last_computed_at,1,10) d,COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 1")
out['time_semantics']=t
tick('done')
print(json.dumps(out,ensure_ascii=False,indent=1,default=str))

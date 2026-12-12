
import sqlite3, json
from datetime import datetime

DB='file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(DB,uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
CUT='2026-12-12'   # as-of snapshot boundary: computed_at < CUT  => 2026-12-11 状态

out={'generated_at':one("SELECT datetime('now','localtime')"),'db':DB,'asof_cut':CUT}

out['meta']={
 'max_nav_date':one("SELECT MAX(nav_date) FROM fund_nav_daily"),
 'publication_latest':q("SELECT publication_id,generation,created_at,nav_as_of,status,formula_contract FROM publication ORDER BY generation DESC LIMIT 3"),
 'cohort_count':one("SELECT COUNT(*) FROM forward_cohort"),
 'revision_rows':one("SELECT COUNT(*) FROM forward_observation_revision"),
}

# ---------- 1. three calibers, current + as-of ----------
def status_map(where='',p=()):
    return {f"{r['status']}|{r['horizon_days']}":r['n'] for r in q(
      "SELECT status,horizon_days,COUNT(*) n FROM forward_observation "+where+" GROUP BY 1,2",p)}
cnt={}
cnt['obs_total']=one("SELECT COUNT(*) FROM forward_observation")
cnt['obs_distinct_pk']=one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode,horizon_days FROM forward_observation)")
cnt['grid_total']=one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode")
cnt['asof_obs_total']=one("SELECT COUNT(*) FROM forward_observation WHERE computed_at<?",(CUT,))
cnt['asof_grid_total']=one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.computed_at<?",(CUT,))
cnt['asof_status']=status_map("WHERE computed_at<?",(CUT,))
cnt['cur_status']=status_map()
cnt['asof_grid_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q("""
 SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o
 JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
 WHERE o.computed_at<? GROUP BY 1,2""",(CUT,))}
cnt['cur_grid_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q("""
 SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o
 JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode GROUP BY 1,2""")}
cnt['asof_obs_by_computed_date']=q("SELECT substr(computed_at,1,10) d,status,COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 1,2")
cnt['matured_22903_check']=one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND computed_at<?",(CUT,))
cnt['matured_now']=one("SELECT COUNT(*) FROM forward_observation WHERE status='matured'")
out['counts']=cnt

# ---------- 2. cross tab horizon x status x reason ----------
def crosstab(where='',p=()):
    return q("""SELECT horizon_days,status,COALESCE(reason_code,'(none)') reason_code,COUNT(*) n
                FROM forward_observation """+where+""" GROUP BY 1,2,3 ORDER BY 1,2,3""",p)
out['cross_tab']={'asof_stock':crosstab("WHERE computed_at<?",(CUT,)),'current_stock':crosstab()}

# ---------- 3. diff 23428: multiset difference grid - stock (as-of) ----------
def extras(where_extra='',p=()):
    return q("""
    WITH mult AS (
      SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.computed_at,
             (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) AS m
      FROM forward_observation o WHERE o.computed_at<?
    )
    SELECT horizon_days,status,COALESCE(reason_code,'(none)') reason_code,SUM(m-1) extra,COUNT(*) rows_with_mult
    FROM mult WHERE m>1 GROUP BY 1,2,3 ORDER BY 1,4 DESC""",(CUT,))
out['diff_23428']={}
out['diff_23428']['total']=one("""
 WITH mult AS (SELECT o.cohort_id,o.fcode,(SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) m
   FROM forward_observation o WHERE o.computed_at<?)
 SELECT COALESCE(SUM(m-1),0) FROM mult WHERE m>1""",(CUT,))
out['diff_23428']['by_horizon_status_reason']=extras()
out['diff_23428']['by_cohort']=q("""
 WITH mult AS (SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,(SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) m
   FROM forward_observation o WHERE o.computed_at<?)
 SELECT cohort_id,SUM(m-1) extra,SUM(CASE WHEN m>1 THEN 1 ELSE 0 END) dup_rows FROM mult GROUP BY 1 ORDER BY 2 DESC""",(CUT,))
out['diff_23428']['mult_distribution']=q("""
 SELECT m mult,COUNT(*) pairs,SUM(m-1) extra FROM (
   SELECT o.cohort_id,o.fcode,(SELECT COUNT(*) FROM forward_member mm WHERE mm.cohort_id=o.cohort_id AND mm.fcode=o.fcode) m
   FROM forward_observation o WHERE o.computed_at<? AND o.horizon_days=30) WHERE m>1 GROUP BY 1 ORDER BY 1""",(CUT,))
out['diff_23428']['role_rows']=q("""
 SELECT role,COUNT(*) n,COUNT(DISTINCT cohort_id||'|'||fcode) pairs FROM forward_member GROUP BY 1""")
out['diff_23428']['role_extra']=q("""
 WITH d AS (SELECT cohort_id,fcode,COUNT(*) mult FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
 SELECT m.role,COUNT(*) rows_n,SUM(d.mult-1) extra_attrib
 FROM d JOIN forward_member m ON m.cohort_id=d.cohort_id AND m.fcode=d.fcode
 GROUP BY 1""")
out['diff_23428']['distinct_fcode']=one("""
 WITH d AS (SELECT cohort_id,fcode FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
 SELECT COUNT(DISTINCT fcode) FROM d""")
out['diff_23428']['share_class_same_family']=one("""
 WITH d AS (SELECT DISTINCT cohort_id,fcode FROM forward_member GROUP BY cohort_id,fcode HAVING COUNT(*)>1)
 SELECT COUNT(*) FROM (
   SELECT d.cohort_id, sc.family_id, COUNT(DISTINCT d.fcode) nf
   FROM d JOIN fund_share_class sc ON sc.fcode=d.fcode
   WHERE sc.family_id IS NOT NULL GROUP BY 1,2 HAVING COUNT(DISTINCT d.fcode)>1)""")
out['diff_23428']['extra_rows_lifecycle']=q("""
 WITH d AS (SELECT cohort_id,fcode,COUNT(*)-1 extra FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
 SELECT COALESCE(s.lifecycle_state,'(no_state)') st,SUM(d.extra) extra,COUNT(DISTINCT d.fcode) fcodes
 FROM d LEFT JOIN fund_lifecycle_state s ON s.fcode=d.fcode GROUP BY 1 ORDER BY 2 DESC""")
out['diff_23428']['extra_rows_terminated_list']=[r['fcode'] for r in q("""
 WITH d AS (SELECT cohort_id,fcode,COUNT(*)-1 extra FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
 SELECT DISTINCT d.fcode FROM d JOIN fund_lifecycle_state s ON s.fcode=d.fcode WHERE s.lifecycle_state='TERMINATED'""")]
out['diff_23428']['extra_rows_buyable_at_freeze']=q("""
 WITH d AS (SELECT cohort_id,fcode,COUNT(*)-1 extra FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)
 SELECT COALESCE(b.buyable_state,'no_snapshot') st,SUM(d.extra) extra
 FROM d JOIN forward_cohort c2 ON c2.cohort_id=d.cohort_id
 LEFT JOIN fund_buyable_daily b ON b.fcode=d.fcode AND b.business_date=c2.business_date
 GROUP BY 1 ORDER BY 2 DESC""")
out['diff_23428']['obs_only']=one("""
 SELECT COUNT(*) FROM forward_observation o WHERE NOT EXISTS
 (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)""")

# ---------- 4. diff 3959: 30d matured ----------
d={}
d['asof_matured_30d_stock']=one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND horizon_days=30 AND computed_at<?",(CUT,))
d['asof_matured_30d_grid']=one("""SELECT COUNT(*) FROM forward_observation o JOIN forward_member m
 ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured' AND o.horizon_days=30 AND o.computed_at<?""",(CUT,))
d['delta']=d['asof_matured_30d_grid']-d['asof_matured_30d_stock']
d['extras_30d_matured']=one("""
 WITH mult AS (SELECT o.cohort_id,o.fcode,(SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) m
  FROM forward_observation o WHERE o.computed_at<? AND o.status='matured' AND o.horizon_days=30)
 SELECT COALESCE(SUM(m-1),0) FROM mult WHERE m>1""",(CUT,))
d['matured_by_cohort_now']=q("""SELECT cohort_id,status,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx
 FROM forward_observation WHERE horizon_days=30 AND status='matured' GROUP BY 1,2 ORDER BY 3 DESC""")
d['matured_by_computed_date']=q("""SELECT substr(computed_at,1,10) d,COUNT(*) n FROM forward_observation
 WHERE status='matured' AND horizon_days=30 GROUP BY 1 ORDER BY 1""")
d['new_matured_after_cut']=q("""SELECT cohort_id,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
 WHERE status='matured' AND horizon_days=30 AND computed_at>=? GROUP BY 1""",(CUT,))
d['cohort_20261112']=q("""SELECT status,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
 WHERE cohort_id='20261112T073236-screen-34e360' AND horizon_days=30 GROUP BY 1""")
d['still_not_ready_20261112']=q("""SELECT reason_code,COUNT(*) n FROM forward_observation
 WHERE cohort_id='20261112T073236-screen-34e360' AND horizon_days=30 AND status<>'matured' GROUP BY 1""")
out['diff_3959']=d

# ---------- 5. revision ledger profile ----------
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
r['nulls']={k:one(f"SELECT COUNT(*) FROM forward_observation_revision WHERE {k} IS NULL") for k in
  ['prev_value','new_value','prev_status','prev_return_pct','new_return_pct','inputs_version','publication_id','computed_at','same_day_revision_of']}
r['revno_vs_ledger_mismatch']=one("""SELECT COUNT(*) FROM (
  SELECT o.revision_no rn,(SELECT COUNT(*) FROM forward_observation_revision x WHERE x.observation_id=o.cohort_id||'|'||o.fcode||'|'||o.horizon_days) k
  FROM forward_observation o WHERE o.revision_no>0) WHERE rn<>k""")
r['orphan']=one("""SELECT COUNT(*) FROM forward_observation_revision x WHERE NOT EXISTS (
  SELECT 1 FROM forward_observation o WHERE o.cohort_id||'|'||o.fcode||'|'||o.horizon_days=x.observation_id)""")
r['new_value_current_mismatch']=one("""SELECT COUNT(*) FROM forward_observation_revision x JOIN forward_observation o
  ON o.cohort_id||'|'||o.fcode||'|'||o.horizon_days=x.observation_id
  WHERE json_extract(x.new_value,'$.status')<>o.status
     OR ABS(COALESCE(json_extract(x.new_value,'$.total_return_pct'),-9e9)-COALESCE(o.total_return_pct,-9e9))>1e-9""")
r['obs_revision_no_dist']=q("SELECT revision_no,COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 1")
r['ledger_per_obs_dist']=q("SELECT k,COUNT(*) n FROM (SELECT observation_id,COUNT(*) k FROM forward_observation_revision GROUP BY 1) GROUP BY 1 ORDER BY 1")
out['revisions']=r

# ---------- 6. computed_at vs last_computed_at ----------
t={}
t['last_null']=one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at IS NULL")
t['eq']=one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at=computed_at")
t['ne']=one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at<>computed_at")
t['computed_range']=one("SELECT MIN(computed_at)||' .. '||MAX(computed_at) FROM forward_observation")
t['last_range']=one("SELECT MIN(last_computed_at)||' .. '||MAX(last_computed_at) FROM forward_observation")
t['payload_drift_rows']=one("""SELECT COUNT(*) FROM forward_observation WHERE revision_no=0 AND last_computed_at>computed_at
   AND status='matured' AND end_date=(SELECT MAX(nav_date) FROM fund_nav_daily)""")
t['payload_drift_examples']=q("""SELECT cohort_id,fcode,horizon_days,status,end_date,n_obs,total_return_pct,computed_at,last_computed_at,revision_no
   FROM forward_observation WHERE revision_no=0 AND last_computed_at>computed_at AND status='matured'
   AND end_date=(SELECT MAX(nav_date) FROM fund_nav_daily) LIMIT 5""")
t['distinct_last_timestamps']=one("SELECT COUNT(DISTINCT last_computed_at) FROM forward_observation")
t['last_by_date']=q("SELECT substr(last_computed_at,1,10) d,COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 1")
out['time_semantics']=t

print(json.dumps(out,ensure_ascii=False,indent=1,default=str))

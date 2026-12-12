
import sqlite3, json, sys, time
DB='file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(DB,uri=True); c.row_factory=sqlite3.Row
c.execute("BEGIN")   # consistent read snapshot (WAL)
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): (lambda r: r[0] if r is not None else None)(c.execute(s,p).fetchone())
row1=lambda s,p=(): c.execute(s,p).fetchone()
def d(x): return dict(x) if x is not None else {}
SNAP="o.cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at < '2026-12-12T00:00:00+08:00')"
t0=time.time()
def tick(k): print(f"[t {time.time()-t0:6.2f}s] {k}", file=sys.stderr); sys.stderr.flush()
out={'generated_at':one("SELECT datetime('now','localtime')"),'db':DB,
     'snapshot_def':"cohort.created_at < 2026-12-12T00:00:00+08:00 (24 cohorts, 2026-11-01..12-11)"}
out['meta']={
 'max_nav_date':one("SELECT MAX(nav_date) FROM fund_nav_daily"),
 'publication_latest':q("SELECT publication_id,generation,created_at,nav_as_of,status,formula_contract FROM publication ORDER BY generation DESC LIMIT 4"),
 'cohort_count_now':one("SELECT COUNT(*) FROM forward_cohort"),
 'cohort_count_snap':one("SELECT COUNT(*) FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00'"),
 'schema':one("SELECT MAX(version) FROM schema_migration"),
 'obs_total_now':one("SELECT COUNT(*) FROM forward_observation"),
 'grid_now':one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode"),
 'rev_rows_now':one("SELECT COUNT(*) FROM forward_observation_revision"),
}
tick('meta')
# ---------- tables ----------
tabs=[r['name'] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%forward%' OR name LIKE '%revision%') ORDER BY name")]
tinfo={}
for t in tabs:
    cols=q(f"PRAGMA table_info({t})")
    idx=[{"name":i['name'],"unique":i['unique'],"cols":[x['name'] for x in q(f"PRAGMA index_info({i['name']})")]} for i in q(f"PRAGMA index_list({t})")]
    tinfo[t]={"rows":one(f"SELECT COUNT(*) FROM {t}"),"pk":[x['name'] for x in cols if x['pk']],
              "columns":[{"name":x['name'],"type":x['type'],"pk":x['pk'],"notnull":x['notnull']} for x in cols],
              "indexes":idx,"time_cols":[x['name'] for x in cols if any(k in x['name'].lower() for k in ('_at','date','time'))]}
out['tables']=tinfo
tick('tables')
# ---------- counts ----------
cnt={}
cnt['snap_obs']=one(f"SELECT COUNT(*) FROM forward_observation o WHERE {SNAP}")
cnt['snap_grid']=one(f"SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE {SNAP}")
cnt['snap_distinct_pk']=one(f"SELECT COUNT(*) FROM (SELECT DISTINCT o.cohort_id,o.fcode,o.horizon_days FROM forward_observation o WHERE {SNAP})")
cnt['snap_member_rows']=one("SELECT COUNT(*) FROM forward_member WHERE cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00')")
cnt['snap_member_pairs']=one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member WHERE cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00'))")
cnt['snap_matured']=one(f"SELECT COUNT(*) FROM forward_observation o WHERE {SNAP} AND o.status='matured'")
cnt['snap_not_ready']=one(f"SELECT COUNT(*) FROM forward_observation o WHERE {SNAP} AND o.status='not_ready'")
cnt['snap_unverifiable']=one(f"SELECT COUNT(*) FROM forward_observation o WHERE {SNAP} AND o.status='unverifiable'")
cnt['snap_grid_matured']=one(f"SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE {SNAP} AND o.status='matured'")
cnt['snap_grid_not_ready']=one(f"SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE {SNAP} AND o.status='not_ready'")
cnt['snap_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q(f"SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o WHERE {SNAP} GROUP BY 1,2")}
cnt['snap_grid_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q(f"SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE {SNAP} GROUP BY 1,2")}
cnt['now_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q("SELECT status,horizon_days,COUNT(*) n FROM forward_observation GROUP BY 1,2")}
cnt['now_grid_status']={f"{r['status']}|{r['horizon_days']}":r['n'] for r in q("SELECT o.status,o.horizon_days,COUNT(*) n FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode GROUP BY 1,2")}
out['counts']=cnt
out['cross_tab']={'snap':q(f"""SELECT o.horizon_days,o.status,COALESCE(o.reason_code,'(none)') reason_code,COUNT(*) n
  FROM forward_observation o WHERE {SNAP} GROUP BY 1,2,3 ORDER BY 1,2,3"""),
 'now':q("""SELECT horizon_days,status,COALESCE(reason_code,'(none)') reason_code,COUNT(*) n
  FROM forward_observation GROUP BY 1,2,3 ORDER BY 1,2,3""")}
tick('counts')
# ---------- diff ----------
BASE=f"""
WITH mm AS (SELECT cohort_id,fcode,COUNT(*) m FROM forward_member GROUP BY 1,2),
rev AS (SELECT cohort_id,fcode,horizon_days,prev_status,prev_value FROM forward_observation_revision WHERE prev_status IS NOT NULL),
base AS (
  SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.computed_at,o.revision_no,mm.m,
         CASE WHEN rev.prev_status IS NOT NULL THEN rev.prev_status ELSE o.status END AS status_asof,
         CASE WHEN rev.prev_value IS NOT NULL THEN COALESCE(json_extract(rev.prev_value,'$.reason_code'),o.reason_code) ELSE o.reason_code END AS reason_asof
  FROM forward_observation o JOIN mm ON mm.cohort_id=o.cohort_id AND mm.fcode=o.fcode
  LEFT JOIN rev ON rev.cohort_id=o.cohort_id AND rev.fcode=o.fcode AND rev.horizon_days=o.horizon_days
  WHERE {SNAP}
)"""
out['diff_23428']={
 'total':one(f"{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1"),
 'dup_pairs':one(f"{BASE} SELECT COUNT(*) FROM (SELECT cohort_id,fcode FROM base WHERE m>1 GROUP BY 1,2)"),
 'by_horizon_status_reason':q(f"""{BASE} SELECT horizon_days,status_asof status,COALESCE(reason_asof,'(none)') reason_code,SUM(m-1) extra,COUNT(*) rows_with_mult
   FROM base WHERE m>1 GROUP BY 1,2,3 ORDER BY 1,2,3"""),
 'by_cohort':q(f"""{BASE} SELECT cohort_id,SUM(m-1) extra,SUM(CASE WHEN m>1 THEN 1 ELSE 0 END) dup_rows,COUNT(*) rows_total,
   SUM(CASE WHEN status_asof='matured' THEN m-1 ELSE 0 END) matured_extra FROM base GROUP BY 1 ORDER BY 2 DESC"""),
 'mult_dist':q(f"{BASE} SELECT m mult,COUNT(*) rows,SUM(m-1) extra FROM base WHERE m>1 GROUP BY 1 ORDER BY 1"),
 'role_rows':q("SELECT role,COUNT(*) n,COUNT(DISTINCT cohort_id||'|'||fcode) pairs FROM forward_member WHERE cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00') GROUP BY 1"),
 'role_attrib':q(f"""WITH d AS (SELECT cohort_id,fcode,COUNT(*) mult FROM forward_member WHERE cohort_id IN
   (SELECT cohort_id FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00') GROUP BY 1,2 HAVING COUNT(*)>1)
   SELECT fm.role,COUNT(*) member_rows FROM d JOIN forward_member fm ON fm.cohort_id=d.cohort_id AND fm.fcode=d.fcode GROUP BY 1"""),
 'dup_fcode_distinct':one(f"{BASE} SELECT COUNT(DISTINCT fcode) FROM base WHERE m>1"),
 'dup_fcode_top':q(f"{BASE} SELECT fcode,MAX(m) m,COUNT(*) keys FROM base WHERE m>1 GROUP BY 1 ORDER BY m DESC LIMIT 6"),
 'share_class_dup_groups':one("""WITH f AS (SELECT DISTINCT fm.cohort_id,fm.fcode FROM forward_member fm WHERE fm.role='formal'
   AND fm.cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00')),
   g AS (SELECT f.cohort_id,sc.family_id,COUNT(DISTINCT f.fcode) nf FROM f JOIN fund_share_class sc ON sc.fcode=f.fcode
   WHERE sc.family_id IS NOT NULL GROUP BY 1,2) SELECT COUNT(*) FROM g WHERE nf>1"""),
 'lifecycle':q(f"""{BASE} SELECT COALESCE(s.lifecycle_state,'(no_state)') st,SUM(m-1) extra,COUNT(DISTINCT base.fcode) fcodes
   FROM base LEFT JOIN fund_lifecycle_state s ON s.fcode=base.fcode WHERE m>1 GROUP BY 1 ORDER BY 2 DESC"""),
 'terminated':q(f"""{BASE} SELECT DISTINCT base.fcode FROM base LEFT JOIN fund_lifecycle_state s ON s.fcode=base.fcode
   WHERE m>1 AND s.lifecycle_state='TERMINATED'"""),
 'buyable':q(f"""{BASE} SELECT COALESCE(b.buyable_state,'no_snapshot') st,SUM(m-1) extra
   FROM base JOIN forward_cohort c2 ON c2.cohort_id=base.cohort_id
   LEFT JOIN fund_buyable_daily b ON b.fcode=base.fcode AND b.business_date=c2.business_date
   WHERE m>1 GROUP BY 1 ORDER BY 2 DESC"""),
 'obs_only':one(f"SELECT COUNT(*) FROM forward_observation o WHERE {SNAP} AND NOT EXISTS (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)"),
}
out['diff_3959']={
 'matured_stock':cnt['snap_matured'],
 'matured_grid':cnt['snap_grid_matured'],
 'delta':cnt['snap_grid_matured']-cnt['snap_matured'],
 'extra_30d_matured':one(f"{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1 AND horizon_days=30 AND status_asof='matured'"),
 'extra_30d_notready':one(f"{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1 AND horizon_days=30 AND status_asof='not_ready'"),
 'extra_90_180_365':one(f"{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1 AND horizon_days<>30"),
 'matured_by_computed_date':q("SELECT substr(computed_at,1,10) d,COUNT(*) n FROM forward_observation WHERE status='matured' AND horizon_days=30 GROUP BY 1 ORDER BY 1"),
 'new_matured_20261212':q("""SELECT cohort_id,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
   WHERE status='matured' AND horizon_days=30 AND computed_at>='2026-12-12' GROUP BY 1"""),
 'cohort_20261112_30d':q("""SELECT status,COUNT(*) n FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND horizon_days=30 GROUP BY 1"""),
 'cohort_20261113_30d':q("""SELECT status,COUNT(*) n FROM forward_observation WHERE cohort_id='20261113T073226-screen-65c22a' AND horizon_days=30 GROUP BY 1"""),
}
tick('diff')
# ---------- revisions ----------
r={}
r['rows_now']=one("SELECT COUNT(*) FROM forward_observation_revision")
r['rows_snap_cohorts']=one("SELECT COUNT(*) FROM forward_observation_revision WHERE cohort_id IN (SELECT cohort_id FROM forward_cohort WHERE created_at<'2026-12-12T00:00:00+08:00')")
r['distinct_obs']=one("SELECT COUNT(DISTINCT observation_id) FROM forward_observation_revision")
r['reason']=q("SELECT COALESCE(reason,'(null)') reason,COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC")
r['horizon']=q("SELECT horizon_days,COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 1")
r['cohort']=q("SELECT cohort_id,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC")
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
r['revno_vs_ledger_mismatch']=one("""WITH k AS (SELECT cohort_id,fcode,horizon_days,COUNT(*) k FROM forward_observation_revision GROUP BY 1,2,3)
  SELECT COUNT(*) FROM forward_observation o JOIN k ON k.cohort_id=o.cohort_id AND k.fcode=o.fcode AND k.horizon_days=o.horizon_days
  WHERE o.revision_no>0 AND o.revision_no<>k.k""")
r['orphan']=one("""SELECT COUNT(*) FROM forward_observation_revision x WHERE NOT EXISTS (
  SELECT 1 FROM forward_observation o WHERE o.cohort_id=x.cohort_id AND o.fcode=x.fcode AND o.horizon_days=x.horizon_days)""")
r['new_value_mismatch']=one("""SELECT COUNT(*) FROM forward_observation_revision x JOIN forward_observation o
  ON o.cohort_id=x.cohort_id AND o.fcode=x.fcode AND o.horizon_days=x.horizon_days
  WHERE json_extract(x.new_value,'$.status')<>o.status
     OR ABS(COALESCE(json_extract(x.new_value,'$.total_return_pct'),-9e9)-COALESCE(o.total_return_pct,-9e9))>1e-9""")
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
  AND end_date=(SELECT MAX(nav_date) FROM fund_nav_daily) LIMIT 3""")
t['distinct_last_ts']=one("SELECT COUNT(DISTINCT last_computed_at) FROM forward_observation")
out['time_semantics']=t
tick('rev')
# ---------- samples ----------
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
             (r['fcode'],co.get('created_at','')[:10] if False else one("SELECT business_date FROM forward_cohort WHERE cohort_id=?",(r['cohort_id'],)))))
        rev=d(row1("""SELECT revision_no,is_initial,prev_status,new_status,inputs_version,publication_id,computed_at,reason
             FROM forward_observation_revision WHERE cohort_id=? AND fcode=? AND horizon_days=? ORDER BY revision_no DESC LIMIT 1""",
             (r['cohort_id'],r['fcode'],r['horizon_days'])))
        res.append({**r,'cohort':co,'member_rows':mem,'member_mult':len(mem),'lifecycle':lc,'fund':fund,'share_class':sc,
                    'buyable_at_freeze':buy,'latest_revision':rev})
    return res
base="""SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.start_date,o.end_date,o.n_obs,o.max_gap_days,o.start_lag_days,
 o.total_return_pct,o.annual_dec,o.mdd_dec,o.revision_no,o.computed_at,o.last_computed_at FROM forward_observation o WHERE {SNAP} """
S={}
S['matured_5']=enrich(q((base+" AND o.status='matured' ORDER BY o.cohort_id DESC,o.fcode LIMIT 5").replace('{SNAP}',SNAP)))
S['not_ready_5']=enrich(q((base+" AND o.status='not_ready' AND o.horizon_days=90 ORDER BY o.cohort_id DESC,o.fcode LIMIT 3").replace('{SNAP}',SNAP))
  + q((base+" AND o.status='not_ready' AND o.horizon_days=30 ORDER BY o.cohort_id DESC,o.fcode LIMIT 2").replace('{SNAP}',SNAP)))
S['grid_only_5']=enrich(q((base+""" AND (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)>1
 ORDER BY (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode) DESC,o.cohort_id,o.fcode LIMIT 5""").replace('{SNAP}',SNAP)))
S['stock_only_5']=enrich(q((base+""" AND o.status='matured' AND (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)=1
 ORDER BY o.cohort_id,o.fcode LIMIT 5""").replace('{SNAP}',SNAP)))
S['note']='stock-only set difference = 0 rows; the 5 rows above are mult=1 controls (present once in both calibers)'
out['sample_rows']=S
tick('samples')
print(json.dumps(out,ensure_ascii=False,indent=1,default=str))
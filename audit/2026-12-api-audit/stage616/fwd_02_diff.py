
import sqlite3, json, sys, time
DB='file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(DB,uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
NEW='20261212T130215-screen-5606b7'
t0=time.time()
def tick(k): print(f"[t {time.time()-t0:6.2f}s] {k}", file=sys.stderr); sys.stderr.flush()

BASE=f"""
WITH mm AS (SELECT cohort_id,fcode,COUNT(*) m FROM forward_member GROUP BY 1,2),
rev AS (SELECT cohort_id,fcode,horizon_days,prev_status,prev_value FROM forward_observation_revision WHERE prev_status IS NOT NULL),
base AS (
  SELECT o.cohort_id,o.fcode,o.horizon_days,o.status,o.reason_code,o.computed_at,o.revision_no,mm.m,
         CASE WHEN o.computed_at>='2026-12-12' AND rev.prev_status IS NOT NULL THEN rev.prev_status ELSE o.status END AS status_asof,
         CASE WHEN o.computed_at>='2026-12-12' AND rev.prev_value IS NOT NULL
              THEN COALESCE(json_extract(rev.prev_value,'$.reason_code'),o.reason_code) ELSE o.reason_code END AS reason_asof
  FROM forward_observation o
  JOIN mm ON mm.cohort_id=o.cohort_id AND mm.fcode=o.fcode
  LEFT JOIN rev ON rev.cohort_id=o.cohort_id AND rev.fcode=o.fcode AND rev.horizon_days=o.horizon_days
  WHERE o.cohort_id<>'{NEW}'
)"""
out={}
out['snapshot']={'excluded_cohort':NEW,
  'stock':one(f"SELECT COUNT(*) FROM forward_observation WHERE cohort_id<>?",(NEW,)),
  'grid':one(f"{BASE} SELECT COUNT(*) FROM base"),
  'distinct_fcodes':one("SELECT COUNT(DISTINCT fcode) FROM forward_observation WHERE cohort_id<>?",(NEW,))}
out['snapshot']['extra_total']=one(f"{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1")
out['snapshot']['dup_pairs']=one(f"{BASE} SELECT COUNT(*) FROM (SELECT cohort_id,fcode FROM base WHERE m>1 GROUP BY 1,2)")
out['snapshot']['member_rows']=one("SELECT COUNT(*) FROM forward_member WHERE cohort_id<>?",(NEW,))
out['snapshot']['member_pairs']=one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member WHERE cohort_id<>?)",(NEW,))
tick('base')
out['by_horizon_status_reason_asof']=q(f"""{BASE}
 SELECT horizon_days,status_asof status,COALESCE(reason_asof,'(none)') reason_code,SUM(m-1) extra,COUNT(*) rows_with_mult
 FROM base WHERE m>1 GROUP BY 1,2,3 ORDER BY 1,2,3""")
out['by_horizon_status_reason_now']=q(f"""{BASE}
 SELECT horizon_days,status,COALESCE(reason_code,'(none)') reason_code,SUM(m-1) extra,COUNT(*) rows_with_mult
 FROM base WHERE m>1 GROUP BY 1,2,3 ORDER BY 1,2,3""")
out['by_cohort']=q(f"""{BASE}
 SELECT cohort_id,SUM(m-1) extra,SUM(CASE WHEN m>1 THEN 1 ELSE 0 END) dup_rows,
        COUNT(*) rows_total, SUM(CASE WHEN status_asof='matured' THEN 1 ELSE 0 END) matured_asof_rows,
        SUM(CASE WHEN m>1 AND status_asof='matured' THEN m-1 ELSE 0 END) matured_extra
 FROM base GROUP BY 1 ORDER BY 2 DESC""")
out['mult_dist_30d']=q(f"""{BASE}
 SELECT m mult,COUNT(*) rows,SUM(m-1) extra FROM base WHERE horizon_days=30 AND m>1 GROUP BY 1 ORDER BY 1""")
out['mult_dist_all']=q(f"""{BASE}
 SELECT m mult,COUNT(*) rows,SUM(m-1) extra FROM base WHERE m>1 GROUP BY 1 ORDER BY 1""")
tick('dims')
out['role_rows']=q("SELECT role,COUNT(*) n,COUNT(DISTINCT cohort_id||'|'||fcode) pairs FROM forward_member GROUP BY 1")
out['role_extra_attrib']=q(f"""
 WITH d AS (SELECT cohort_id,fcode,COUNT(*) mult FROM forward_member WHERE cohort_id<>? GROUP BY 1,2 HAVING COUNT(*)>1)
 SELECT fm.role,COUNT(*) member_rows,SUM(d.mult-1) extra_attrib
 FROM d JOIN forward_member fm ON fm.cohort_id=d.cohort_id AND fm.fcode=d.fcode GROUP BY 1""",(NEW,))
out['dup_fcode_distinct']=one(f"""{BASE} SELECT COUNT(DISTINCT fcode) FROM base WHERE m>1""")
out['dup_fcode_examples']=q(f"""{BASE} SELECT cohort_id,fcode,MAX(m) m FROM base WHERE m>1 GROUP BY 1,2 ORDER BY m DESC LIMIT 8""")
tick('roles')
# share-class duplication among formal members of the same cohort
out['share_class_dup']=q("""
 WITH f AS (SELECT DISTINCT fm.cohort_id, fm.fcode FROM forward_member fm WHERE fm.role='formal'),
      g AS (SELECT f.cohort_id, sc.family_id, COUNT(DISTINCT f.fcode) nf, GROUP_CONCAT(DISTINCT f.fcode) fcodes
            FROM f JOIN fund_share_class sc ON sc.fcode=f.fcode WHERE sc.family_id IS NOT NULL GROUP BY 1,2)
 SELECT cohort_id,family_id,nf,fcodes FROM g WHERE nf>1 ORDER BY nf DESC LIMIT 10""")
out['share_class_dup_totals']=one("""
 WITH f AS (SELECT DISTINCT fm.cohort_id, fm.fcode FROM forward_member fm WHERE fm.role='formal'),
      g AS (SELECT f.cohort_id, sc.family_id, COUNT(DISTINCT f.fcode) nf
            FROM f JOIN fund_share_class sc ON sc.fcode=f.fcode WHERE sc.family_id IS NOT NULL GROUP BY 1,2)
 SELECT COUNT(*) FROM g WHERE nf>1""")
tick('share')
# executability of extra rows
out['extra_lifecycle']=q(f"""{BASE}
 SELECT COALESCE(s.lifecycle_state,'(no_state)') st,SUM(m-1) extra,COUNT(DISTINCT base.fcode) fcodes
 FROM base LEFT JOIN fund_lifecycle_state s ON s.fcode=base.fcode
 WHERE m>1 GROUP BY 1 ORDER BY 2 DESC""")
out['extra_lifecycle_terminated']=q(f"""{BASE}
 SELECT DISTINCT base.fcode FROM base LEFT JOIN fund_lifecycle_state s ON s.fcode=base.fcode
 WHERE m>1 AND s.lifecycle_state='TERMINATED'""")
out['extra_buyable']=q(f"""{BASE}
 SELECT COALESCE(b.buyable_state,'no_snapshot') st,SUM(m-1) extra
 FROM base JOIN forward_cohort c2 ON c2.cohort_id=base.cohort_id
 LEFT JOIN fund_buyable_daily b ON b.fcode=base.fcode AND b.business_date=c2.business_date
 WHERE m>1 GROUP BY 1 ORDER BY 2 DESC""")
out['extra_fund_status']=q(f"""{BASE}
 SELECT COALESCE(f.fund_status,'(none)') fs,SUM(m-1) extra FROM base LEFT JOIN fund f ON f.fcode=base.fcode
 WHERE m>1 GROUP BY 1 ORDER BY 2 DESC""")
tick('exec')
# obs-only rows
out['obs_only']=one("""SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id<>? AND NOT EXISTS
 (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode)""",(NEW,))
# 3959 detail
d={}
d['matured_30d_stock_asof']=one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND horizon_days=30 AND computed_at<'2026-12-12'")
d['matured_30d_grid_asof']=one("""SELECT COUNT(*) FROM forward_observation o JOIN forward_member m
 ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured' AND o.horizon_days=30 AND o.computed_at<'2026-12-12'""")
d['delta']=d['matured_30d_grid_asof']-d['matured_30d_stock_asof']
d['extra_30d_matured_asof']=one(f"""{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1 AND horizon_days=30 AND status_asof='matured'""")
d['extra_30d_notready_asof']=one(f"""{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1 AND horizon_days=30 AND status_asof='not_ready'""")
d['extra_other_horizons']=one(f"""{BASE} SELECT COALESCE(SUM(m-1),0) FROM base WHERE m>1 AND horizon_days<>30""")
d['matured_now_by_cohort']=q("""SELECT cohort_id,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
 WHERE status='matured' AND horizon_days=30 GROUP BY 1 ORDER BY 1""")
d['matured_by_date']=q("""SELECT substr(computed_at,1,10) d,COUNT(*) n FROM forward_observation
 WHERE status='matured' AND horizon_days=30 GROUP BY 1 ORDER BY 1""")
d['new_matured_after_cut']=q("""SELECT cohort_id,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
 WHERE status='matured' AND horizon_days=30 AND computed_at>='2026-12-12' GROUP BY 1""")
d['cohort_20261112']=q("""SELECT status,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
 WHERE cohort_id='20261112T073236-screen-34e360' AND horizon_days=30 GROUP BY 1""")
d['cohort_20261113']=q("""SELECT status,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation
 WHERE cohort_id='20261113T073226-screen-65c22a' AND horizon_days=30 GROUP BY 1""")
d['cohort_20261113_prev_reason']=q("""SELECT COALESCE(json_extract(prev_value,'$.reason_code'),'(null)') rc,COUNT(*) n
 FROM forward_observation_revision WHERE cohort_id='20261113T073226-screen-65c22a' GROUP BY 1""")
out['diff_3959']=d
tick('done')
print(json.dumps(out,ensure_ascii=False,indent=1,default=str))

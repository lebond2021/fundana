
import sqlite3, json
from datetime import datetime, timedelta
DB='file:/app/var/db/fundana.db?mode=ro'
c=sqlite3.connect(DB,uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
today_cn=(datetime.utcnow()+timedelta(hours=8)).date().isoformat()
CUT='2026-12-12'
out={'generated_at':one("SELECT datetime('now','localtime')"),'today_cn':today_cn,
     'sqlite_now_local':one("SELECT datetime('now','localtime')"),'asof_cut':CUT}

# ---------- 1. per-cohort reconciliation ----------
out['per_cohort']=q("""
SELECT c.cohort_id, c.business_date, c.created_at, COALESCE(c.is_revision,0) is_rev,
  (SELECT COUNT(*) FROM forward_member m WHERE m.cohort_id=c.cohort_id) member_rows,
  (SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member m WHERE m.cohort_id=c.cohort_id)) member_pairs,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id) obs_rows,
  (SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.cohort_id=c.cohort_id) join_rows,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id AND o.status='matured') matured_stock,
  (SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.cohort_id=c.cohort_id AND o.status='matured') matured_join,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id AND o.status='matured' AND EXISTS (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')) matured_formal_stock,
  (SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.cohort_id=c.cohort_id AND o.status='matured' AND m.role='formal') matured_formal_join
FROM forward_cohort c ORDER BY c.created_at""")
for r in out['per_cohort']:
    r['extra']=r['join_rows']-r['obs_rows']

# ---------- 2. reproduce 201192 / 224620 / 23428 ----------
def repro(where, params=()):
    obs=one("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE "+where, params)
    join=one("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE "+where, params)
    return {'obs':obs,'join':join,'delta':join-obs,
            'cohorts':one("SELECT COUNT(*) FROM forward_cohort c WHERE "+where, params)}
out['reproduced_numbers']={
 'asof_snapshot_24cohorts': repro("c.created_at < ?", (CUT,)),
 'current_all_26cohorts': repro("1=1"),
 'asof_by_computed_at': {
   'obs':one("SELECT COUNT(*) FROM forward_observation WHERE computed_at<?",(CUT,)),
   'join':one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.computed_at<?",(CUT,)),
   'note':'computed_at 边界会随每日重算漂移，2026-12-12 之后重算过的行全部落到边界外，所以这个口径已不能复现 201192'},
 'new_cohorts_since_cut': q("SELECT cohort_id, business_date, created_at, (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id) obs_rows FROM forward_cohort c WHERE created_at>=? ORDER BY created_at",(CUT,)),
}
out['reproduced_numbers']['delta_explained_by_new_cohorts'] = (
    out['reproduced_numbers']['current_all_26cohorts']['obs'] - out['reproduced_numbers']['asof_snapshot_24cohorts']['obs'])

# ---------- 3. maturity definitions ----------
A_WHERE = """o.status='matured'
   AND date(substr(c.business_date,1,10), '+' || o.horizon_days || ' days') <= date(?)
   AND COALESCE(o.n_obs,0) > 0
   AND EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date > substr(c.business_date,1,10))"""
A_SQL = """SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE """ + A_WHERE
B_SQL = """SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE """ + A_WHERE + " AND COALESCE(c.is_revision,0)=0"
mat = {}
mat['A']={'sql':A_SQL,'value':one(A_SQL,(today_cn,)),
          'by_horizon':q("SELECT o.horizon_days, COUNT(*) n FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE "+A_WHERE+" GROUP BY 1 ORDER BY 1",(today_cn,)),
          'by_role':q("""SELECT m.role, COUNT(*) n FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id
              JOIN (SELECT DISTINCT cohort_id,fcode,role FROM forward_member) m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
              WHERE """+A_WHERE+" GROUP BY 1 ORDER BY 2 DESC",(today_cn,))}
mat['B']={'sql':B_SQL,'value':one(B_SQL,(today_cn,)),
          'by_horizon':q("SELECT o.horizon_days, COUNT(*) n FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE "+A_WHERE+" AND COALESCE(c.is_revision,0)=0 GROUP BY 1 ORDER BY 1",(today_cn,)),
          'by_role':q("""SELECT m.role, COUNT(*) n FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id
              JOIN (SELECT DISTINCT cohort_id,fcode,role FROM forward_member) m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
              WHERE """+A_WHERE+" AND COALESCE(c.is_revision,0)=0 GROUP BY 1 ORDER BY 2 DESC",(today_cn,))}
mat['delta_A_minus_B']=mat['A']['value']-mat['B']['value']
mat['revision_cohorts']=q("SELECT cohort_id, business_date, created_at, revision_of, (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c.cohort_id AND o.status='matured') matured FROM forward_cohort c WHERE COALESCE(is_revision,0)=1")
# 其他口径（用于对照）
mat['other_calibers']={
 'raw_matured_rows': one("SELECT COUNT(*) FROM forward_observation WHERE status='matured'"),
 'raw_matured_formal_stock': one("""SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND EXISTS
     (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')"""),
 'raw_matured_formal_join': one("""SELECT COUNT(*) FROM forward_observation o JOIN forward_member m
     ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured' AND m.role='formal'"""),
 'summary_caliber_matured_formal': None,
 'matured_30d_rows': one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND horizon_days=30"),
 'matured_30d_formal_stock': one("""SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND o.horizon_days=30
     AND EXISTS (SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')"""),
 'matured_30d_formal_join': one("""SELECT COUNT(*) FROM forward_observation o JOIN forward_member m
     ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.status='matured' AND o.horizon_days=30 AND m.role='formal'"""),
}
# summary() 的分子：JOIN 后按 role=formal & matured & return 非空 计数（= fanout 放大后的值）
mat['other_calibers']['summary_caliber_matured_formal']=one("""
  SELECT COUNT(*) FROM forward_observation o JOIN forward_member m
    ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
  JOIN forward_cohort c ON c.cohort_id=o.cohort_id
  WHERE m.role='formal' AND o.status='matured' AND o.total_return_pct IS NOT NULL
    AND COALESCE(c.is_revision,0)=0""")
mat['other_calibers']['summary_caliber_matured_formal_include_rev']=one("""
  SELECT COUNT(*) FROM forward_observation o JOIN forward_member m
    ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode
  WHERE m.role='formal' AND o.status='matured' AND o.total_return_pct IS NOT NULL""")
out['maturity_definitions']=mat
print(json.dumps(out,ensure_ascii=False,indent=1,default=str))

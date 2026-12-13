
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
base="""FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id
 WHERE o.n_obs>0 AND date(c.business_date,'+'||o.horizon_days||' days')<=date('2026-12-13')
   AND o.end_date>substr(c.business_date,1,10)"""
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
out={
 'A2_no_status_no_return': one("SELECT COUNT(*) "+base),
 'A_with_return': one("SELECT COUNT(*) "+base+" AND o.status='matured'"),
 'gap_by_status_reason': q("SELECT o.status,o.reason_code,COUNT(*) n "+base+" AND o.status<>'matured' GROUP BY 1,2 ORDER BY 3 DESC"),
 'gap_by_cohort': q("SELECT o.cohort_id,o.horizon_days,COUNT(*) n "+base+" AND o.status<>'matured' GROUP BY 1,2 ORDER BY 3 DESC LIMIT 8"),
 'bd_range': q("SELECT MIN(business_date) mn,MAX(business_date) mx FROM forward_cohort"),
 'bd_newest': q("SELECT cohort_id,business_date,created_at FROM forward_cohort ORDER BY created_at DESC LIMIT 4"),
 'bd_oldest': q("SELECT cohort_id,business_date,created_at FROM forward_cohort ORDER BY created_at ASC LIMIT 3"),
}
print(json.dumps(out,ensure_ascii=False,indent=1))


import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
out={
 'stock_revised_nonrevision': one("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE c.is_revision=0 AND o.revision_no>0"),
 'stock_revised_all': one("SELECT COUNT(*) FROM forward_observation WHERE revision_no>0"),
 'join_revised_nonrevision': one("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE c.is_revision=0 AND o.revision_no>0"),
 'stock_formal_matured_nonrevision': one("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE c.is_revision=0 AND m.role='formal' AND o.status='matured' AND o.total_return_pct IS NOT NULL"),
 'cohorts_total': one("SELECT COUNT(*) FROM forward_cohort"),
 'cohorts_nonrevision': one("SELECT COUNT(*) FROM forward_cohort WHERE is_revision=0"),
 'obs_rows': one("SELECT COUNT(*) FROM forward_observation"),
 'obs_nonrevision': one("SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id WHERE c.is_revision=0"),
 'member_rows': one("SELECT COUNT(*) FROM forward_member"),
 'member_pairs': one("SELECT COUNT(*) FROM (SELECT 1 FROM forward_member GROUP BY cohort_id,fcode)"),
 'formal_pairs_dup': one("SELECT COUNT(*) FROM (SELECT cohort_id,fcode FROM forward_member WHERE role='formal' GROUP BY 1,2 HAVING COUNT(*)>1)"),
 'rev_rows': one("SELECT COUNT(*) FROM forward_observation_revision"),
 'rev_distinct_obs': one("SELECT COUNT(DISTINCT observation_id) FROM forward_observation_revision"),
 'max_mult': one("SELECT MAX(k) FROM (SELECT COUNT(*) k FROM forward_member GROUP BY cohort_id,fcode)"),
 'dup_codes': one("SELECT COUNT(DISTINCT fcode) FROM (SELECT cohort_id,fcode FROM forward_member GROUP BY 1,2 HAVING COUNT(*)>1)"),
}
print(json.dumps(out,ensure_ascii=False,indent=1))

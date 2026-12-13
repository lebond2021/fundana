
import sqlite3, json, statistics
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
OID="cohort_id||'|'||fcode||'|'||horizon_days"
out={}
out['matured_recomputed_unchanged']={
 'count': one("SELECT COUNT(*) FROM forward_observation WHERE status='matured' AND last_computed_at>computed_at"),
 'samples': q("SELECT "+OID+" oid,fcode,horizon_days,n_obs,end_date,total_return_pct,computed_at,last_computed_at FROM forward_observation WHERE status='matured' AND last_computed_at>computed_at ORDER BY last_computed_at DESC LIMIT 6"),
}
out['notready_drift']={
 'count': one("SELECT COUNT(*) FROM forward_observation WHERE status='not_ready' AND last_computed_at>computed_at"),
 'end_date_advanced_after_computed': one("SELECT COUNT(*) FROM forward_observation WHERE status='not_ready' AND last_computed_at>computed_at AND end_date IS NOT NULL AND end_date>substr(computed_at,1,10)"),
 'samples': q("SELECT "+OID+" oid,fcode,horizon_days,n_obs,end_date,reason_code,computed_at,last_computed_at FROM forward_observation WHERE status='not_ready' AND last_computed_at>computed_at AND end_date IS NOT NULL AND end_date>substr(computed_at,1,10) ORDER BY (julianday(end_date)-julianday(substr(computed_at,1,10))) DESC LIMIT 6"),
 'max_drift_days': one("SELECT MAX(julianday(end_date)-julianday(substr(computed_at,1,10))) FROM forward_observation WHERE end_date IS NOT NULL"),
 'by_cohort': q("SELECT cohort_id,COUNT(*) n,MIN(end_date) mn_end,MAX(end_date) mx_end,MIN(substr(computed_at,1,10)) mn_ct FROM forward_observation WHERE status='not_ready' AND last_computed_at>computed_at AND end_date>substr(computed_at,1,10) GROUP BY 1 ORDER BY 2 DESC LIMIT 8"),
}
out['matured_value_changed']={
 'count': one("SELECT COUNT(*) FROM forward_observation_revision WHERE prev_status='matured' AND new_status='matured'"),
 'return_delta': q("""SELECT MIN(new_return_pct-prev_return_pct) mn, MAX(new_return_pct-prev_return_pct) mx,
    AVG(ABS(new_return_pct-prev_return_pct)) avg_abs, COUNT(*) n FROM forward_observation_revision
    WHERE prev_status='matured' AND new_status='matured' AND prev_return_pct IS NOT NULL AND new_return_pct IS NOT NULL"""),
 'samples': q("""SELECT observation_id,fcode,horizon_days,prev_return_pct,new_return_pct,prev_value,new_value,computed_at,reason
    FROM forward_observation_revision WHERE prev_status='matured' AND new_status='matured'
    ORDER BY ABS(new_return_pct-prev_return_pct) DESC LIMIT 5"""),
 'identical_return_count': one("""SELECT COUNT(*) FROM forward_observation_revision WHERE prev_status='matured' AND new_status='matured'
    AND prev_return_pct IS NOT NULL AND new_return_pct IS NOT NULL AND ABS(prev_return_pct-new_return_pct)<1e-9"""),
}
# 同一 observation 的 revision 条数分布（是否有重复 evaluate 痕迹）
out['rev_per_obs']={'max':one("SELECT MAX(k) FROM (SELECT COUNT(*) k FROM forward_observation_revision GROUP BY observation_id)"),
 'dist':q("SELECT k,COUNT(*) n FROM (SELECT COUNT(*) k FROM forward_observation_revision GROUP BY observation_id) GROUP BY 1 ORDER BY 1")}
out['revision_stamp_per_cohort']=q("""SELECT cohort_id,reason,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx,COUNT(DISTINCT computed_at) stamps
   FROM forward_observation_revision GROUP BY 1,2 ORDER BY 1,2""")
print(json.dumps(out,ensure_ascii=False,indent=1,default=str))

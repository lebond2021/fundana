
import sqlite3, json
from datetime import datetime, timedelta
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
q=lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one=lambda s,p=(): c.execute(s,p).fetchone()[0]
today=(datetime.now()+timedelta(hours=8)).date().isoformat()
OID="o.cohort_id||'|'||o.fcode||'|'||o.horizon_days"
out={'today_cn':today,'db_now':one("SELECT datetime('now','localtime')")}

out['ledger_sample']=q("SELECT revision_id,observation_id,cohort_id,fcode,horizon_days,revision_no,is_initial,prev_status,new_status,prev_value,new_value,prev_return_pct,new_return_pct,inputs_version,computed_at,reason,publication_id,same_day_revision_of FROM forward_observation_revision ORDER BY computed_at DESC LIMIT 3")
out['rev_ddl']=one("SELECT sql FROM sqlite_master WHERE name='forward_observation_revision'")
out['obs_ddl']=one("SELECT sql FROM sqlite_master WHERE name='forward_observation'")
out['obs_has_observation_id_col']=any(r['name']=='observation_id' for r in c.execute("PRAGMA table_info(forward_observation)"))

A1="""SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id
 WHERE o.status='matured' AND date(substr(c.business_date,1,10),'+'||o.horizon_days||' days')<=date(?)
   AND COALESCE(o.n_obs,0)>0 AND EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date>substr(c.business_date,1,10))"""
A2="""SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id
 WHERE date(substr(c.business_date,1,10),'+'||o.horizon_days||' days')<=date(?)
   AND COALESCE(o.n_obs,0)>0 AND EXISTS(SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date>substr(c.business_date,1,10))"""
a1=one(A1,(today,)); a2=one(A2,(today,))
out['maturity']={'A1_status_matured':a1,'A2_task_literal_no_status_filter':a2,'gap_rows':a2-a1,
 'gap_by_cohort_horizon': q("""SELECT o.cohort_id,c.business_date,o.horizon_days,o.status,o.reason_code,COUNT(*) n
   FROM forward_observation o JOIN forward_cohort c ON c.cohort_id=o.cohort_id
   WHERE date(substr(c.business_date,1,10),'+'||o.horizon_days||' days')<=date(?) AND COALESCE(o.n_obs,0)>0
     AND o.status<>'matured' GROUP BY 1,2,3,4,5 ORDER BY 6 DESC""",(today,)),
 'max_nav_date': one("SELECT MAX(nav_date) FROM fund_nav_daily"),
 'B_strict_formal_nonrev': one(A1+" AND COALESCE(c.is_revision,0)=0 AND EXISTS(SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')",(today,)),
 'A1_formal': one(A1+" AND EXISTS(SELECT 1 FROM forward_member m WHERE m.cohort_id=o.cohort_id AND m.fcode=o.fcode AND m.role='formal')",(today,)),
}

out['time_semantics']={
 'stamp_inventory': q("SELECT computed_at,last_computed_at,COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY n DESC LIMIT 15"),
 'distinct': {'computed_at': one("SELECT COUNT(DISTINCT computed_at) FROM forward_observation"),
              'last_computed_at': one("SELECT COUNT(DISTINCT last_computed_at) FROM forward_observation")},
}
out['time_semantics']['drift_recomputed_no_stamp']={
 'count': one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at>computed_at"),
 'by_status': q("SELECT status,COUNT(*) n FROM forward_observation WHERE last_computed_at>computed_at GROUP BY 1"),
 'samples': q("SELECT "+OID+" AS observation_id,cohort_id,fcode,horizon_days,status,reason_code,n_obs,end_date,start_date,computed_at,last_computed_at,total_return_pct,revision_no FROM forward_observation o WHERE last_computed_at>computed_at ORDER BY last_computed_at DESC,n_obs DESC LIMIT 10"),
}
out['time_semantics']['drift_ledger_vs_current']={
 'note':'revision.new_value = 首次写入时 judgment JSON；与当前 observation 对比量化 n_obs/end_date 漂移而 computed_at 不变',
 'drift_count': one("""SELECT COUNT(*) FROM forward_observation_revision r JOIN forward_observation o
    ON o.cohort_id=r.cohort_id AND o.fcode=r.fcode AND o.horizon_days=r.horizon_days
    WHERE r.is_initial=1 AND o.last_computed_at>o.computed_at"""),
 'samples': q("""SELECT r.observation_id,r.new_value,o.n_obs cur_n_obs,o.end_date cur_end,o.status cur_status,
    o.computed_at,o.last_computed_at,o.revision_no
    FROM forward_observation_revision r JOIN forward_observation o
      ON o.cohort_id=r.cohort_id AND o.fcode=r.fcode AND o.horizon_days=r.horizon_days
    WHERE r.is_initial=1 AND o.last_computed_at>o.computed_at ORDER BY o.last_computed_at DESC LIMIT 10"""),
}
out['time_semantics']['stamp_changed_value_same']={
 'count': one("""SELECT COUNT(*) FROM forward_observation_revision
   WHERE prev_status='matured' AND new_status='matured' AND prev_return_pct IS NOT NULL AND new_return_pct IS NOT NULL
     AND ABS(prev_return_pct-new_return_pct)<1e-9"""),
 'samples': q("""SELECT revision_id,observation_id,fcode,horizon_days,prev_status,new_status,prev_return_pct,new_return_pct,
   prev_value,new_value,computed_at,reason FROM forward_observation_revision
   WHERE prev_status='matured' AND new_status='matured' AND prev_return_pct IS NOT NULL AND new_return_pct IS NOT NULL
     AND ABS(prev_return_pct-new_return_pct)<1e-9 ORDER BY computed_at DESC LIMIT 10"""),
 'all_transitions': q("SELECT prev_status,new_status,COUNT(*) n FROM forward_observation_revision GROUP BY 1,2 ORDER BY 3 DESC"),
}
out['repeat_evaluate']={
 'revision_rows': one("SELECT COUNT(*) FROM forward_observation_revision"),
 'same_obs_multi_rev': one("SELECT COUNT(*) FROM (SELECT observation_id FROM forward_observation_revision GROUP BY 1 HAVING COUNT(*)>1)"),
 'same_obs_same_day_multi_rev': one("SELECT COUNT(*) FROM (SELECT observation_id,substr(computed_at,1,10) d FROM forward_observation_revision GROUP BY 1,2 HAVING COUNT(*)>1)"),
 'per_cohort_touch': q("""SELECT cohort_id,COUNT(*) rows_total,
    SUM(CASE WHEN last_computed_at>computed_at THEN 1 ELSE 0 END) touched_no_change,
    MIN(computed_at) min_computed,MAX(last_computed_at) max_last_computed,
    (SELECT COUNT(*) FROM forward_observation_revision r WHERE r.cohort_id=o.cohort_id) rev_rows,
    (SELECT GROUP_CONCAT(DISTINCT r.reason) FROM forward_observation_revision r WHERE r.cohort_id=o.cohort_id) reason_list,
    (SELECT COUNT(DISTINCT r.computed_at) FROM forward_observation_revision r WHERE r.cohort_id=o.cohort_id) rev_stamps
   FROM forward_observation o GROUP BY cohort_id ORDER BY max_last_computed DESC"""),
}
out['revised_fanout']={
 'stock': one("SELECT COUNT(*) FROM forward_observation WHERE revision_no>0"),
 'join': one("""SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode WHERE o.revision_no>0"""),
 'status_counts_stock': q("SELECT status,COUNT(*) n FROM forward_observation GROUP BY 1 ORDER BY 2 DESC"),
 'status_counts_join': q("""SELECT o.status,COUNT(*) n FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode GROUP BY 1 ORDER BY 2 DESC"""),
 'total_stock': one("SELECT COUNT(*) FROM forward_observation"),
 'total_join': one("""SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode"""),
}
out['provenance']={
 'rev_has_hash_cols': {k: any(r['name']==k for r in c.execute("PRAGMA table_info(forward_observation_revision)")) for k in ('formula_contract','config_hash','input_hash','nav_as_of','formula_version')},
 'obs_has_input_cols': {k: any(r['name']==k for r in c.execute("PRAGMA table_info(forward_observation)")) for k in ('input_hash','formula_contract','config_hash','nav_as_of','nav_max_date')},
 'cohort_has_formula_contract': any(r['name']=='formula_contract' for r in c.execute("PRAGMA table_info(forward_cohort)")),
 'cohort_freeze_json_keys': q("SELECT cohort_id,formula_contract,freeze_json FROM forward_cohort ORDER BY created_at DESC LIMIT 3"),
 'inputs_version_dist': q("SELECT inputs_version,reason,COUNT(*) n,MIN(computed_at) mn,MAX(computed_at) mx FROM forward_observation_revision GROUP BY 1,2 ORDER BY 3 DESC"),
}
print(json.dumps(out,ensure_ascii=False,indent=1,default=str))

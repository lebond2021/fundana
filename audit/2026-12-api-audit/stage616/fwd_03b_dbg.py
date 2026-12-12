
import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); c.row_factory=sqlite3.Row
one=lambda s,p=(): c.execute(s,p).fetchone()
rows=c.execute("""SELECT cohort_id,fcode,horizon_days,status FROM forward_observation WHERE cohort_id<>?
 AND status='matured' ORDER BY cohort_id DESC,fcode LIMIT 5""",('20261212T130215-screen-5606b7',)).fetchall()
print([dict(r) for r in rows])
for r in rows:
    print(r['cohort_id'], one("SELECT COUNT(*) FROM forward_cohort WHERE cohort_id=?",(r['cohort_id'],))[0])
print(one("SELECT publication_id,formula_contract,strategy_version,source,created_at,json_extract(freeze_json,'$.config_hash'),json_extract(freeze_json,'$.code_version'),json_extract(freeze_json,'$.risk_free_rate') FROM forward_cohort WHERE cohort_id=?",(rows[0]['cohort_id'],)))

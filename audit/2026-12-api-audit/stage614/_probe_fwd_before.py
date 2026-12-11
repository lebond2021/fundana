import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
def one(sql):
    return conn.execute(sql).fetchone()[0]
print(json.dumps({
 "revision_rows": one("SELECT COUNT(*) FROM forward_observation_revision"),
 "obs_rows": one("SELECT COUNT(*) FROM forward_observation"),
 "obs_revno_gt1": one("SELECT COUNT(*) FROM forward_observation WHERE COALESCE(revision_no,0)>1"),
 "last_computed_notnull": one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at IS NOT NULL"),
 "cohorts": one("SELECT COUNT(*) FROM forward_cohort"),
 "cohort_revision": one("SELECT COUNT(*) FROM forward_cohort WHERE COALESCE(is_revision,0)=1"),
}, ensure_ascii=False))

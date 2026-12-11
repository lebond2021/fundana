import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def one(sql, p=()):
    return conn.execute(sql, p).fetchone()[0]
out = {
 "revision_rows": one("SELECT COUNT(*) FROM forward_observation_revision"),
 "initial_rows": one("SELECT COUNT(*) FROM forward_observation_revision WHERE is_initial=1"),
 "changed_rows": one("SELECT COUNT(*) FROM forward_observation_revision WHERE is_initial=0"),
 "same_day_chained": one("SELECT COUNT(*) FROM forward_observation_revision WHERE same_day_revision_of IS NOT NULL"),
 "obs_revno_gt1": one("SELECT COUNT(*) FROM forward_observation WHERE COALESCE(revision_no,0)>1"),
 "obs_revno_eq1": one("SELECT COUNT(*) FROM forward_observation WHERE COALESCE(revision_no,0)=1"),
 "last_computed_notnull": one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at IS NOT NULL"),
 "by_reason": [dict(r) for r in conn.execute("SELECT reason, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY n DESC")],
 "by_transition": [dict(r) for r in conn.execute("SELECT prev_status, new_status, COUNT(*) n FROM forward_observation_revision GROUP BY 1,2 ORDER BY n DESC LIMIT 8")],
 "samples": [dict(r) for r in conn.execute(
   "SELECT observation_id, revision_no, is_initial, prev_status, new_status, prev_return_pct,"
   " new_return_pct, inputs_version, computed_at, reason, publication_id, same_day_revision_of"
   " FROM forward_observation_revision ORDER BY rowid DESC LIMIT 5")],
}
print(json.dumps(out, ensure_ascii=False, default=str))


import sqlite3, json

DB = 'file:/app/var/db/fundana.db?mode=ro'
c = sqlite3.connect(DB, uri=True)
c.row_factory = sqlite3.Row
q = lambda s,p=(): [dict(r) for r in c.execute(s,p).fetchall()]
one = lambda s,p=(): c.execute(s,p).fetchone()[0]

out = {"generated_at": one("SELECT datetime('now','localtime')"), "db": DB}

tabs = [r["name"] for r in q("SELECT name FROM sqlite_master WHERE type='table' AND (name LIKE '%forward%' OR name LIKE '%revision%') ORDER BY name")]
out["forward_tables"] = tabs
out["all_table_count"] = one("SELECT COUNT(*) FROM sqlite_master WHERE type='table'")
out["schema_version"] = one("SELECT MAX(version) FROM schema_migration")

tinfo = {}
for t in tabs:
    cols = q(f"PRAGMA table_info({t})")
    idx = q(f"PRAGMA index_list({t})")
    idx_detail = []
    for i in idx:
        idx_detail.append({"name": i["name"], "unique": i["unique"], "origin": i["origin"],
                           "cols": [x["name"] for x in q(f"PRAGMA index_info({i['name']})")]})
    ddl = one("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (t,))
    tinfo[t] = {
        "rows": one(f"SELECT COUNT(*) FROM {t}"),
        "columns": [{"name": x["name"], "type": x["type"], "notnull": x["notnull"], "pk": x["pk"], "dflt": x["dflt_value"]} for x in cols],
        "pk_cols": [x["name"] for x in cols if x["pk"]],
        "indexes": idx_detail,
        "time_cols": [x["name"] for x in cols if any(k in x["name"].lower() for k in ("_at","date","time"))],
        "ddl": ddl,
    }
out["tables"] = tinfo

# expected-but-absent
out["absent_expected"] = {n: (n not in tabs) for n in ["forward_summary","forward_observation","forward_member","forward_cohort","forward_observation_revision","forward_revision"]}

# status/horizon grid
out["obs_status_by_horizon"] = q("SELECT horizon_days, status, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 1,2")
out["obs_reason_by_horizon"] = q("SELECT horizon_days, COALESCE(reason_code,'(null)') reason_code, status, COUNT(*) n FROM forward_observation GROUP BY 1,2,3 ORDER BY 1,2")
out["obs_total"] = one("SELECT COUNT(*) FROM forward_observation")
out["obs_distinct_pk"] = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode,horizon_days FROM forward_observation)")
out["member_total"] = one("SELECT COUNT(*) FROM forward_member")
out["member_distinct_pairs"] = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)")
out["member_dup_pairs"] = one("SELECT COUNT(*) FROM (SELECT cohort_id,fcode,COUNT(*) n FROM forward_member GROUP BY 1,2 HAVING n>1)")
out["member_dup_extra"] = one("SELECT COALESCE(SUM(n-1),0) FROM (SELECT cohort_id,fcode,COUNT(*) n FROM forward_member GROUP BY 1,2 HAVING n>1)")
out["member_roles"] = q("SELECT role, COUNT(*) n, COUNT(DISTINCT cohort_id||'|'||fcode) pairs FROM forward_member GROUP BY 1")
out["grid_join"] = one("SELECT COUNT(*) FROM forward_observation o JOIN forward_member m ON m.cohort_id=o.cohort_id AND m.fcode=o.fcode")
out["revision_rows"] = one("SELECT COUNT(*) FROM forward_observation_revision")
out["cohorts"] = one("SELECT COUNT(*) FROM forward_cohort")
out["cohort_list"] = q("SELECT cohort_id, business_date, is_revision FROM forward_cohort ORDER BY business_date")

print(json.dumps(out, ensure_ascii=False, indent=1, default=str))

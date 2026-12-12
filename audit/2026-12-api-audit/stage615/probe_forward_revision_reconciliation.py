
import sqlite3, json, statistics
from datetime import date

DB = 'file:/app/var/db/fundana.db?mode=ro'
c = sqlite3.connect(DB, uri=True)
c.row_factory = sqlite3.Row
q = lambda s, p=(): c.execute(s, p).fetchall()
one = lambda s, p=(): c.execute(s, p).fetchone()[0]
out = {}

out["probe"] = {
    "db": DB,
    "generated_at": one("SELECT datetime('now','localtime')"),
    "sqlite_version": one("SELECT sqlite_version()"),
    "mode": "read_only_uri",
}

# ---------- 1. inventory ----------
inv = {}
inv["observation_rows"] = one("SELECT COUNT(*) FROM forward_observation")
inv["observation_distinct_pk"] = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode,horizon_days FROM forward_observation)")
inv["distinct_cohort_fcode"] = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_observation)")
inv["distinct_fcode"] = one("SELECT COUNT(DISTINCT fcode) FROM forward_observation")
inv["member_rows"] = one("SELECT COUNT(*) FROM forward_member")
inv["member_distinct_cohort_fcode"] = one("SELECT COUNT(*) FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)")
inv["member_dup_pairs"] = one("SELECT COUNT(*) FROM (SELECT cohort_id,fcode,COUNT(*) n FROM forward_member GROUP BY 1,2 HAVING n>1)")
inv["member_dup_extra_rows"] = one("SELECT SUM(n-1) FROM (SELECT cohort_id,fcode,COUNT(*) n FROM forward_member GROUP BY 1,2 HAVING n>1)")
inv["member_roles"] = {r["role"]: r["n"] for r in q("SELECT role, COUNT(*) n FROM forward_member GROUP BY 1")}
inv["cohorts"] = one("SELECT COUNT(*) FROM forward_cohort")
inv["cohorts_is_revision"] = one("SELECT COUNT(*) FROM forward_cohort WHERE is_revision=1")
inv["revision_rows"] = one("SELECT COUNT(*) FROM forward_observation_revision")
inv["revision_distinct_observations"] = one("SELECT COUNT(DISTINCT observation_id) FROM forward_observation_revision")
inv["forward_member_ddl"] = one("SELECT sql FROM sqlite_master WHERE type='table' AND name='forward_member'")
inv["forward_observation_ddl"] = one("SELECT sql FROM sqlite_master WHERE type='table' AND name='forward_observation'")
out["inventory"] = inv

# ---------- 2. grid / join fan-out ----------
grid = {}
grid["member_rows_x4"] = one("SELECT COUNT(*) * 4 FROM forward_member")
grid["distinct_pairs_x4"] = one("SELECT COUNT(*) * 4 FROM (SELECT DISTINCT cohort_id,fcode FROM forward_member)")
grid["join_all_rows"] = one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode")
grid["join_matured"] = one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE o.status='matured'")
grid["join_not_ready"] = one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE o.status='not_ready'")
grid["join_unverifiable"] = one("SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE o.status='unverifiable'")
grid["true_matured"] = one("SELECT COUNT(*) FROM forward_observation WHERE status='matured'")
grid["true_not_ready"] = one("SELECT COUNT(*) FROM forward_observation WHERE status='not_ready'")
grid["true_unverifiable"] = one("SELECT COUNT(*) FROM forward_observation WHERE status='unverifiable'")
grid["gap_total"] = grid["join_all_rows"] - inv["observation_rows"]
grid["gap_matured"] = grid["join_matured"] - grid["true_matured"]
grid["gap_not_ready"] = grid["join_not_ready"] - grid["true_not_ready"]
grid["gap_check"] = grid["gap_matured"] + grid["gap_not_ready"]
grid["dup_extra_x4"] = inv["member_dup_extra_rows"] * 4
grid["status_by_horizon"] = [
    {"horizon_days": r["horizon_days"], "status": r["status"], "n": r["n"]}
    for r in q("SELECT horizon_days, status, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 1,2")]
grid["reason_by_horizon"] = [
    {"horizon_days": r["horizon_days"], "reason_code": r["reason_code"], "n": r["n"]}
    for r in q("SELECT horizon_days, COALESCE(reason_code,'(null)') reason_code, COUNT(*) n FROM forward_observation GROUP BY 1,2 ORDER BY 1,3 DESC")]
grid["per_cohort"] = [
    {"cohort_id": r["cohort_id"], "business_date": r["business_date"], "obs_rows": r["obs_rows"],
     "join_rows": r["join_rows"], "matured": r["mat_rows"], "matured_join": r["mat_join"],
     "revised_distinct": r["rev_obs"], "revised_join": r["rev_join"]}
    for r in q("""
SELECT c2.cohort_id, c2.business_date,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c2.cohort_id) obs_rows,
  (SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id=c2.cohort_id) join_rows,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c2.cohort_id AND o.status='matured') mat_rows,
  (SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id=c2.cohort_id AND o.status='matured') mat_join,
  (SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id=c2.cohort_id AND o.revision_no>0) rev_obs,
  (SELECT COUNT(*) FROM forward_member m JOIN forward_observation o ON o.cohort_id=m.cohort_id AND o.fcode=m.fcode WHERE m.cohort_id=c2.cohort_id AND o.revision_no>0) rev_join
FROM forward_cohort c2 ORDER BY c2.business_date""")]
grid["per_cohort_totals"] = {
    "obs_rows": sum(r["obs_rows"] for r in grid["per_cohort"]),
    "join_rows": sum(r["join_rows"] for r in grid["per_cohort"]),
    "matured": sum(r["matured"] for r in grid["per_cohort"]),
    "matured_join": sum(r["matured_join"] for r in grid["per_cohort"]),
    "revised_distinct": sum(r["revised_distinct"] for r in grid["per_cohort"]),
    "revised_join": sum(r["revised_join"] for r in grid["per_cohort"]),
}
out["grid"] = grid

# ---------- 3. revision semantics ----------
rev = {}
rev["rows"] = inv["revision_rows"]
rev["is_initial"] = {str(r["is_initial"]): r["n"] for r in q("SELECT is_initial, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["revision_no"] = {str(r["revision_no"]): r["n"] for r in q("SELECT revision_no, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["prev_status"] = {str(r["prev_status"]): r["n"] for r in q("SELECT prev_status, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["new_status"] = {str(r["new_status"]): r["n"] for r in q("SELECT new_status, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["reason"] = {str(r["reason"]): r["n"] for r in q("SELECT reason, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["horizon"] = {str(r["horizon_days"]): r["n"] for r in q("SELECT horizon_days, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["cohort"] = {str(r["cohort_id"]): r["n"] for r in q("SELECT cohort_id, COUNT(*) n FROM forward_observation_revision GROUP BY 1")}
rev["computed_at_min"] = one("SELECT MIN(computed_at) FROM forward_observation_revision")
rev["computed_at_max"] = one("SELECT MAX(computed_at) FROM forward_observation_revision")
rev["computed_at_distinct"] = one("SELECT COUNT(DISTINCT computed_at) FROM forward_observation_revision")
rev["nulls"] = {
    "prev_value": one("SELECT COUNT(*) FROM forward_observation_revision WHERE prev_value IS NULL"),
    "new_value": one("SELECT COUNT(*) FROM forward_observation_revision WHERE new_value IS NULL"),
    "prev_status": one("SELECT COUNT(*) FROM forward_observation_revision WHERE prev_status IS NULL"),
    "prev_return_pct": one("SELECT COUNT(*) FROM forward_observation_revision WHERE prev_return_pct IS NULL"),
    "new_return_pct": one("SELECT COUNT(*) FROM forward_observation_revision WHERE new_return_pct IS NULL"),
    "inputs_version": one("SELECT COUNT(*) FROM forward_observation_revision WHERE inputs_version IS NULL OR inputs_version=''"),
    "publication_id": one("SELECT COUNT(*) FROM forward_observation_revision WHERE publication_id IS NULL OR publication_id=''"),
    "computed_at": one("SELECT COUNT(*) FROM forward_observation_revision WHERE computed_at IS NULL OR computed_at=''"),
    "same_day_revision_of": one("SELECT COUNT(*) FROM forward_observation_revision WHERE same_day_revision_of IS NULL"),
}
rev["inputs_version_distinct"] = one("SELECT COUNT(DISTINCT inputs_version) FROM forward_observation_revision")
rev["publication_id_distinct"] = one("SELECT COUNT(DISTINCT publication_id) FROM forward_observation_revision")
rev["status_transitions"] = one("SELECT COUNT(*) FROM forward_observation_revision WHERE prev_status<>new_status")
rev["value_only_changes"] = one("SELECT COUNT(*) FROM forward_observation_revision WHERE prev_status=new_status")
rev["obs_revision_no"] = {str(r["revision_no"]): r["n"] for r in q("SELECT revision_no, COUNT(*) n FROM forward_observation GROUP BY 1")}
rev["obs_last_computed_null"] = one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at IS NULL")
rev["obs_last_eq_computed"] = one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at=computed_at")
rev["obs_last_ne_computed"] = one("SELECT COUNT(*) FROM forward_observation WHERE last_computed_at<>computed_at")
rev["obs_computed_at_min"] = one("SELECT MIN(computed_at) FROM forward_observation")
rev["obs_computed_at_max"] = one("SELECT MAX(computed_at) FROM forward_observation")
rev["obs_last_computed_min"] = one("SELECT MIN(last_computed_at) FROM forward_observation")
rev["obs_last_computed_max"] = one("SELECT MAX(last_computed_at) FROM forward_observation")
rev["mismatch_revno_vs_rows"] = one("""SELECT COUNT(*) FROM (SELECT o.revision_no rn, (SELECT COUNT(*) FROM forward_observation_revision r WHERE r.observation_id=o.cohort_id||'|'||o.fcode||'|'||o.horizon_days) k FROM forward_observation o WHERE o.revision_no>0) WHERE rn<>k""")
rev["trail_orphan"] = one("SELECT COUNT(*) FROM forward_observation_revision r WHERE NOT EXISTS (SELECT 1 FROM forward_observation o WHERE o.cohort_id||'|'||o.fcode||'|'||o.horizon_days=r.observation_id)")
rev["new_value_matches_current_row_mismatch"] = 0
chk = 0
for r in q("SELECT r.new_value, o.status, o.total_return_pct, o.end_date, o.n_obs FROM forward_observation_revision r JOIN forward_observation o ON o.cohort_id||'|'||o.fcode||'|'||o.horizon_days=r.observation_id"):
    nv = json.loads(r["new_value"])
    chk += 1
    if nv.get("status") != r["status"] or abs(float(nv.get("total_return_pct") or 0) - float(r["total_return_pct"] or 0)) > 1e-9 or nv.get("end_date") != r["end_date"] or nv.get("n_obs") != r["n_obs"]:
        rev["new_value_matches_current_row_mismatch"] += 1
rev["new_value_matches_current_row_checked"] = chk
rev["delta_stats"] = dict(q("SELECT COUNT(*) n, ROUND(MIN(new_return_pct-prev_return_pct),6) min_d, ROUND(MAX(new_return_pct-prev_return_pct),6) max_d, ROUND(AVG(ABS(new_return_pct-prev_return_pct)),6) mean_abs_d, ROUND(MAX(ABS(new_return_pct-prev_return_pct)),6) max_abs_d FROM forward_observation_revision")[0])
rev["delta_buckets"] = [dict(r) for r in q("""SELECT CASE WHEN ABS(new_return_pct-prev_return_pct)<0.01 THEN 'lt_0.01' WHEN ABS(new_return_pct-prev_return_pct)<0.1 THEN '0.01_0.1' WHEN ABS(new_return_pct-prev_return_pct)<1 THEN '0.1_1' WHEN ABS(new_return_pct-prev_return_pct)<3 THEN '1_3' WHEN ABS(new_return_pct-prev_return_pct)<5 THEN '3_5' ELSE 'ge_5' END bucket, COUNT(*) n FROM forward_observation_revision GROUP BY 1 ORDER BY 2 DESC""")]
out["revisions"] = rev

# ---------- 4. top deltas with NAV evidence ----------
def chain(rows):
    w = 1.0; peak = 1.0; mdd = 0.0; prev = None; used = 0
    for r in rows:
        g = r["growth_pct"]
        if g is None and prev and r["unit_nav"]:
            g = (r["unit_nav"]/prev - 1.0)*100.0
        if g is not None:
            w *= 1.0 + float(g)/100.0
            peak = max(peak, w)
            if peak > 0:
                mdd = max(mdd, 1.0 - w/peak)
            used += 1
        if r["unit_nav"]:
            prev = float(r["unit_nav"])
    return (round((w-1.0)*100.0, 6), round(mdd, 6), used)

top = []
for r in q("""SELECT r.observation_id, r.cohort_id, r.fcode, r.horizon_days, r.prev_return_pct, r.new_return_pct,
                     r.prev_status, r.new_status, r.reason, r.computed_at, r.prev_value, r.new_value, r.inputs_version
              FROM forward_observation_revision r ORDER BY ABS(r.new_return_pct-r.prev_return_pct) DESC LIMIT 8"""):
    pv = json.loads(r["prev_value"]); nv = json.loads(r["new_value"])
    series = [dict(x) for x in q("SELECT nav_date, unit_nav, growth_pct FROM fund_nav_daily WHERE fcode=? AND nav_date>? AND nav_date<=? ORDER BY nav_date",
                                 (r["fcode"], nv.get("start_date") and pv.get("start_date") or "1900-01-01", nv.get("end_date")))]
    s_prev = [x for x in series if x["nav_date"] <= pv.get("end_date")]
    rec_prev = chain(s_prev)
    rec_new = chain(series)
    g_end = [x["growth_pct"] for x in series if x["nav_date"] == nv.get("end_date")]
    roles = [x["role"] for x in q("SELECT role FROM forward_member WHERE cohort_id=? AND fcode=?", (r["cohort_id"], r["fcode"]))]
    top.append({
        "fcode": r["fcode"], "horizon_days": r["horizon_days"],
        "prev_return_pct": r["prev_return_pct"], "new_return_pct": r["new_return_pct"],
        "delta_pp": round((r["new_return_pct"] or 0) - (r["prev_return_pct"] or 0), 6),
        "prev_status": r["prev_status"], "new_status": r["new_status"], "reason": r["reason"],
        "computed_at": r["computed_at"], "inputs_version": r["inputs_version"],
        "prev_end_date": pv.get("end_date"), "new_end_date": nv.get("end_date"),
        "prev_n_obs": pv.get("n_obs"), "new_n_obs": nv.get("n_obs"),
        "prev_annual_dec": pv.get("annual_dec"), "new_annual_dec": nv.get("annual_dec"),
        "prev_mdd_dec": pv.get("mdd_dec"), "new_mdd_dec": nv.get("mdd_dec"),
        "nav_points_in_window": len(series),
        "nav_growth_on_new_end_date_pct": g_end[0] if g_end else None,
        "recalc_to_prev_end": rec_prev[0], "recalc_to_new_end": rec_new[0],
        "recalc_matches_prev": abs((rec_prev[0] or 0) - (r["prev_return_pct"] or 0)) < 1e-6,
        "recalc_matches_new": abs((rec_new[0] or 0) - (r["new_return_pct"] or 0)) < 1e-6,
        "member_roles": roles,
    })
out["top_delta"] = top

# ---------- 5. idempotency / unchanged ----------
idem = {}
idem["zero_growth_unrevised_in_revised_cohort"] = one("""
SELECT COUNT(*) FROM forward_observation o JOIN fund_nav_daily n ON n.fcode=o.fcode AND n.nav_date='2026-12-11'
WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured' AND o.revision_no=0 AND n.growth_pct=0""")
idem["matured_with_new_nav"] = one("""
SELECT COUNT(*) FROM forward_observation o JOIN fund_nav_daily n ON n.fcode=o.fcode AND n.nav_date='2026-12-11'
WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured'""")
idem["matured_without_new_nav"] = one("""
SELECT COUNT(*) FROM forward_observation o WHERE o.cohort_id='20261112T073236-screen-34e360' AND o.status='matured'
AND NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=o.fcode AND n.nav_date='2026-12-11')""")
idem["revised_in_cohort"] = one("SELECT COUNT(*) FROM forward_observation WHERE cohort_id='20261112T073236-screen-34e360' AND revision_no>0")
idem["spot_check_5"] = [
    {"fcode": r["fcode"], "horizon_days": r["horizon_days"], "revision_no": r["revision_no"], "revision_rows": r["k"],
     "status": r["status"], "computed_at": r["computed_at"], "last_computed_at": r["last_computed_at"]}
    for r in q("""SELECT o.fcode, o.horizon_days, o.revision_no, o.status, o.computed_at, o.last_computed_at,
                         (SELECT COUNT(*) FROM forward_observation_revision r WHERE r.observation_id=o.cohort_id||'|'||o.fcode||'|'||o.horizon_days) k
                  FROM forward_observation o WHERE o.revision_no>0 ORDER BY o.fcode LIMIT 5""")]
idem["spot_check_5_unrevised"] = [
    {"fcode": r["fcode"], "horizon_days": r["horizon_days"], "revision_no": r["revision_no"], "revision_rows": r["k"]}
    for r in q("""SELECT o.fcode, o.horizon_days, o.revision_no,
                         (SELECT COUNT(*) FROM forward_observation_revision r WHERE r.observation_id=o.cohort_id||'|'||o.fcode||'|'||o.horizon_days) k
                  FROM forward_observation o WHERE o.revision_no=0 ORDER BY o.fcode LIMIT 5""")]
out["idempotency"] = idem

# ---------- 6. maturity & executability ----------
mat = {}
mat["matured_by_horizon"] = {str(r["horizon_days"]): r["n"] for r in q("SELECT horizon_days, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1")}
mat["not_ready_by_horizon"] = {str(r["horizon_days"]): r["n"] for r in q("SELECT horizon_days, COUNT(*) n FROM forward_observation WHERE status='not_ready' GROUP BY 1")}
mat["unverifiable_by_horizon"] = {str(r["horizon_days"]): r["n"] for r in q("SELECT horizon_days, COUNT(*) n FROM forward_observation WHERE status='unverifiable' GROUP BY 1")}
mat["earliest_business_date"] = one("SELECT MIN(business_date) FROM forward_cohort")
mat["latest_business_date"] = one("SELECT MAX(business_date) FROM forward_cohort")
mat["horizon_targets_earliest"] = {
    "30": one("SELECT date(MIN(business_date),'+30 day') FROM forward_cohort"),
    "90": one("SELECT date(MIN(business_date),'+90 day') FROM forward_cohort"),
    "180": one("SELECT date(MIN(business_date),'+180 day') FROM forward_cohort"),
    "365": one("SELECT date(MIN(business_date),'+365 day') FROM forward_cohort"),
}
mat["matured_n_obs_dist"] = {str(r["n_obs"]): r["n"] for r in q("SELECT n_obs, COUNT(*) n FROM forward_observation WHERE status='matured' GROUP BY 1")}
mat["matured_max_gap"] = dict(q("SELECT MIN(max_gap_days) mn, MAX(max_gap_days) mx FROM forward_observation WHERE status='matured'")[0])
mat["buyable_snapshot_range"] = one("SELECT MIN(business_date)||' .. '||MAX(business_date) FROM fund_buyable_daily")
ex = {}
ex["matured_buyable_at_freeze"] = {str(r["st"]): r["n"] for r in q("""
SELECT COALESCE(b.buyable_state,'no_snapshot') st, COUNT(*) n
FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date=c2.business_date
WHERE o.status='matured' GROUP BY 1""")}
ex["matured_purchase_at_freeze"] = {str(r["ps"]): r["n"] for r in q("""
SELECT COALESCE(b.purchase_status,'none') ps, COUNT(*) n
FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date=c2.business_date
WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC""")}
ex["matured_redemption_at_freeze"] = {str(r["rs"]): r["n"] for r in q("""
SELECT COALESCE(b.redemption_status,'none') rs, COUNT(*) n
FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
LEFT JOIN fund_buyable_daily b ON b.fcode=o.fcode AND b.business_date=c2.business_date
WHERE o.status='matured' GROUP BY 1 ORDER BY 2 DESC""")}
ex["matured_with_suspended_redemption_day_in_window"] = one("""
SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND EXISTS (
  SELECT 1 FROM fund_buyable_daily b WHERE b.fcode=o.fcode AND b.business_date>o.start_date AND b.business_date<=o.end_date
  AND b.redemption_status='暂停赎回')""")
ex["matured_with_lockup_day_in_window"] = one("""
SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND EXISTS (
  SELECT 1 FROM fund_buyable_daily b WHERE b.fcode=o.fcode AND b.business_date>o.start_date AND b.business_date<=o.end_date
  AND b.redemption_status='封闭期')""")
ex["matured_with_purchase_suspended_day_in_window"] = one("""
SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND EXISTS (
  SELECT 1 FROM fund_buyable_daily b WHERE b.fcode=o.fcode AND b.business_date>o.start_date AND b.business_date<=o.end_date
  AND b.purchase_status='暂停申购')""")
ex["matured_with_large_limit_day_in_window"] = one("""
SELECT COUNT(*) FROM forward_observation o WHERE o.status='matured' AND EXISTS (
  SELECT 1 FROM fund_buyable_daily b WHERE b.fcode=o.fcode AND b.business_date>o.start_date AND b.business_date<=o.end_date
  AND b.purchase_status='限大额')""")
ex["matured_no_buyable_evidence"] = one("""
SELECT COUNT(*) FROM forward_observation o JOIN forward_cohort c2 ON c2.cohort_id=o.cohort_id
WHERE o.status='matured' AND NOT EXISTS (SELECT 1 FROM fund_buyable_daily b WHERE b.fcode=o.fcode AND b.business_date=c2.business_date)""")
ex["cohorts_without_buyable_snapshot"] = [r["business_date"] for r in q("""
SELECT DISTINCT c2.business_date FROM forward_cohort c2 WHERE NOT EXISTS (
  SELECT 1 FROM fund_buyable_daily b WHERE b.business_date=c2.business_date) ORDER BY 1""")]
ex["liquidated_matured_obs"] = one("""SELECT COUNT(*) FROM forward_observation o JOIN fund_lifecycle l ON l.fcode=o.fcode WHERE o.status='matured'""")
ex["terminated_matured_obs"] = one("""SELECT COUNT(*) FROM forward_observation o JOIN fund_lifecycle_state s ON s.fcode=o.fcode WHERE o.status='matured' AND s.lifecycle_state='TERMINATED'""")
mat["executability"] = ex
out["maturity"] = mat

# ---------- 7. api payload ----------
out["api_payload"] = {
    "path": "/api/v1/forward/summary",
    "revisions_block": {"trail_available": True, "revision_rows": inv["revision_rows"],
                        "revised_observations": inv["revision_distinct_observations"],
                        "last_computed_at": rev["computed_at_max"]},
    "sum_status_counts": {"matured": grid["join_matured"], "not_ready": grid["join_not_ready"],
                          "unverifiable": grid["join_unverifiable"]},
    "sum_status_counts_total": grid["join_all_rows"],
    "sum_revised_observations": grid["per_cohort_totals"]["revised_join"],
}

print(json.dumps(out, ensure_ascii=False, indent=1, default=str))

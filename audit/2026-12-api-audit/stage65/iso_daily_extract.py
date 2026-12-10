import json, sqlite3
c = sqlite3.connect("file:/work/var/db/fundana.db?mode=ro", uri=True, timeout=5)
c.row_factory = sqlite3.Row
rid = "20261210T083117-daily-7d0820"
st = {r["stage"]: json.loads(r["detail_json"] or "{}") for r in
      c.execute("SELECT stage, detail_json FROM run_stage WHERE run_id=? ORDER BY seq", (rid,))}
ctx = c.execute("SELECT * FROM run_context_v2 WHERE run_id=?", (rid,)).fetchone()
pub = c.execute("SELECT * FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
att = [dict(r) for r in c.execute("SELECT attempt_id,run_id,status,stage,generation,substr(detail,1,200) d FROM publication_attempt ORDER BY attempt_id DESC LIMIT 3")]
nav = {r[0]: r[1] for r in c.execute("SELECT nav_date, COUNT(*) FROM fund_nav_daily WHERE nav_date>='2026-12-04' GROUP BY nav_date")}
ev = {r[0]: r[1] for r in c.execute("SELECT date_evidence, COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-09' GROUP BY date_evidence")}
out = {
  "run": dict(c.execute("SELECT run_id,started_at,finished_at,status,notes FROM run WHERE run_id=?", (rid,)).fetchone()),
  "context": dict(ctx) if ctx else None,
  "publication": dict(pub) if pub else None,
  "attempts": att,
  "nav_rows": nav,
  "date_evidence_1209": ev,
  "snapshot": st.get("snapshot"),
  "gap_calendar": st.get("gap_calendar"),
  "gap_queue": st.get("nav_gap_queue"),
  "cross_check": st.get("cross_check"),
  "cross_sample": st.get("cross_sample"),
  "metric_consistency": st.get("metric_consistency"),
  "metrics": st.get("metrics"),
  "screen": st.get("screen"),
  "signature": st.get("publish_signature"),
  "precheck": st.get("publish_precheck"),
  "publish": st.get("publish"),
  "publish_verify": st.get("publish_verify"),
  "raw_evidence": st.get("raw_evidence"),
  "stages_all_ok": all(json.loads(r) .get("ok") is not False for r in
                       [x["detail_json"] or "{}" for x in c.execute("SELECT detail_json FROM run_stage WHERE run_id=?", (rid,))]),
  "stage_count": len(st),
}
open("/out/iso_daily_result.json", "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False, indent=1))
print(json.dumps({"ctx": out["context"], "pub": out["publication"], "ev": ev, "nav": nav}, ensure_ascii=False, indent=1)[:2500])

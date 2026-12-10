
import json, sqlite3, urllib.request, os

BASE = "http://127.0.0.1:8091"
def get(path):
    try:
        with urllib.request.urlopen(BASE + path, timeout=20) as r:
            body = r.read().decode("utf-8", "replace")
            return {"status": r.status, "body": json.loads(body) if body.strip().startswith("{") else body[:120]}
    except Exception as exc:
        return {"error": str(exc)[:200]}

out = {"api": {}}
for p in ("/api/v1/healthz", "/api/v1/health/daily", "/api/v1/publications/current",
          "/api/v1/rankings", "/api/v1/funds/000003", "/api/v1/universe/coverage",
          "/api/v1/operations/status", "/api/v1/research/shadow_rank"):
    out["api"][p] = get(p)

c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
c.row_factory = sqlite3.Row
q = lambda s, *a: c.execute(s, a).fetchall()
out["db"] = {
    "schema": q("SELECT MAX(version) FROM schema_migration")[0][0],
    "tables": q("SELECT COUNT(*) FROM sqlite_master WHERE type='table'")[0][0],
    "generation": q("SELECT MAX(generation) FROM publication")[0][0],
    "latest_pub": dict(q("SELECT publication_id, run_id, nav_as_of, metric_as_of, status FROM publication ORDER BY generation DESC LIMIT 1")[0]),
    "metric_end_1204": q("SELECT COUNT(*) FROM fund_metric WHERE end_date='2026-12-04'")[0][0],
    "metric_end_1208": q("SELECT COUNT(*) FROM fund_metric WHERE end_date='2026-12-08'")[0][0],
    "metric_end_1209": q("SELECT COUNT(*) FROM fund_metric WHERE end_date='2026-12-09'")[0][0],
    "invalid_rows": q("SELECT COUNT(*) FROM fund_metric_invalid")[0][0],
    "nav_1209": q("SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date='2026-12-09'")[0][0],
}
ptr = os.path.realpath("/app/reports/.publication_current")
out["pointer"] = ptr
try:
    st = json.load(open("/app/reports/publication_state.json"))
    out["state"] = {k: st.get(k) for k in ("generation", "publication_id", "run_id", "revision_path")}
except Exception as exc:
    out["state_error"] = str(exc)[:120]
print(json.dumps(out, ensure_ascii=False, indent=1))

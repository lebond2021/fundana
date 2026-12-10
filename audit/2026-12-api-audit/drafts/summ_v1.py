import json, pathlib
j = json.loads(pathlib.Path("audit/2026-12-api-audit/api_test_results.json").read_text(encoding="utf-8"))
out = []
out.append("summary: " + json.dumps(j.get("summary"), ensure_ascii=False)[:800])
for e in j.get("endpoints") or []:
    out.append("%s | %s | %s | %s" % (e.get("id") or e.get("endpoint_id"), e.get("status"), e.get("name"), (e.get("url") or "")[:110]))
pathlib.Path("audit/2026-12-api-audit/drafts/v1_endpoints.txt").write_text("\n".join(out), encoding="utf-8")
print("ok", len(out))

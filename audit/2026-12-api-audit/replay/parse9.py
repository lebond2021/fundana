import json, pathlib
p = pathlib.Path("audit/2026-12-api-audit/replay/daily_replay9.log")
t = p.read_text(encoding="utf-8", errors="ignore")
i = t.find('{\n  "status"')
j = t.rfind('}')
d = json.loads(t[i:j+1])
print("status", d.get("status"), "run", d.get("run_id"), "gen", d.get("generation"), "pub", d.get("publication_id"), "elapsed", d.get("elapsed_s"))
for s in d.get("stages", []):
    keep = {k: v for k, v in s.items() if k in ("status", "error", "class", "nav_as_of", "universe", "coverage_pct", "formal", "locked", "written", "mismatch", "note")}
    print(s.get("stage"), s.get("ok"), keep)

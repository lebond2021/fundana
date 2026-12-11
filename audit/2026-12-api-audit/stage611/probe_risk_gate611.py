
import sqlite3, json
from fundana import risk_gate as rg
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
run = c.execute("SELECT run_id, nav_as_of FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
print("run", run["run_id"], run["nav_as_of"], file=__import__("sys").stderr)
fcs = [r["fcode"] for r in c.execute("SELECT fcode, style_code FROM screen_run_input WHERE run_id=?", (run["run_id"],))]
style = {r["fcode"]: r["style_code"] for r in c.execute("SELECT fcode, style_code FROM screen_run_input WHERE run_id=?", (run["run_id"],))}
before = {}
for r in c.execute("SELECT fcode, reason_codes_json FROM screen_decision WHERE run_id=?", (run["run_id"],)):
    codes = [x for x in json.loads(r["reason_codes_json"] or "[]") if x.startswith("risk:")]
    if codes: before[r["fcode"]] = codes
now = {}
for fc in fcs:
    res = rg.assess(c, fc, style.get(fc), run["nav_as_of"])
    codes = [f["code"] for f in (res.get("flags") or []) if f.get("status") == "block"]
    if not codes and res.get("blocked"):
        codes = ["blocked_unknown"]
    if codes: now[fc] = codes
fixed = sorted(set(before) - set(now)); newb = sorted(set(now) - set(before))
out = {"run_id": run["run_id"], "as_of": run["nav_as_of"], "candidates": len(fcs),
       "blocked_before": len(before), "blocked_now": len(now), "fixed": len(fixed), "newly_blocked": len(newb),
       "fixed_detail": [{"fcode": f, "before": before[f]} for f in fixed][:40],
       "newly_detail": [{"fcode": f, "now": now[f]} for f in newb][:40],
       "still": [{"fcode": f, "codes": now[f]} for f in sorted(set(before) & set(now))][:40],
       "before_reason_counts": {}, "now_reason_counts": {}}
for src, dst in ((before, "before_reason_counts"), (now, "now_reason_counts")):
    for codes in src.values():
        for code in codes: out[dst][code] = out[dst].get(code, 0) + 1
print(json.dumps(out, ensure_ascii=False, indent=1))

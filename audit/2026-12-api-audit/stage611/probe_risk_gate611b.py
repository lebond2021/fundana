
import sqlite3, json
from fundana import risk_gate as rg
c = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True); c.row_factory = sqlite3.Row
run = c.execute("SELECT run_id, nav_as_of FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
rid, as_of = run["run_id"], run["nav_as_of"]
rows = list(c.execute("SELECT fcode, style_code, layer_reached, reason_codes_json FROM screen_run_input WHERE run_id=? AND layer_reached IN ('L8','L8R','L9')", (rid,)))
out = {"run": rid, "as_of": as_of, "reached_L8": len(rows), "detail": []}
still_blocked = passed_now = 0
for r in rows:
    res = rg.assess(c, r["fcode"], r["style_code"], as_of)
    blocks = [f["code"] for f in (res.get("flags") or []) if f.get("status") == "block"]
    before = [x for x in json.loads(r["reason_codes_json"] or "[]") if x.startswith("risk:")]
    rec = {"fcode": r["fcode"], "style": r["style_code"], "layer_before": r["layer_reached"],
           "before": before, "now_blocks": blocks,
           "top10": res.get("summary", {}).get("top10_pct"),
           "top1": res.get("summary", {}).get("top1_pct")}
    out["detail"].append(rec)
    if blocks: still_blocked += 1
    else: passed_now += 1
out["still_blocked"] = still_blocked
out["passed_now"] = passed_now
out["was_blocked_at_L8R"] = [d for d in out["detail"] if d["layer_before"] == "L8R"]
out["newly_blocked_from_L8"] = [d for d in out["detail"] if d["layer_before"] != "L8R" and d["now_blocks"]]
print(json.dumps(out, ensure_ascii=False, indent=1))

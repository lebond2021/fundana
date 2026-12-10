
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"
for fc in ("018137","004020","013492"):
    r = q("SELECT * FROM screen_decision WHERE run_id=? AND fcode=?", (run, fc))[0]
    print("="*20, fc)
    print("layer", r["layer_reached"], "passed", r["passed"], "style", r["style_code"], "conf", r["confidence"])
    print("reasons", r["reason_codes_json"])
    print("scores", json.dumps(json.loads(r["scores_json"] or "{}"), ensure_ascii=False, indent=1)[:2200])
    th = json.loads(r["thresholds_json"] or "{}")
    print("thresholds keys:", list(th.keys()))
    print(json.dumps(th, ensure_ascii=False, indent=1)[:3000])

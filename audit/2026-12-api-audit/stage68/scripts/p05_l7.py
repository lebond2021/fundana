
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return conn.execute(sql, args).fetchall()
run = "20261209T073753-screen-a6bbca"
print("== L7 (fixed passed, dynamic blocked) ==")
for r in q("SELECT fcode, style_code, reason_codes_json, thresholds_json, scores_json FROM screen_decision WHERE run_id=? AND layer_reached='L7'", (run,)):
    th = json.loads(r["thresholds_json"] or "{}")
    dyn = th.get("dynamic") or {}
    fails = []
    for k,v in dyn.items():
        if k == "_meta": 
            print("   meta:", json.dumps(v, ensure_ascii=False)); continue
        if not v.get("pass"): fails.append((k, v.get("value"), v.get("min", v.get("max")), v.get("band")))
    print(r["fcode"], r["style_code"], json.loads(r["reason_codes_json"]), "dynfails=", fails)

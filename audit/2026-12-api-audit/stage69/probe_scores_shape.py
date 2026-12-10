import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
RUN = "20261210T171730-screen-b1afd9"
rows = conn.execute("SELECT fcode, layer_reached, passed, scores_json, thresholds_json, risk_json,"
                    " data_flags_json, confidence, style_code FROM screen_decision WHERE run_id=?"
                    " AND passed=1 LIMIT 2", (RUN,)).fetchall()
for r in rows:
    print(r["fcode"], r["layer_reached"], r["style_code"], r["confidence"])
    for k in ("scores_json", "thresholds_json", "risk_json", "data_flags_json"):
        v = json.loads(r[k] or "null")
        print(" ", k, json.dumps(v, ensure_ascii=False)[:900])
print("---- threshold meta")
for r in conn.execute("SELECT * FROM screen_threshold_meta WHERE run_id=? LIMIT 3", (RUN,)):
    print(json.dumps(dict(r), ensure_ascii=False)[:900])

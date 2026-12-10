
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
cur="20261209T073753-screen-a6bbca"
for x in conn.execute("SELECT data_flags_json, thresholds_json, risk_json FROM screen_decision WHERE run_id=? AND layer_reached='L9' AND fcode='000147'",(cur,)):
    print(json.dumps(json.loads(x["data_flags_json"]), ensure_ascii=False)[:1500])
    print("TH:", (x["thresholds_json"] or "")[:400])
    print("RISK:", (x["risk_json"] or "")[:400])

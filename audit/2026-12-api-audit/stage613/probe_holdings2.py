
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def q(sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)
out = {}
out["corp"] = q("SELECT event_type, verification_status, COUNT(*) n FROM fund_corporate_action GROUP BY 1,2 ORDER BY n DESC")
out["corp_src"] = q("SELECT source, COUNT(*) n FROM fund_corporate_action GROUP BY 1 ORDER BY n DESC LIMIT 5")
out["nonpos_sample"] = q("SELECT fcode, bond_name, pct_nav FROM fund_holding_bond WHERE report_period='2026Q3' AND pct_nav<=0 LIMIT 3")
out["gt100"] = q("SELECT fcode, bond_name, pct_nav FROM fund_holding_bond WHERE report_period='2026Q3' AND pct_nav>100")
run = one("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1")["run_id"]
out["run"] = run
out["layers"] = q("SELECT layer_reached, passed, COUNT(*) n FROM screen_decision WHERE run_id=? GROUP BY 1,2 ORDER BY n DESC", (run,))
out["risk_blocked"] = q("SELECT COUNT(*) n FROM screen_decision WHERE run_id=? AND risk_json LIKE '%\"passed\": false%'", (run,))
out["flags_l8r"] = q("SELECT COUNT(*) n FROM screen_decision WHERE run_id=? AND reason_codes_json LIKE '%risk%'", (run,))
print(json.dumps(out, ensure_ascii=False, indent=1, default=str)[:4000])

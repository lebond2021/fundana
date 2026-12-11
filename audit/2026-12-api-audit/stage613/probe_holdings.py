
import sqlite3, json
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
def one(sql, args=()):
    r = conn.execute(sql, args).fetchone()
    return (dict(r) if r else None)
def q(sql, args=()):
    return [dict(r) for r in conn.execute(sql, args)]
out = {}
out["nonpos_sample"] = q("SELECT fcode, bond_name, pct_nav FROM fund_holding_bond WHERE report_period='2026Q3' AND pct_nav<=0 LIMIT 3")
out["gt100"] = q("SELECT fcode, bond_name, pct_nav FROM fund_holding_bond WHERE report_period='2026Q3' AND pct_nav>100")
out["holdings_prev"] = one("SELECT COUNT(*) n FROM fund_holding_bond WHERE report_period='2026Q2'")
out["q3_funds"] = one("SELECT COUNT(DISTINCT fcode) n FROM fund_holding_bond WHERE report_period='2026Q3'")
out["q3_funds_prev"] = one("SELECT COUNT(DISTINCT fcode) n FROM fund_holding_bond WHERE report_period='2026Q2'")
out["corp_actions"] = q("SELECT action_type, status, COUNT(*) n FROM fund_corporate_action GROUP BY 1,2 ORDER BY n DESC LIMIT 10")
out["corp_cols"] = [r[1] for r in conn.execute("PRAGMA table_info(fund_corporate_action)")]
out["screen_decision_l8r"] = q("SELECT COUNT(*) n FROM screen_decision WHERE run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1) AND risk_blocked=1") if any(r[1]=='risk_blocked' for r in conn.execute("PRAGMA table_info(screen_decision)")) else None
out["decision_cols"] = [r[1] for r in conn.execute("PRAGMA table_info(screen_decision)")]
print(json.dumps(out, ensure_ascii=False, indent=1, default=str)[:4000])

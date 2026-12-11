import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana.config as fcfg
fcfg.ROOT = Path("/app")
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
out = {}
for fc in ("000583", "008858", "008012"):
    rows = conn.execute("SELECT nav_date, unit_nav, acc_nav, growth_pct, date_evidence"
                        " FROM fund_nav_daily WHERE fcode=? AND nav_date>='2025-12-10'"
                        " ORDER BY nav_date", (fc,)).fetchall()
    big = []
    for i in range(1, len(rows)):
        p, c = rows[i-1], rows[i]
        if not p["unit_nav"] or not c["unit_nav"]:
            continue
        r = c["unit_nav"]/p["unit_nav"] - 1
        if abs(r) > 0.02:
            big.append({"day": str(c["nav_date"]), "prev": p["unit_nav"], "nav": c["unit_nav"],
                        "ratio_pct": round(r*100, 4), "growth_pct": c["growth_pct"],
                        "acc_prev": p["acc_nav"], "acc": c["acc_nav"],
                        "evidence": c["date_evidence"]})
    m = conn.execute("SELECT n_obs, total_return_pct, annual_dec, return_basis, basis_quality"
                     " FROM fund_metric_daily WHERE fcode=? AND as_of='2026-12-10'"
                     " AND period_days=365 ORDER BY formula_contract DESC LIMIT 1", (fc,)).fetchone()
    ev = [dict(r) for r in conn.execute(
        "SELECT event_type, ex_date, cash_per_unit, split_factor FROM fund_corporate_action"
        " WHERE fcode=? ORDER BY ex_date DESC LIMIT 5", (fc,))]
    out[fc] = {"rows": len(rows), "first": str(rows[0]["nav_date"]) if rows else None,
               "last": str(rows[-1]["nav_date"]) if rows else None,
               "big_moves": big[:8], "metric": dict(m) if m else None, "events": ev}
print(json.dumps(out, ensure_ascii=False, indent=1))

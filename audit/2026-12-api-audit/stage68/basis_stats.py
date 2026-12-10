import json, sqlite3, sys
DB = sys.argv[1] if len(sys.argv) > 1 else "/app/var/db/fundana.db"
c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
c.row_factory = sqlite3.Row
NEW, OLD = "fundana-risk-2026.12.1", "fundana-risk-2026.11.6"
q = lambda s, *a: [dict(r) for r in c.execute(s, a)]
out = {}
out["new_by_basis"] = q("SELECT basis_quality, COUNT(*) n FROM fund_metric"
                        " WHERE formula_contract=? AND period_days=365 GROUP BY basis_quality", NEW)
out["dropped"] = q("SELECT SUM(CASE WHEN dropped_obs>0 THEN 1 ELSE 0 END) with_drop,"
                   " SUM(COALESCE(dropped_obs,0)) drop_total, COUNT(*) n FROM fund_metric"
                   " WHERE formula_contract=? AND period_days=365", NEW)[0]
out["span_short"] = q("SELECT COUNT(*) n FROM fund_metric WHERE formula_contract=?"
                      " AND period_days=365 AND return_span_days IS NOT NULL"
                      " AND return_span_days<360", NEW)[0]["n"]
out["undefined_new"] = q("SELECT COUNT(*) n FROM fund_metric WHERE formula_contract=?"
                         " AND period_days=365 AND COALESCE(undefined_reasons_json,'[]')"
                         " NOT IN ('[]','null')", NEW)[0]["n"]
out["undefined_old"] = q("SELECT COUNT(*) n FROM fund_metric WHERE formula_contract=?"
                         " AND period_days=365 AND COALESCE(undefined_reasons_json,'[]')"
                         " NOT IN ('[]','null')", OLD)[0]["n"]
out["periods"] = q("SELECT period_days, COUNT(*) n FROM fund_metric WHERE formula_contract=?"
                   " GROUP BY period_days ORDER BY period_days", NEW)
out["old_contract_rows"] = q("SELECT COUNT(*) n FROM fund_metric WHERE formula_contract=?", OLD)[0]["n"]
out["sortino_diff_all"] = q(
    "SELECT COUNT(*) n, SUM(CASE WHEN ABS(o.sortino-n2.sortino)>1e-9 THEN 1 ELSE 0 END) changed"
    " FROM fund_metric o JOIN fund_metric n2 ON n2.fcode=o.fcode"
    " AND n2.period_days=o.period_days AND n2.formula_contract=?"
    " WHERE o.formula_contract=? AND o.period_days=365"
    " AND o.sortino IS NOT NULL AND n2.sortino IS NOT NULL", NEW, OLD)[0]
print(json.dumps(out, ensure_ascii=False, indent=2))

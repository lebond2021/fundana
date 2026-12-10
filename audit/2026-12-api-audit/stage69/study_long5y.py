"""§8.4 长期榜差异化：long 与 core 在 5 年口径上是否真的分开（只读）。"""
import json
import sqlite3
from statistics import mean

from fundana import config as config_mod

cfg = config_mod.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
FORMULA = cfg.get("risk", "formula_contract", default="")
run_id = conn.execute("SELECT run_id FROM publication WHERE status='committed'"
                      " ORDER BY generation DESC LIMIT 1").fetchone()[0]
picks = {}
for r in conn.execute("SELECT board, fcode FROM screen_pick WHERE run_id=?", (run_id,)):
    picks.setdefault(r["board"], []).append(r["fcode"])
five = {}
for r in conn.execute("SELECT fcode, annual_dec, vol_dec, mdd_dec, sharpe, years, n_obs"
                      " FROM fund_metric WHERE period_days=1825 AND formula_contract=?",
                      (FORMULA,)):
    five[r["fcode"]] = dict(r)
out = {"run_id": run_id, "five_year_rows": len(five), "boards": {}}
for board in ("bond_core", "bond_long", "bond_stable", "bond_core10", "bond_enhanced"):
    codes = [c for c in picks.get(board, []) if c in five]
    item = {"n_board": len(picks.get(board, [])), "n_with_5y": len(codes)}
    for k in ("annual_dec", "vol_dec", "mdd_dec", "sharpe", "years", "n_obs"):
        vals = [five[c][k] for c in codes if five[c][k] is not None]
        item["mean_" + k] = round(mean(vals), 6) if vals else None
    out["boards"][board] = item
pool5 = [v for v in five.values() if v["annual_dec"] is not None]
out["pool5"] = {"n": len(pool5),
                "mean_annual_dec": round(mean([v["annual_dec"] for v in pool5]), 6),
                "mean_mdd_dec": round(mean([v["mdd_dec"] for v in pool5
                                            if v["mdd_dec"] is not None]), 6),
                "mean_vol_dec": round(mean([v["vol_dec"] for v in pool5
                                            if v["vol_dec"] is not None]), 6)}
print(json.dumps(out, ensure_ascii=False, indent=1))

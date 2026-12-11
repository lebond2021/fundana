"""§4 关键取证：供应商日增长率到底含不含分红/拆分？

对每一条已登记事件（除息日/拆分日），取该日与前一条净值，比较三种口径：
  price = nav_t/nav_{t-1} - 1
  event = (nav_t*split + D)/nav_{t-1} - 1
  growth= 供应商 growth_pct/100
判定：
  * |growth - event| < 0.05pp  → 供应商已按总收益调整（事件口径与之一致）
  * |growth - price| < 0.05pp  → 供应商只给价格收益（分红日会低估）
  * 两者都不接近            → 需要人工看（数据错位/修订）
"""
import json, sys
from pathlib import Path
sys.path.insert(0, "/opt/src")
import fundana, fundana.config as fcfg
assert fundana.__file__.startswith("/opt/src")
fcfg.ROOT = Path("/app")
import sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

events = conn.execute(
    "SELECT fcode, event_type, ex_date, cash_per_unit, split_factor"
    " FROM fund_corporate_action ORDER BY fcode, ex_date").fetchall()
out = []
for e in events:
    fc, day = e["fcode"], str(e["ex_date"])
    rows = conn.execute(
        "SELECT nav_date, unit_nav, growth_pct FROM fund_nav_daily"
        " WHERE fcode=? AND nav_date<=? ORDER BY nav_date DESC LIMIT 2", (fc, day)).fetchall()
    if len(rows) < 2 or str(rows[0]["nav_date"]) != day:
        out.append({"fcode": fc, "ex_date": day, "type": e["event_type"],
                    "status": "no_nav_on_ex_date"})
        continue
    cur, prev = rows[0], rows[1]
    if not cur["unit_nav"] or not prev["unit_nav"]:
        out.append({"fcode": fc, "ex_date": day, "type": e["event_type"], "status": "bad_nav"})
        continue
    div = float(e["cash_per_unit"] or 0.0)
    split = float(e["split_factor"] or 1.0)
    price = cur["unit_nav"] / prev["unit_nav"] - 1.0
    ev = (cur["unit_nav"] * split + div) / prev["unit_nav"] - 1.0
    growth = (cur["growth_pct"] / 100.0) if cur["growth_pct"] is not None else None
    if growth is None:
        verdict = "no_growth"
    elif abs(growth - ev) < 0.0005:
        verdict = "growth_includes_event"
    elif abs(growth - price) < 0.0005:
        verdict = "growth_is_price_only"
    else:
        verdict = "growth_matches_neither"
    out.append({"fcode": fc, "ex_date": day, "type": e["event_type"], "status": "ok",
                "price_pct": round(price * 100, 6), "event_pct": round(ev * 100, 6),
                "growth_pct": None if growth is None else round(growth * 100, 6),
                "cash": div, "split": split, "verdict": verdict})

ok = [r for r in out if r.get("status") == "ok"]
summary = {}
for r in ok:
    summary[r["verdict"]] = summary.get(r["verdict"], 0) + 1
by_type = {}
for r in ok:
    d = by_type.setdefault(r["type"], {})
    d[r["verdict"]] = d.get(r["verdict"], 0) + 1
res = {"events_total": len(out), "events_with_nav": len(ok), "summary": summary,
       "by_type": by_type,
       "mismatch_samples": [r for r in ok if r["verdict"] in ("growth_is_price_only",
                                                              "growth_matches_neither")][:15],
       "no_nav_on_ex_date": [r for r in out if r.get("status") == "no_nav_on_ex_date"][:10],
       "rows": ok}
Path("/out/event_growth_semantics.json").write_text(json.dumps(res, ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
print(json.dumps({k: res[k] for k in ("events_total", "events_with_nav", "summary", "by_type")},
                 ensure_ascii=False, indent=1))
print("mismatch:", json.dumps(res["mismatch_samples"], ensure_ascii=False)[:1200])
print("no_nav:", len(res["no_nav_on_ex_date"]))

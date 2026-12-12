"""Stage 6.16 §6：持仓快照完整度对风险门的实际影响（只读备份库）。

用宿主上的备份库（gen102 一致性快照）统计：入选基金最新一期持仓的行数与
bond_alloc_pct（pct_nav 合计）。bond_alloc 远低于 100 说明该期只披露了部分仓位，
此时 top10/集中度会被低估，风险门等于没看见真实集中度。
"""
import json
import sqlite3
import sys

DB = sys.argv[1] if len(sys.argv) > 1 else "backups/20261212T225926-daily/fundana.db"
conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
conn.row_factory = sqlite3.Row

cols = [r[1] for r in conn.execute("PRAGMA table_info(fund_holding_bond)")]
print("holding cols:", cols)
boards = conn.execute("SELECT board, COUNT(*) n FROM screen_pick GROUP BY board").fetchall()
print("boards:", [(r["board"], r["n"]) for r in boards])

picks = [r["fcode"] for r in conn.execute("SELECT DISTINCT fcode FROM screen_pick")]
print("pick funds:", len(picks))

out = []
for code in picks:
    row = conn.execute(
        "SELECT report_period, COUNT(*) n, SUM(COALESCE(pct_nav,0)) alloc"
        " FROM fund_holding_bond WHERE fcode=? GROUP BY report_period"
        " ORDER BY report_period DESC LIMIT 1", (code,)).fetchone()
    if not row:
        out.append({"fcode": code, "n": 0, "alloc": None, "period": None})
        continue
    out.append({"fcode": code, "n": row["n"], "alloc": round(row["alloc"], 2),
                "period": row["report_period"]})
json.dump(out, open("audit/2026-12-api-audit/stage616/holdings_coverage.json", "w"),
          ensure_ascii=False, indent=1)

def bucket(rows):
    b = {"none": 0, "<10%": 0, "10-30%": 0, "30-60%": 0, "60-90%": 0, ">=90%": 0}
    for r in rows:
        a = r["alloc"]
        if not a:
            b["none"] += 1
        elif a < 10:
            b["<10%"] += 1
        elif a < 30:
            b["10-30%"] += 1
        elif a < 60:
            b["30-60%"] += 1
        elif a < 90:
            b["60-90%"] += 1
        else:
            b[">=90%"] += 1
    return b

print("alloc buckets (pick funds):", bucket(out))
low = [r for r in out if r["alloc"] is not None and r["alloc"] < 60]
print("low alloc (<60) count:", len(low))
print("sample:", low[:10])
print("no holdings:", [r["fcode"] for r in out if r["n"] == 0][:20],
      sum(1 for r in out if r["n"] == 0))

"""§8.4 榜单差异化取证：每个榜实际选出来的基金，风险收益特征是否与目录目标一致。

只读生产库，按当前 generation 的 screen_pick 取成员，join fund_metric(365d, 当前契约)
与 fund_style。输出的不是"榜单好不好"，而是"榜名声称的目标与成员实际特征是否对得上"。
"""
import json
import sqlite3
from statistics import mean

from fundana import config as config_mod

cfg = config_mod.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
FORMULA = cfg.get("risk", "formula_contract", default="")

pub = conn.execute("SELECT generation, publication_id, run_id, nav_as_of FROM publication"
                   " WHERE status='committed' ORDER BY generation DESC LIMIT 1").fetchone()
run_id = pub["run_id"]

picks = conn.execute("SELECT board, fcode, rank, formal_score, rank_score FROM screen_pick"
                     " WHERE run_id=? ORDER BY board, rank", (run_id,)).fetchall()
by_board = {}
for p in picks:
    by_board.setdefault(p["board"], []).append(p)

m = {}
for r in conn.execute(
        "SELECT fcode, annual_dec, vol_dec, mdd_dec, sharpe, sortino, calmar_dec,"
        " positive_ratio_pct, n_obs, return_basis FROM fund_metric"
        " WHERE period_days=365 AND formula_contract=?", (FORMULA,)):
    m[r["fcode"]] = dict(r)
style = {r[0]: r[1] for r in conn.execute("SELECT fcode, style_code FROM fund_style")}

def agg(codes):
    rows = [m[c] for c in codes if c in m]
    out = {"n": len(codes), "with_metric": len(rows)}
    for key in ("annual_dec", "vol_dec", "mdd_dec", "sharpe", "sortino", "calmar_dec",
                "positive_ratio_pct"):
        vals = [r[key] for r in rows if r[key] is not None]
        out["mean_" + key] = round(mean(vals), 6) if vals else None
    return out

pool_codes = list(m)
out = {"run_id": run_id, "generation": pub["generation"], "nav_as_of": pub["nav_as_of"],
       "formula_contract": FORMULA, "pool": agg(pool_codes), "boards": {}}
for board, rows in by_board.items():
    codes = [r["fcode"] for r in rows]
    st = {}
    for c in codes:
        s = style.get(c) or "unknown"
        st[s] = st.get(s, 0) + 1
    item = agg(codes)
    item["style_mix"] = dict(sorted(st.items(), key=lambda kv: -kv[1]))
    item["mean_formal_score"] = round(mean([r["formal_score"] for r in rows
                                            if r["formal_score"] is not None]), 4)
    item["mean_rank_score"] = round(mean([r["rank_score"] for r in rows
                                          if r["rank_score"] is not None]), 4)
    item["basis_mix"] = {}
    for c in codes:
        b = (m.get(c) or {}).get("return_basis") or "none"
        item["basis_mix"][b] = item["basis_mix"].get(b, 0) + 1
    out["boards"][board] = item

# 同一基金实体多份额占榜（按 family_id）
fam = {r[0]: r[1] for r in conn.execute(
    "SELECT fcode, family_id FROM fund_share_class WHERE family_id IS NOT NULL")}
dup = {}
for board, rows in by_board.items():
    seen = {}
    for r in rows:
        f = fam.get(r["fcode"])
        if not f:
            continue
        seen.setdefault(f, []).append(r["fcode"])
    dup[board] = {k: v for k, v in seen.items() if len(v) > 1}
out["same_family_in_board"] = {b: d for b, d in dup.items() if d}
print(json.dumps(out, ensure_ascii=False, indent=1))

# -*- coding: utf-8 -*-
"""Q2/Q3/Q4 最小复现：部分关键阈值为空时 usable_thresholds / freeze_thresholds /
load_frozen / apply_dynamic / dynamic_gate 的实际行为。

只读：全部在 sqlite3 :memory: 上跑，不碰生产库。容器内执行：
  docker compose exec -T api python - < audit/2026-12-api-audit/stage4/threshold_repro.py
"""
import json, sqlite3, sys

from fundana.screen import engine as E
from fundana.screen import thresholds as T

DDL = """
CREATE TABLE screen_batch(
  batch_id TEXT PRIMARY KEY, profile TEXT NOT NULL, anchor_business_date TEXT NOT NULL,
  config_hash TEXT NOT NULL, formula_contract TEXT NOT NULL, frozen_at TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'frozen', note TEXT, screen_contract TEXT, baseline_run_id TEXT);
CREATE TABLE screen_threshold(
  batch_id TEXT NOT NULL, scope TEXT NOT NULL, metric TEXT NOT NULL,
  enter_value REAL, exit_value REAL, n INTEGER, quantile REAL, created_at TEXT NOT NULL,
  PRIMARY KEY(batch_id, scope, metric));
"""

def newdb():
    con = sqlite3.connect(":memory:")
    con.row_factory = sqlite3.Row
    con.executescript(DDL)
    return con

def mother(n, style="bond_pure", fee=0.5):
    out = []
    for i in range(n):
        out.append({
            "fcode": "%06d" % i, "style_code": style,
            "cost_1y_pct": fee,
            "metrics": {365: {"annual_dec": 0.030 + i * 1e-4, "sharpe": 1.5 + i * 1e-3,
                              "sortino": 6.0, "calmar_dec": 8.0,
                              "non_negative_ratio_pct": 60.0}},
        })
    return out

def scores_of(ms, comp=65.0):
    return {c["fcode"]: {"composite": comp} for c in ms}

def cand(code="000001", style="bond_pure", fee=0.5, annual=0.030, sharpe=1.5, nn=60.0):
    return {"fcode": code, "style_code": style, "cost_1y_pct": fee,
            "metrics": {365: {"annual_dec": annual, "sharpe": sharpe, "sortino": 6.0,
                              "calmar_dec": 8.0, "non_negative_ratio_pct": nn}}}

def line(tag, **kw):
    print("[%s] %s" % (tag, json.dumps(kw, ensure_ascii=False, sort_keys=True)))

print("== 0. 阈值键集合（usable_thresholds 实际扫的键） ==")
full = E.dynamic_thresholds(mother(20), scores_of(mother(20)))
g = full["global"]
line("keys", all_keys=sorted(g.keys()),
     scanned=sorted([k for k in g if k != "n" and not k.endswith("_exit")]),
     quantile_keys=sorted(E._QUANTILE_BY_KEY.keys()),
     contract=T.SCREEN_CONTRACT, min_style_n=T.DYNAMIC_MIN_STYLE_N,
     gate_rule=T.DYNAMIC_GATE_RULE, gate_k=T.DYNAMIC_MIN_DIMENSIONS_PASSED)

print("\n== 1. 空母体：n=0 且 7 键全 NULL ==")
empty = E.dynamic_thresholds([], {})
line("empty", n=empty["global"]["n"],
     null_keys=sorted([k for k in empty["global"] if k != "n" and not k.endswith("_exit")
                       and empty["global"][k] is None]),
     usable=E.usable_thresholds(empty))

print("\n== 2. 完整母体：usable=True，冻结后 load_frozen 可读回 ==")
con = newdb()
line("full_usable", usable=E.usable_thresholds(full))
n_written = E.freeze_thresholds(con, "b-full", full, "2026-12-04", "cfghash",
                                "fundana-risk-2026.11.6", None, None)
back = E.load_frozen(con, "b-full")
line("full_frozen", rows=n_written, loaded=back is not None,
     fee=back["global"]["fee_max_pct"], n=back["global"]["n"])

print("\n== 3. 部分关键阈值缺失（只缺 fee）：usable 仍为 True，且被冻结 ==")
part = json.loads(json.dumps(full))
part["global"]["fee_max_pct"] = None
part["global"]["fee_max_pct_exit"] = None
line("partial_usable", usable=E.usable_thresholds(part),
     null_keys=[k for k in part["global"] if k != "n" and not k.endswith("_exit")
                and part["global"][k] is None])
con3 = newdb()
n3 = E.freeze_thresholds(con3, "b-part", part, "2026-12-04", "cfghash",
                         "fundana-risk-2026.11.6", None, None)
rows = [dict(r) for r in con3.execute(
    "SELECT scope, metric, enter_value FROM screen_threshold WHERE batch_id='b-part'"
    " ORDER BY scope, metric")]
line("partial_frozen", rows=n3, fee_rows=[r for r in rows if r["metric"] == "fee_max_pct"])
b3 = E.load_frozen(con3, "b-part")
line("partial_loaded", loaded=b3 is not None, fee=b3["global"]["fee_max_pct"])

print("\n== 4. 缺 fee 阈值 + 费率严重超标：门仍然放行（维度被静默丢弃） ==")
sc = {"composite": 65.0}
# 用没有自己风格 scope 的 bond_short，强制走 global；其余 5 维全部达标，只有费率离谱
bad_fee = cand(style="bond_short", fee=5.0, annual=0.05, sharpe=2.0, nn=95.0)
chk = E.apply_dynamic(bad_fee, sc, b3)
gate, fails, ok_n = E.dynamic_gate(chk, T.DYNAMIC_GATE_RULE, T.DYNAMIC_MIN_DIMENSIONS_PASSED)
line("fee_missing_gate", fee_value=chk["fee"]["value"], fee_bound=chk["fee"]["max"],
     fee_pass=chk["fee"]["pass"], fee_reason=chk["fee"]["reason"],
     composite_pass=chk["composite"]["pass"], gate_pass=gate, fails=fails, ok_n=ok_n,
     verdict="费率维度失效但基金仍入选" if gate else "被拦")

print("\n== 5. 缺 composite_min（其余非空）：usable 仍 True，但全盘归零 ==")
part2 = json.loads(json.dumps(full))
part2["global"]["composite_min"] = None
part2["global"]["composite_min_exit"] = None
line("comp_null_usable", usable=E.usable_thresholds(part2))
con5 = newdb()
E.freeze_thresholds(con5, "b-part2", part2, "2026-12-04", "cfghash",
                    "fundana-risk-2026.11.6", None, None)
b5 = E.load_frozen(con5, "b-part2")
chk5 = E.apply_dynamic(cand(style="bond_short"), {"composite": 99.0}, b5)
gate5, fails5, ok5 = E.dynamic_gate(chk5, T.DYNAMIC_GATE_RULE, T.DYNAMIC_MIN_DIMENSIONS_PASSED)
line("comp_null_gate", loaded=b5 is not None, composite_bound=chk5["composite"]["min"],
     composite_pass=chk5["composite"]["pass"], reason=chk5["composite"]["reason"],
     gate_pass=gate5, fails=fails5, ok_n=ok5)

print("\n== 6. 全 NULL 但 n>0 的伪造批次：load_frozen 的守卫能否挡住 ==")
con6 = newdb()
now = "2026-12-08T07:32:26+08:00"
con6.execute("INSERT INTO screen_batch VALUES('b-null','bond_v1','2026-12-04','h','c',?,"
             "'frozen',NULL,'screen-bond-v11-2026.12.7',NULL)", (now,))
con6.executemany(
    "INSERT INTO screen_threshold VALUES('b-null','global',?,NULL,NULL,0,?,?)",
    [(m, 0.5, now) for m in E._QUANTILE_BY_KEY])
line("all_null_n0", rows=7, loaded=E.load_frozen(con6, "b-null") is not None)
con6.execute("DELETE FROM screen_threshold WHERE batch_id='b-null'")
con6.executemany(
    "INSERT INTO screen_threshold VALUES('b-null','global',?,NULL,NULL,120,?,?)",
    [(m, 0.5, now) for m in E._QUANTILE_BY_KEY])
line("all_null_n120", rows=7, loaded=E.load_frozen(con6, "b-null") is not None)

print("\n== 7. n 的门槛：n=0 直接不可用；n=1 无下限检查 ==")
n0 = json.loads(json.dumps(full)); n0["global"]["n"] = 0
n1 = E.dynamic_thresholds(mother(1), scores_of(mother(1)))
line("n_gate", n0_usable=E.usable_thresholds(n0), n1_n=n1["global"]["n"],
     n1_usable=E.usable_thresholds(n1), n1_composite=n1["global"]["composite_min"])

print("\n== 8. 小样本风格（<15）不写行：load_frozen 视同 fallback ==")
small = mother(20) + mother(9, style="bond_cash_enhanced")
sm = E.dynamic_thresholds(small, scores_of(small))
con8 = newdb()
w8 = E.freeze_thresholds(con8, "b-mix", sm, "2026-12-04", "h", "fc", None, None)
b8 = E.load_frozen(con8, "b-mix")
line("style_fallback", written_rows=w8,
     scopes=[dict(r)["scope"] for r in con8.execute(
         "SELECT DISTINCT scope FROM screen_threshold WHERE batch_id='b-mix'")],
     by_style=sorted(b8["by_style"].keys()),
     small_style_written=("bond_cash_enhanced" in b8["by_style"]))
print("\n== 9. 决定性检验：7 个阈值键全 NULL 但 n=100，usable 是否为 True ==")
allnull = {"by_style": {}, "global": {"n": 100}}
for k in E._QUANTILE_BY_KEY:
    allnull["global"][k] = None
    allnull["global"][k + "_exit"] = None
allnull["global"].update({"composite_q70_raw": None, "composite_floor": 62.0,
                          "dynamic_inactive": False, "style_floor": {"annual": 2.0}})
line("allnull_n100", scanned=sorted([k for k in allnull["global"]
                                     if k != "n" and not k.endswith("_exit")]),
     non_null_scanned=sorted([k for k, v in allnull["global"].items()
                              if k != "n" and not k.endswith("_exit") and v is not None]),
     usable=E.usable_thresholds(allnull))
con9 = newdb()
w9 = E.freeze_thresholds(con9, "b-allnull", allnull, "2026-12-04", "h", "fc", None, None)
line("allnull_frozen", written_rows=w9,
     loaded=E.load_frozen(con9, "b-allnull") is not None,
     n_in_db=[dict(r)["n"] for r in con9.execute(
         "SELECT DISTINCT n FROM screen_threshold WHERE batch_id='b-allnull'")])
print("\nDONE")

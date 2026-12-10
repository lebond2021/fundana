"""容差影子测试（第三阶段 §二.1）：只读，不写库。

背景：第二轮 integration_audit_v2.md §6.2 出现"新规则更严但通过数更多"的矛盾，
原因是两个数字来自不同样本集合（库里 status='pass' 计数 vs 按 delta 套规则计数）。
本脚本在同一行集上、按同一口径重算，并把「日期是否对齐」作为独立维度分开统计。

集合定义（全部可复现，不靠数值猜日期）：
  ALL         nav_cross_check 中 field='unit_nav' 且 value_a/value_b 均非空
  SAME_DAY    该 (fcode, business_date) 存在 field='nav_date' 且 status='pass' 的行
              —— 两侧自报日期完全一致，数值才真正可比
  SAME_DAY_CROSS  SAME_DAY 中排除同源对（em_status_snapshot × em_nav_snapshot）

规则（rel = |a-b| / |b|，与 validate/cross.py:compare 完全一致）：
  R0 现行  d <= 0.001  or rel <= 0.01
  R1 候选  d <= 0.0005 or (rel <= 0.001 and d <= 0.002)
  R2 纯绝对 d <= 0.001
  R3 纯绝对 d <= 0.0005
  R4 推荐 三档：pass = R1；soft = 落在 R0 内但不在 R1 内（容差内但不算 pass）；
          mismatch = 连 R0 都不满足。mismatch 数与 R0 完全相同（R4 不放松任何判定），
          但 pass 数降到 R1 水平，中间带可计数、可监控。
"""
import json
import os
import sqlite3
import sys

DB = os.environ.get("FUNDANA_DB", "/app/var/db/fundana.db")
SAME_SOURCE = {"em_status_snapshot|em_nav_snapshot", "em_nav_snapshot|em_status_snapshot"}


def pair_kind(a, b):
    if a == b or (a, b) in (("em_status_snapshot", "em_nav_snapshot"),
                            ("em_nav_snapshot", "em_status_snapshot")):
        return "same_source"
    return "cross_source"


def rule_r0(d, rel):
    return d <= 0.001 or (rel is not None and rel <= 0.01)


def rule_r1(d, rel):
    return d <= 0.0005 or (rel is not None and rel <= 0.001 and d <= 0.002)


def rule_r2(d, rel):
    return d <= 0.001


def rule_r3(d, rel):
    return d <= 0.0005


def tier_r4(d, rel):
    """三档判定：'pass' | 'soft' | 'mismatch'。"""
    if rule_r1(d, rel):
        return "pass"
    if rule_r0(d, rel):
        return "soft"
    return "mismatch"


RULES = {"R0_current": rule_r0, "R1_candidate": rule_r1,
         "R2_abs_0.001": rule_r2, "R3_abs_0.0005": rule_r3}


def quantiles(vals):
    if not vals:
        return {}
    vals = sorted(vals)
    def q(p):
        i = min(len(vals) - 1, max(0, int(round(p * (len(vals) - 1)))))
        return vals[i]
    return {"n": len(vals), "p50": q(0.50), "p90": q(0.90), "p99": q(0.99),
            "max": vals[-1], "mean": round(sum(vals) / len(vals), 8)}


def main():
    conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
    conn.row_factory = sqlite3.Row
    cols = {r[1] for r in conn.execute("PRAGMA table_info(nav_cross_check)")}
    mig = None
    try:
        mig = conn.execute("SELECT MAX(version) FROM schema_migration").fetchone()[0]
    except sqlite3.Error:
        pass

    # SAME_DAY：以 nav_date 行 status='pass' 为结构性判据
    same_day_keys = set()
    for r in conn.execute(
            "SELECT fcode, business_date FROM nav_cross_check"
            " WHERE field='nav_date' AND status='pass'"):
        same_day_keys.add((r[0], r[1]))

    rows = []
    for r in conn.execute(
            "SELECT business_date, fcode, source_a, source_b, status, value_a, value_b,"
            " delta_abs, delta_rel FROM nav_cross_check"
            " WHERE field='unit_nav' AND value_a IS NOT NULL AND value_b IS NOT NULL"):
        a, b = float(r["value_a"]), float(r["value_b"])
        d = abs(a - b)
        rel = (d / abs(b)) if b else None
        kind = pair_kind(r["source_a"], r["source_b"])
        # check_sample 的行天生同日（日期 d 取自本地，两源都按 d 取数），
        # 但它不写 nav_date 行，所以必须按来源对单独识别，否则跨源集恒为空。
        sampled = (r["source_a"] == "em_pzd" and r["source_b"] in ("dj_nav", "em_lsjz"))
        rows.append({"bd": r["business_date"], "code": r["fcode"], "kind": kind,
                     "pair": "%s×%s" % (r["source_a"], r["source_b"]),
                     "status": r["status"], "d": d, "rel": rel,
                     "sampled": sampled,
                     "same_day": sampled or (r["fcode"], r["business_date"]) in same_day_keys})

    total_rows = conn.execute(
        "SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'").fetchone()[0]
    null_rows = conn.execute(
        "SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'"
        " AND (value_a IS NULL OR value_b IS NULL)").fetchone()[0]

    sets = {
        "ALL": rows,
        "SAME_DAY": [r for r in rows if r["same_day"]],
        "SAME_DAY_CROSS": [r for r in rows if r["same_day"] and r["kind"] == "cross_source"],
    }
    out = {"db": DB, "schema_max_version": mig, "has_pair_kind_column": "pair_kind" in cols,
           "unit_nav_rows": total_rows, "comparable_rows": len(rows),
           "null_value_rows": null_rows,
           "stored_pass_rows": conn.execute(
               "SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'"
               " AND status='pass'").fetchone()[0],
           "same_day_keys": len(same_day_keys), "sets": {}, "pairs": {},
           "distribution": {}}

    for name, rs in sets.items():
        block = {"rows": len(rs)}
        for rname, fn in RULES.items():
            block[rname] = sum(1 for r in rs if fn(r["d"], r["rel"]))
        # 通过途径拆分（R0 / R1）
        block["R0_abs_only"] = sum(1 for r in rs if r["d"] <= 0.001)
        block["R0_rel_only"] = sum(1 for r in rs if r["d"] > 0.001 and r["rel"] is not None
                                   and r["rel"] <= 0.01)
        block["R1_abs_only"] = sum(1 for r in rs if r["d"] <= 0.0005)
        block["R1_rel_only"] = sum(1 for r in rs if r["d"] > 0.0005 and r["rel"] is not None
                                   and r["rel"] <= 0.001 and r["d"] <= 0.002)
        block["R1_pass_not_R0"] = sum(1 for r in rs
                                      if rule_r1(r["d"], r["rel"]) and not rule_r0(r["d"], r["rel"]))
        block["R0_pass_not_R1"] = sum(1 for r in rs
                                      if rule_r0(r["d"], r["rel"]) and not rule_r1(r["d"], r["rel"]))
        block["R0_mismatch"] = block["rows"] - block["R0_current"]
        block["R1_mismatch"] = block["rows"] - block["R1_candidate"]
        tiers = {"pass": 0, "soft": 0, "mismatch": 0}
        for r in rs:
            tiers[tier_r4(r["d"], r["rel"])] += 1
        block["R4_tiers"] = tiers
        out["sets"][name] = block

    # 按 pair 拆分（SAME_DAY）
    pairs = {}
    for r in sets["SAME_DAY"]:
        p = pairs.setdefault(r["pair"], {"kind": r["kind"], "rows": 0, "R0": 0, "R1": 0,
                                         "rel_only_R0": 0, "R0_mismatch": 0, "R1_mismatch": 0})
        p["rows"] += 1
        p["R0"] += 1 if rule_r0(r["d"], r["rel"]) else 0
        p["R1"] += 1 if rule_r1(r["d"], r["rel"]) else 0
        p["rel_only_R0"] += 1 if (r["d"] > 0.001 and r["rel"] is not None
                                  and r["rel"] <= 0.01) else 0
        t = tier_r4(r["d"], r["rel"])
        p["R4_pass"] = p.get("R4_pass", 0) + (1 if t == "pass" else 0)
        p["R4_soft"] = p.get("R4_soft", 0) + (1 if t == "soft" else 0)
    for p in pairs.values():
        p["R0_mismatch"] = p["rows"] - p["R0"]
        p["R1_mismatch"] = p["rows"] - p["R1"]
    out["pairs"] = pairs

    # 分布：同日跨源 / 同日同源 分别给分位，作为阈值依据
    for name, rs in (("same_day_cross", sets["SAME_DAY_CROSS"]),
                     ("same_day_same_source",
                      [r for r in sets["SAME_DAY"] if r["kind"] == "same_source"])):
        out["distribution"][name] = {
            "delta_abs": quantiles([r["d"] for r in rs]),
            "delta_rel": quantiles([r["rel"] for r in rs if r["rel"] is not None]),
            "nonzero_rows": sum(1 for r in rs if r["d"] > 0),
        }

    # 未对齐行（不可比）单独披露，绝不进 mismatch 分母
    out["sampled_rows"] = sum(1 for r in rows if r["sampled"])
    out["unaligned"] = {"rows": len(rows) - len(sets["SAME_DAY"]),
                        "note": "无同日 nav_date pass 行：日期未对齐，不参与数值容差判定"}
    out["verdict"] = {
        "subset_holds": out["sets"]["ALL"]["R1_pass_not_R0"] == 0,
        "contradiction_cause": "旧报告的 184,835 取自 status='pass' 计数（同日集），"
                               "185,948 取自按 delta 套新规则的全行计数，样本集合不同。",
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    print()


if __name__ == "__main__":
    main()

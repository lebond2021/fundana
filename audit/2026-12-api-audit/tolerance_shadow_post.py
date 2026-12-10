"""容差影子测试（post-fix）：在隔离回放库上按新语义重算，输出与 tolerance_shadow.py 同构。

差异只在「同日」的判据：
  pre-fix  tolerance_shadow.py 用 nav_date 行 status='pass' 作结构性判据（旧代码不写 pair_kind/basis）
  post-fix 本脚本直接用新代码写进 nav_cross_check 的 pair_kind / basis 字段：
           basis='same_day' 才算日期对齐；pair_kind 区分同源 / 跨源
这样「日期错位」不再靠数值猜，也不再把同源中间态混进跨源统计。

只读，不写库。用法（容器内）：
    docker run --rm -v fundana-replay-var:/app/var --entrypoint python fundana:replay \
        -c "import sys; sys.path.insert(0,'/app'); exec(open('/out/tolerance_shadow_post.py').read())" \
        > tolerance_validation_raw_postfix.json
或宿主机：
    .venv/Scripts/python.exe audit/2026-12-api-audit/tolerance_shadow_post.py > ...json
"""
import json
import os
import sqlite3
import sys

DB = os.environ.get("FUNDANA_DB", "/app/var/db/fundana.db")

RULES = {
    "R0_current": lambda d, rel: d <= 0.001 or (rel is not None and rel <= 0.01),
    "R1_candidate": lambda d, rel: d <= 0.0005 or (rel is not None and rel <= 0.001 and d <= 0.002),
    "R2_abs_0.001": lambda d, rel: d <= 0.001,
    "R3_abs_0.0005": lambda d, rel: d <= 0.0005,
}


def tier_r4(d, rel):
    if RULES["R1_candidate"](d, rel):
        return "pass"
    if RULES["R0_current"](d, rel):
        return "soft"
    return "mismatch"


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

    rows = []
    for r in conn.execute(
            "SELECT business_date, fcode, source_a, source_b, status, value_a, value_b,"
            " delta_abs, delta_rel, pair_kind, basis FROM nav_cross_check"
            " WHERE field='unit_nav' AND value_a IS NOT NULL AND value_b IS NOT NULL"
            " AND pair_kind IS NOT NULL"):
        a, b = float(r["value_a"]), float(r["value_b"])
        d = abs(a - b)
        rel = (d / abs(b)) if b else None
        rows.append({"bd": r["business_date"], "code": r["fcode"],
                     "kind": r["pair_kind"], "basis": r["basis"],
                     "pair": "%s×%s" % (r["source_a"], r["source_b"]),
                     "status": r["status"], "d": d, "rel": rel,
                     "same_day": r["basis"] == "same_day"})

    sets = {
        "ALL": rows,
        "SAME_DAY": [r for r in rows if r["same_day"]],
        "SAME_DAY_CROSS": [r for r in rows if r["same_day"] and r["kind"] == "cross_source"],
    }
    out = {
        "db": DB,
        "schema_max_version": mig,
        "has_pair_kind_column": "pair_kind" in cols,
        "measurement": "post_fix",
        "unit_nav_rows": conn.execute(
            "SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'").fetchone()[0],
        "comparable_rows": len(rows),
        "null_value_rows": conn.execute(
            "SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'"
            " AND (value_a IS NULL OR value_b IS NULL)").fetchone()[0],
        "stored_pass_rows": conn.execute(
            "SELECT COUNT(*) FROM nav_cross_check WHERE field='unit_nav'"
            " AND status='pass'").fetchone()[0],
        "same_day_keys": sum(1 for r in rows if r["same_day"]),
        "sets": {}, "pairs": {}, "distribution": {},
        "status_by_basis": {},
        "date_buckets": {},
    }

    for name, rs in sets.items():
        block = {"rows": len(rs)}
        for rname, fn in RULES.items():
            block[rname] = sum(1 for r in rs if fn(r["d"], r["rel"]))
        block["R0_abs_only"] = sum(1 for r in rs if r["d"] <= 0.001)
        block["R0_rel_only"] = sum(1 for r in rs if r["d"] > 0.001 and r["rel"] is not None
                                   and r["rel"] <= 0.01)
        block["R1_abs_only"] = sum(1 for r in rs if r["d"] <= 0.0005)
        block["R1_rel_only"] = sum(1 for r in rs if r["d"] > 0.0005 and r["rel"] is not None
                                   and r["rel"] <= 0.001 and r["d"] <= 0.002)
        block["R1_pass_not_R0"] = sum(1 for r in rs
                                      if RULES["R1_candidate"](r["d"], r["rel"])
                                      and not RULES["R0_current"](r["d"], r["rel"]))
        block["R0_pass_not_R1"] = sum(1 for r in rs
                                      if RULES["R0_current"](r["d"], r["rel"])
                                      and not RULES["R1_candidate"](r["d"], r["rel"]))
        block["R0_mismatch"] = block["rows"] - block["R0_current"]
        block["R1_mismatch"] = block["rows"] - block["R1_candidate"]
        tiers = {"pass": 0, "soft": 0, "mismatch": 0}
        for r in rs:
            tiers[tier_r4(r["d"], r["rel"])] += 1
        block["R4_tiers"] = tiers
        out["sets"][name] = block

    pairs = {}
    for r in sets["SAME_DAY"]:
        p = pairs.setdefault(r["pair"], {"kind": r["kind"], "rows": 0, "R0": 0, "R1": 0,
                                         "rel_only_R0": 0, "R0_mismatch": 0, "R1_mismatch": 0})
        p["rows"] += 1
        p["R0"] += 1 if RULES["R0_current"](r["d"], r["rel"]) else 0
        p["R1"] += 1 if RULES["R1_candidate"](r["d"], r["rel"]) else 0
        p["rel_only_R0"] += 1 if (r["d"] > 0.001 and r["rel"] is not None
                                  and r["rel"] <= 0.01) else 0
        t = tier_r4(r["d"], r["rel"])
        p["R4_pass"] = p.get("R4_pass", 0) + (1 if t == "pass" else 0)
        p["R4_soft"] = p.get("R4_soft", 0) + (1 if t == "soft" else 0)
    for p in pairs.values():
        p["R0_mismatch"] = p["rows"] - p["R0"]
        p["R1_mismatch"] = p["rows"] - p["R1"]
    out["pairs"] = pairs

    for name, rs in (("same_day_cross", sets["SAME_DAY_CROSS"]),
                     ("same_day_same_source",
                      [r for r in sets["SAME_DAY"] if r["kind"] == "same_source"])):
        out["distribution"][name] = {
            "delta_abs": quantiles([r["d"] for r in rs]),
            "delta_rel": quantiles([r["rel"] for r in rs if r["rel"] is not None]),
            "nonzero_rows": sum(1 for r in rs if r["d"] > 0),
        }

    for r in conn.execute(
            "SELECT pair_kind, basis, status, COUNT(*) AS n FROM nav_cross_check"
            " WHERE field='unit_nav' AND pair_kind IS NOT NULL"
            " GROUP BY pair_kind, basis, status ORDER BY pair_kind, basis, status"):
        key = "%s/%s" % (r["pair_kind"], r["basis"])
        out["status_by_basis"].setdefault(key, {})[r["status"]] = r["n"]
    for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM nav_cross_check"
            " WHERE field='unit_nav' AND pair_kind IS NOT NULL"
            " AND status IN ('date_shift','stale','undetermined','soft_lag','date_lag')"
            " GROUP BY status"):
        out["date_buckets"][r["status"]] = r["n"]

    out["sampled_rows"] = sum(1 for r in rows if r["pair"].startswith("em_pzd×"))
    out["unaligned"] = {"rows": len(rows) - len(sets["SAME_DAY"]),
                        "note": "basis != 'same_day'：日期未对齐，不进 mismatch 分母"}
    out["verdict"] = {
        "subset_holds": out["sets"]["ALL"]["R1_pass_not_R0"] == 0,
        "same_day_definition": "basis='same_day'（新代码按两侧自报日期严格对齐后写入）",
        "scope": "仅统计 pair_kind 非空的新语义行（回放当天写入），不含历史旧行",
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=2, sort_keys=True)
    print()


if __name__ == "__main__":
    main()

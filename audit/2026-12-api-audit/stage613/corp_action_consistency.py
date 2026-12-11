#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""Stage 6.13 · 分红与库内净值的一致性校验（corp_action_consistency.json）

只读库内净值（docker exec -i fundana-api python - + sqlite3 URI mode=ro），
对 dividend_evidence_v2.json 里每条 announcement 记录，比较除息日前后
unit_nav / acc_nav 的变化，检验恒等式：

    Δacc − Δnav ≈ 每份分红

累计净值不受分红影响，单位净值在除息日被扣减分红，因此两者之差应等于
每份分红。实测库内 acc_nav 就是「unit_nav + 累计分红」，19 个可算样本里
18 个 diff 与公告每份金额精确相等（6 位小数），故不做当日收益修正；
residual = (Δacc − Δnav) − 每份分红，|residual| ≤ 容差即通过。

明确声明：这只是**内部一致性校验**，不是公告级证明——它证明库内净值与公告
金额彼此自洽，不能替代公告原件本身。

用法： .venv/Scripts/python.exe corp_action_consistency.py
"""
from __future__ import annotations

import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from ca_nav import nav_window  # noqa: E402

TOL = 0.0002          # 元/份；净值 4 位小数与公告 4 位小数的量化误差上限量级
DISCLAIMER = "内部一致性校验，不是公告级证明"


def main():
    doc = json.loads((HERE / "dividend_evidence_v2.json").read_text(encoding="utf-8"))
    anns = [r for r in doc["records"] if r["evidence_level"] == "announcement"]
    items = []
    for r in anns:
        fcode = r["fcode"]
        ex = r["ex_date"]
        per_share = r["amount_per_share"]
        it = {"fcode": fcode, "name": r["name"],
              "ann_id": (r["announcement"] or {}).get("ann_id"),
              "record_date": r["record_date"], "ex_date": ex, "pay_date": r["pay_date"],
              "amount_per_10": (r["amount_original"] or {}).get("value"),
              "amount_per_share": per_share}
        w = nav_window(fcode, ex)
        if not w["available"]:
            it.update({"available": False, "within_tolerance": None,
                       "note": "除息日前后净值不足：%s" % w["note"]})
            items.append(it)
            continue
        p, q = w["prev"], w["post"]
        d_acc = round(q["acc_nav"] - p["acc_nav"], 6)
        d_nav = round(q["unit_nav"] - p["unit_nav"], 6)
        diff = round(d_acc - d_nav, 6)
        g = q.get("growth_pct")
        g = (g / 100.0) if g is not None else None
        carry = round(p["acc_nav"] - p["unit_nav"], 6)
        residual = round(diff - per_share, 6)
        it.update({
            "available": True,
            "prev": {"nav_date": p["nav_date"], "unit_nav": p["unit_nav"], "acc_nav": p["acc_nav"]},
            "post": {"nav_date": q["nav_date"], "unit_nav": q["unit_nav"], "acc_nav": q["acc_nav"]},
            "delta_nav": d_nav, "delta_acc": d_acc, "delta_acc_minus_nav": diff,
            "daily_return": (round(g, 8) if g is not None else None),
            "carry_acc_minus_unit_prev": carry,
            "residual": residual,
            "abs_residual": abs(residual),
            "within_tolerance": abs(residual) <= TOL,
            "note": DISCLAIMER,
        })
        items.append(it)

    # 额外抽查：v2 每只基金最多 2 条记录，第 3 新的公告不进记录集，
    # 但仍按同一恒等式抽查，避免「只挑能过的两条」。
    extra = []
    for fcode, ex, per10 in (("290009", "2023-11-23", 0.574),):
        w = nav_window(fcode, ex)
        if not w["available"]:
            continue
        p, q = w["prev"], w["post"]
        d_acc = round(q["acc_nav"] - p["acc_nav"], 6)
        d_nav = round(q["unit_nav"] - p["unit_nav"], 6)
        diff = round(d_acc - d_nav, 6)
        per = round(per10 / 10.0, 6)
        extra.append({
            "fcode": fcode, "ex_date": ex, "amount_per_10": per10, "amount_per_share": per,
            "prev": {"nav_date": p["nav_date"], "unit_nav": p["unit_nav"], "acc_nav": p["acc_nav"]},
            "post": {"nav_date": q["nav_date"], "unit_nav": q["unit_nav"], "acc_nav": q["acc_nav"]},
            "delta_nav": d_nav, "delta_acc": d_acc, "delta_acc_minus_nav": diff,
            "residual": round(diff - per, 6),
            "within_tolerance": abs(round(diff - per, 6)) <= TOL,
            "note": "不在 v2 记录集内（每只上限 2 条，该次为第 3 新）；额外抽查用，结论同上口径",
        })

    avail = [x for x in items if x["available"]]
    passed = [x for x in avail if x["within_tolerance"]]
    out = {
        "schema": "corp_action_consistency",
        "stage": "6.13",
        "generated_at": datetime.now(timezone(timedelta(hours=8))).isoformat(timespec="seconds"),
        "disclaimer": DISCLAIMER,
        "disclaimer_detail": (
            "本文件只验证「库内 unit_nav/acc_nav 的变化」与「公告金额」彼此自洽；"
            "公告级证明由 dividend_evidence_v2.json 里的 PDF 原件 + sha256 承担。"
            "净值取自只读库 fundana.db（sqlite3 URI mode=ro），未做任何写入。"),
        "identity": "Δacc − Δnav ≈ 每份分红（residual = diff − per_share）",
        "tolerance": {"absolute_cny_per_share": TOL,
                      "rationale": "净值与公告金额都是 4 位小数，量化误差上限量级 2e-4 元/份"},
        "items": items,
        "extra_probes": extra,
        "summary": {
            "announcement_records": len(items),
            "nav_window_available": len(avail),
            "nav_window_unavailable": len(items) - len(avail),
            "within_tolerance": len(passed),
            "outside_tolerance": len(avail) - len(passed),
            "unavailable": [x["fcode"] + "@" + str(x["ex_date"]) for x in items if not x["available"]],
            "outside": [x["fcode"] + "@" + str(x["ex_date"]) for x in avail if not x["within_tolerance"]],
            "extra_probes": len(extra),
            "extra_probes_outside": [x["fcode"] + "@" + str(x["ex_date"])
                                     for x in extra if not x["within_tolerance"]],
        },
    }
    (HERE / "corp_action_consistency.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    for x in items:
        if not x["available"]:
            print("%s %s  UNAVAILABLE %s" % (x["fcode"], x["ex_date"], x["note"]))
            continue
        print("%s %-8s per=%8.6f dacc=%9.6f dnav=%9.6f diff=%9.6f resid=%+9.6f %s"
              % (x["fcode"], x["ex_date"], x["amount_per_share"], x["delta_acc"],
                 x["delta_nav"], x["delta_acc_minus_nav"],
                 x["residual"], "OK" if x["within_tolerance"] else "FAIL"))
    print(json.dumps(out["summary"], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Stage 6 缺口回补分析：用影子库里已采集的腾讯历史观测，回答「腾讯能补多少缺口」。

只读 stage6/prod_facts.json 与 stage6/shadow.db，不发新请求。
"""
from __future__ import annotations

import json
import sqlite3
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FACTS = HERE / "prod_facts.json"
SHADOW = HERE / "shadow.db"
OUT = HERE / "gap_backfill_result.json"


def load_obs(conn):
    rows = {}
    for code, d, unit, acc in conn.execute(
            "SELECT code, nav_date, unit_nav, acc_nav FROM nav_obs WHERE vendor='tencent'"):
        rows.setdefault(code, {})[d] = (unit, acc)
    return rows


def main() -> int:
    facts = json.loads(FACTS.read_text(encoding="utf-8"))
    conn = sqlite3.connect(str(SHADOW))
    obs = load_obs(conn)
    as_of = facts["nav_as_of"]
    canon = facts["canonical"]
    gaps = facts["gaps"]

    gaps_by_code = {}
    for g in gaps:
        gaps_by_code.setdefault(g["fcode"], []).append(g["gap_date"])

    report = {"as_of": as_of, "shadow_obs_codes": len(obs), "groups": {}}

    def code_facts(code):
        o = obs.get(code) or {}
        dates = sorted(o)
        return {
            "code": code,
            "canonical_date": (canon.get(code) or {}).get("nav_date"),
            "canonical_nav": (canon.get(code) or {}).get("unit_nav"),
            "tencent_rows": len(dates),
            "tencent_first": dates[0] if dates else None,
            "tencent_last": dates[-1] if dates else None,
            "tencent_has_as_of": as_of in o,
        }

    # 1) 应披露但当日缺净值
    grp = facts["sample"]["missing_on_as_of"]
    rows = [code_facts(r["fcode"]) for r in grp]
    for r in rows:
        r["fillable_today"] = bool(r["tencent_has_as_of"])
        r["canonical_stale_days"] = None
        if r["canonical_date"] and r["tencent_has_as_of"]:
            r["new_value"] = obs[r["code"]][as_of][0]
    report["groups"]["missing_on_as_of"] = {
        "n": len(rows),
        "fillable": sum(1 for r in rows if r["fillable_today"]),
        "no_tencent_data": sum(1 for r in rows if not r["tencent_rows"]),
        "rows": rows,
    }

    # 2) 从未取得净值
    grp = facts["sample"]["never_nav"]
    rows = [code_facts(r["fcode"]) for r in grp]
    for r in rows:
        r["backfillable"] = r["tencent_rows"] > 0
    report["groups"]["never_nav"] = {
        "n": len(rows),
        "backfillable": sum(1 for r in rows if r["backfillable"]),
        "no_data": sum(1 for r in rows if not r["tencent_rows"]),
        "rows": rows,
    }

    # 3) 历史缺口
    grp = facts["sample"]["historical_gap"]
    rows = []
    tot_gap = tot_covered = 0
    for r in grp:
        code = r["fcode"]
        want = gaps_by_code.get(code, [])
        o = obs.get(code) or {}
        covered = [d for d in want if d in o]
        tot_gap += len(want)
        tot_covered += len(covered)
        f = code_facts(code)
        f.update({"gap_dates": len(want), "covered": len(covered),
                  "uncovered": [d for d in want if d not in o][:10]})
        rows.append(f)
    report["groups"]["historical_gap"] = {
        "n": len(rows), "gap_dates": tot_gap, "covered": tot_covered,
        "cover_pct": round(100.0 * tot_covered / tot_gap, 2) if tot_gap else None,
        "codes_fully_covered": sum(1 for r in rows if r["gap_dates"] and r["covered"] == r["gap_dates"]),
        "rows": rows,
    }

    # 4) 新发现基金
    grp = facts["sample"]["new_fund"]
    rows = [code_facts(r["fcode"]) for r in grp]
    for r in rows:
        r["history_years"] = None
        if r["tencent_first"] and r["tencent_last"]:
            r["history_years"] = round(
                (int(r["tencent_last"][:4]) - int(r["tencent_first"][:4])), 2)
    report["groups"]["new_fund"] = {
        "n": len(rows),
        "with_history": sum(1 for r in rows if r["tencent_rows"]),
        "rows": rows,
    }

    # 5) 全样本同日一致率（按 latest_obs vs canonical，含 last nav 值比较）
    tot = same = diff = nodata = 0
    diffs = []
    for code in facts["codes"]:
        c = canon.get(code)
        o = obs.get(code) or {}
        if not c:
            continue
        tot += 1
        v = o.get(c["nav_date"])
        if v is None:
            nodata += 1
            continue
        if abs(v[0] - (c["unit_nav"] or 0)) <= 5e-4:
            same += 1
        else:
            diff += 1
            diffs.append({"code": code, "date": c["nav_date"],
                          "canonical": c["unit_nav"], "tencent": v[0]})
    report["value_agreement_on_canonical_date"] = {
        "compared": tot, "same": same, "diff": diff, "no_tencent_row": nodata,
        "same_pct": round(100.0 * same / (same + diff), 2) if (same + diff) else None,
        "diffs": diffs[:20],
    }

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, g in report["groups"].items():
        keys = {k: v for k, v in g.items() if k != "rows"}
        print(name, json.dumps(keys, ensure_ascii=False))
    print("value_agreement", json.dumps(
        {k: v for k, v in report["value_agreement_on_canonical_date"].items() if k != "diffs"},
        ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

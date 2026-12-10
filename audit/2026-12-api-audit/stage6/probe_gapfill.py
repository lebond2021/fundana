#!/usr/bin/env python3
"""Stage 6：用蛋卷 DJ-03 复核缺口样本，判断「现有渠道能否补上」。

回答两个问题：
  1) 应披露但当日缺净值的基金，蛋卷有没有 2026-12-08 的正式净值？
  2) historical_gap / never_nav 的缺口日期，蛋卷历史（page1 size=1000）覆盖多少？
原始响应落 evidence/DJ-03/，结构化结果写 gap_dj_result.json。
"""
from __future__ import annotations

import json
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from fundana.source6 import parsers6  # noqa: E402

HERE = Path(__file__).resolve().parent
EVID = HERE / "evidence" / "DJ-03"
OUT = HERE / "gap_dj_result.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fundana-stage6/1.0"


def fetch(code: str) -> bytes:
    url = "https://danjuanapp.com/djapi/fund/nav/history/%s?page=1&size=1000" % code
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://danjuanfunds.com/"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def main() -> int:
    facts = json.loads((HERE / "prod_facts.json").read_text(encoding="utf-8"))
    as_of = facts["nav_as_of"]
    gaps = {}
    for g in facts["gaps"]:
        gaps.setdefault(g["fcode"], []).append(g["gap_date"])

    groups = {k: [r["fcode"] for r in v] for k, v in facts["sample"].items() if k != "money_market"}
    EVID.mkdir(parents=True, exist_ok=True)
    report = {"as_of": as_of, "groups": {}, "requests": 0, "errors": []}
    cache = {}
    for name, codes in groups.items():
        rows = []
        for code in codes:
            if code not in cache:
                try:
                    body = fetch(code)
                    report["requests"] += 1
                    (EVID / ("DJ-03_%s.body" % code)).write_bytes(body)
                    obs = parsers6.parse_dj_history(body, code=code)
                    cache[code] = {o.nav_date: o.unit_nav for o in obs}
                except Exception as exc:  # noqa: BLE001
                    cache[code] = {}
                    report["errors"].append({"code": code, "error": "%s: %s" % (type(exc).__name__, exc)})
                time.sleep(0.6)
            d = cache[code]
            dates = sorted(d)
            want = gaps.get(code, [])
            covered = [x for x in want if x in d]
            rows.append({
                "code": code, "rows": len(dates),
                "first": dates[0] if dates else None, "last": dates[-1] if dates else None,
                "has_as_of": as_of in d, "value_as_of": d.get(as_of),
                "gap_dates": len(want), "gap_covered": len(covered),
            })
        report["groups"][name] = {
            "n": len(rows),
            "with_data": sum(1 for r in rows if r["rows"]),
            "has_as_of": sum(1 for r in rows if r["has_as_of"]),
            "gap_dates": sum(r["gap_dates"] for r in rows),
            "gap_covered": sum(r["gap_covered"] for r in rows),
            "rows": rows,
        }

    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, g in report["groups"].items():
        print(name, json.dumps({k: v for k, v in g.items() if k != "rows"}, ensure_ascii=False))
    print("requests", report["requests"], "errors", len(report["errors"]))
    for e in report["errors"][:5]:
        print("  err", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())

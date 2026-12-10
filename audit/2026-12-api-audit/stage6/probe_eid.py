#!/usr/bin/env python3
"""Stage 6：EID-01（证监会官方披露）作为正式净值争议复核渠道的可用性验证。

对缺口样本与同日样本查询 2026-12-01..2026-12-09 窗口，回答：
  1) 官方披露是否覆盖东财/蛋卷/腾讯都缺的当日净值？
  2) 同日数值与 canonical 是否逐位一致（能否做裁判）？
  3) 响应延迟、字段完整度（披露时间是否可取）。
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from fundana.source6 import parsers6  # noqa: E402

HERE = Path(__file__).resolve().parent
EVID = HERE / "evidence" / "EID-01"
OUT = HERE / "eid_result.json"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fundana-stage6/1.0"
H = {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html"}


def eid_url(code, start_date, end_date, start=0, length=50):
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", str(start)), ("iDisplayLength", str(length))]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"),
              ("fundType", ""), ("fundCompanyShortName", ""),
              ("fundCode", code), ("fundName", ""),
              ("startDate", start_date), ("endDate", end_date)]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


def main() -> int:
    facts = json.loads((HERE / "prod_facts.json").read_text(encoding="utf-8"))
    as_of = facts["nav_as_of"]
    canon = facts["canonical"]
    groups = {k: [r["fcode"] for r in v] for k, v in facts["sample"].items() if k != "money_market"}
    EVID.mkdir(parents=True, exist_ok=True)
    report = {"as_of": as_of, "window": ["2026-12-01", "2026-12-09"], "groups": {},
              "requests": 0, "errors": [], "timing": []}
    cache = {}
    for name, codes in groups.items():
        rows = []
        for code in codes:
            if code not in cache:
                url = eid_url(code, "2026-12-01", "2026-12-09")
                t0 = time.time()
                try:
                    req = urllib.request.Request(url, headers={**{"User-Agent": UA}, **H})
                    with urllib.request.urlopen(req, timeout=25) as resp:
                        body = resp.read()
                    ms = int((time.time() - t0) * 1000)
                    report["requests"] += 1
                    report["timing"].append(ms)
                    (EVID / ("EID-01_%s.body" % code)).write_bytes(body)
                    obs = parsers6.parse_eid_page(body, code=code)
                    cache[code] = ({o.nav_date: (o.unit_nav, o.acc_nav) for o in obs}, ms, len(body))
                except Exception as exc:  # noqa: BLE001
                    cache[code] = ({}, None, None)
                    report["errors"].append({"code": code, "error": "%s: %s" % (type(exc).__name__, exc)})
                time.sleep(6.0)
            d, ms, nbytes = cache[code]
            dates = sorted(d)
            c = canon.get(code) or {}
            rows.append({
                "code": code, "rows": len(dates),
                "first": dates[0] if dates else None, "last": dates[-1] if dates else None,
                "has_as_of": as_of in d,
                "value_as_of": d.get(as_of, (None, None))[0],
                "canonical_date": c.get("nav_date"), "canonical_nav": c.get("unit_nav"),
                "same_as_canonical": (
                    None if not c or c.get("nav_date") not in d
                    else abs(d[c["nav_date"]][0] - c["unit_nav"]) <= 5e-4),
                "ms": ms, "bytes": nbytes,
            })
        report["groups"][name] = {
            "n": len(rows), "with_data": sum(1 for r in rows if r["rows"]),
            "has_as_of": sum(1 for r in rows if r["has_as_of"]),
            "same_as_canonical": sum(1 for r in rows if r["same_as_canonical"]),
            "compared": sum(1 for r in rows if r["same_as_canonical"] is not None),
            "rows": rows,
        }
    t = sorted(report["timing"])
    report["timing_summary"] = {"n": len(t), "p50_ms": t[len(t) // 2] if t else None,
                                "p90_ms": t[int(len(t) * 0.9)] if t else None,
                                "max_ms": t[-1] if t else None}
    OUT.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for name, g in report["groups"].items():
        print(name, json.dumps({k: v for k, v in g.items() if k != "rows"}, ensure_ascii=False))
    print("requests", report["requests"], "errors", len(report["errors"]),
          "timing", json.dumps(report["timing_summary"], ensure_ascii=False))
    for e in report["errors"][:6]:
        print("  err", e)
    return 0


if __name__ == "__main__":
    sys.exit(main())

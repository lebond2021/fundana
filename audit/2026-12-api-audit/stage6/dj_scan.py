#!/usr/bin/env python3
"""Stage 6：用蛋卷 DJ-03 全量扫 never_nav 队列与 missing_on_as_of 抽样，量化增量覆盖。

只发 GET，不写任何生产库；原始响应落 evidence/DJ-03/，结果写 dj_scan_result.json。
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
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fundana-stage6/1.0"
AS_OF = "2026-12-08"


def fetch(code):
    url = "https://danjuanapp.com/djapi/fund/nav/history/%s?page=1&size=1000" % code
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Referer": "https://danjuanfunds.com/"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def scan(codes, tag):
    rows = []
    for code in codes:
        rec = {"code": code}
        try:
            body = fetch(code)
            (EVID / ("DJ-03_%s.body" % code)).write_bytes(body)
            obs = parsers6.parse_dj_history(body, code=code)
            d = {o.nav_date: o.unit_nav for o in obs}
            rec.update(rows=len(d), first=min(d) if d else None, last=max(d) if d else None,
                       has_as_of=AS_OF in d, value_as_of=d.get(AS_OF))
        except Exception as exc:  # noqa: BLE001
            rec.update(rows=0, error="%s: %s" % (type(exc).__name__, exc))
        rows.append(rec)
        time.sleep(0.7)
    return {"tag": tag, "n": len(rows),
            "with_data": sum(1 for r in rows if r["rows"]),
            "has_as_of": sum(1 for r in rows if r.get("has_as_of")),
            "rows": rows}


def main() -> int:
    codes = json.loads((HERE / "prod_codes.json").read_text(encoding="utf-8"))
    out = {"as_of": AS_OF,
           "never_nav": scan(codes["never_nav"], "never_nav"),
           "missing_on_as_of": scan(codes["missing_sample"], "missing_on_as_of")}
    (HERE / "dj_scan_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    for k in ("never_nav", "missing_on_as_of"):
        g = out[k]
        print(k, "n=%d with_data=%d has_as_of=%d" % (g["n"], g["with_data"], g["has_as_of"]))
    return 0


if __name__ == "__main__":
    sys.exit(main())

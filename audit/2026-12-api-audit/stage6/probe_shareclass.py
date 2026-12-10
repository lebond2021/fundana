#!/usr/bin/env python3
"""Stage 6：份额身份核验 —— 213907（后端）与 213007（A/B 前端）是否被各源区分。

后端代码是历史遗留份额，若数据源把它映射成前端份额，就会用错净值去「补缺口」。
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
EVID = HERE / "evidence" / "shareclass"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) fundana-stage6/1.0"
PAIR = [("213907", "后端"), ("213007", "前端A/B")]


def get(url, headers=None):
    req = urllib.request.Request(url, headers={**{"User-Agent": UA}, **(headers or {})})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def main() -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    out = {"pair": [], "notes": []}
    for code, role in PAIR:
        row = {"code": code, "role": role}
        # 蛋卷
        try:
            b = get("https://danjuanapp.com/djapi/fund/nav/history/%s?page=1&size=1000" % code,
                    {"Referer": "https://danjuanfunds.com/"})
            (EVID / ("DJ-03_%s.body" % code)).write_bytes(b)
            obs = parsers6.parse_dj_history(b, code=code)
            d = {o.nav_date: o.unit_nav for o in obs}
            row["danjuan"] = {"rows": len(d), "last": max(d) if d else None,
                              "last_nav": d.get(max(d)) if d else None,
                              "on_1208": d.get("2026-12-08")}
        except Exception as exc:  # noqa: BLE001
            row["danjuan"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
        time.sleep(1.0)
        # 腾讯实时
        try:
            b = get("https://qt.gtimg.cn/?q=jj%s" % code, {"Referer": "https://gu.qq.com/"})
            (EVID / ("TX-01_%s.body" % code)).write_bytes(b)
            obs = parsers6.parse_tx_jj(b, code=code)
            row["tencent"] = {"rows": len(obs), "last": obs[0].nav_date if obs else None,
                              "last_nav": obs[0].unit_nav if obs else None,
                              "name": obs[0].name if obs else None}
        except Exception as exc:  # noqa: BLE001
            row["tencent"] = {"error": "%s: %s" % (type(exc).__name__, exc)}
        time.sleep(1.0)
        out["pair"].append(row)
    # 判定：两代码在同一源上返回同一条序列 → 该源不区分份额
    a, b = out["pair"][0], out["pair"][1]
    dj_same = (a["danjuan"].get("rows") == b["danjuan"].get("rows")
               and a["danjuan"].get("on_1208") == b["danjuan"].get("on_1208"))
    tx_same = (a["tencent"].get("last_nav") == b["tencent"].get("last_nav")
               and a["tencent"].get("last") == b["tencent"].get("last"))
    out["verdict"] = {"danjuan_distinguishes_share_class": not dj_same,
                      "tencent_distinguishes_share_class": not tx_same}
    (HERE / "shareclass_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())

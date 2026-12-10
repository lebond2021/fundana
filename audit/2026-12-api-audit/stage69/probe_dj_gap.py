"""§13.1 dry-run 细化：DJ 在 10 只候选里到底能补哪几行（只读，不写库）。

dry-run 的 fuse() 只报 inserted=2，不给日期；报告需要"补的是哪只基金的哪一天"，
所以这里直接调 observations 与 canonical 做差集。请求走 Fetcher 缓存，
与 dry-run 同一批 code，不额外消耗供应商配额。
"""
import json
import sqlite3
import sys

from fundana import config as config_mod
from fundana import navfusion
from fundana.fetch.http import Fetcher

cfg = config_mod.load_config()
conn = sqlite3.connect("file:%s?mode=ro" % cfg.db_path, uri=True)
conn.row_factory = sqlite3.Row
fetcher = Fetcher(cfg, conn, "probe-dj-gap")
codes = navfusion.select_missing(conn, cfg, "2026-12-09", limit=10)
out = {"as_of": "2026-12-09", "candidates": codes, "per_code": []}
for code in codes:
    got = navfusion.observations(fetcher, code, as_of="2026-12-09", source="dj_nav")
    have = {r[0] for r in conn.execute(
        "SELECT nav_date FROM fund_nav_daily WHERE fcode=?", (code,))}
    new = [o["nav_date"] for o in got["observations"] if o["nav_date"] not in have]
    last = max(have) if have else None
    out["per_code"].append({"fcode": code, "rows": len(got["observations"]),
                            "canonical_last": last, "new_rows": sorted(new)[:12],
                            "stop": got["stop_reason"], "errors": got["errors"][:2]})
out["total_new"] = sum(len(p["new_rows"]) for p in out["per_code"])
print(json.dumps(out, ensure_ascii=False, indent=1))

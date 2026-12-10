# -*- coding: utf-8 -*-
"""Stage 6.6 隔离验证：用 TX-01 真实响应补 12-09 缺失净值，再看能否达标发布。

argv: [target] [prev] [limit]
"""
import json
import sys

sys.path.insert(0, "/app")

from fundana import config as config_mod  # noqa: E402
from fundana import db as db_mod  # noqa: E402
from fundana import navfusion  # noqa: E402
from fundana.fetch.http import Fetcher  # noqa: E402

TARGET = sys.argv[1] if len(sys.argv) > 1 else "2026-12-09"
PREV = sys.argv[2] if len(sys.argv) > 2 else "2026-12-08"
LIMIT = int(sys.argv[3]) if len(sys.argv) > 3 else 200

cfg = config_mod.load_config()
conn = db_mod.connect(cfg)
db_mod.migrate(conn)

rows = conn.execute(
    "SELECT fcode FROM fund_nav_daily WHERE nav_date=?"
    " EXCEPT SELECT fcode FROM fund_nav_daily WHERE nav_date=?"
    " ORDER BY fcode LIMIT ?", (PREV, TARGET, LIMIT)).fetchall()
codes = [r[0] for r in rows]
res = {"target": TARGET, "prev": PREV, "limit": LIMIT, "candidates": len(codes)}
fetcher = Fetcher(cfg, conn, "stage66-fuse")
res["fuse"] = navfusion.fuse(conn, cfg, fetcher, codes, as_of=TARGET, source="tx_nav",
                             note="stage66 isolated fill for %s" % TARGET)
conn.commit()
res["nav_on_target"] = conn.execute(
    "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date=?", (TARGET,)).fetchone()[0]
res["evidence_on_target"] = dict(conn.execute(
    "SELECT COALESCE(date_evidence,'legacy'), COUNT(*) FROM fund_nav_daily"
    " WHERE nav_date=? GROUP BY 1", (TARGET,)).fetchall())
print(json.dumps(res, ensure_ascii=False, indent=2, default=str))

"""Gen 94 事故数据隔离回放（m04639 验收第 17 条）。

事故：2026-12-08 07:30 自动轮
  - run 20261208T073001-daily-ab8b5c status=failed notes=publish_guard_precheck
  - screen_run 20261208T073224-screen-75f289 business_date=12-08 nav_as_of=12-04
  - nav_cross_check 12-08 有 16,269 行，而旧门禁读的是 12-07 的 24 行

本脚本在**隔离卷副本**上跑，只写这个副本：
  1) 迁移 0043 -> 0050（同时验证老库可迁移）
  2) 用新代码重放 12-08 的跨源校验，给出真实的 date_class 分布（替代第四阶段 37.56% 的推算）
  3) 用新门禁的取证据函数证明：12-08 那轮没有绑定批次，拿不到 12-07 的旧证据
"""
from __future__ import annotations

import json
import sys

sys.path.insert(0, "/app")

from fundana import db                                    # noqa: E402
from fundana.config import load_config                    # noqa: E402
from fundana.publish import gate as gate_mod              # noqa: E402
from fundana.publish import guard as guard_mod            # noqa: E402
from fundana.validate import cross                        # noqa: E402

DB = sys.argv[1] if len(sys.argv) > 1 else "/app/var/db/fundana.db"
RUN = "20261208T073001-daily-ab8b5c"
SCREEN = "20261208T073224-screen-75f289"
out: dict = {}

cfg = load_config()
conn = db.connect(cfg)
applied = db.migrate(conn)
out["migrations_applied"] = applied

run = conn.execute("SELECT * FROM run WHERE run_id=?", (RUN,)).fetchone()
scr = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (SCREEN,)).fetchone()
out["incident"] = {
    "run": dict(run) if run else None,
    "screen_run": {k: scr[k] for k in scr.keys()} if scr else None,
}

# 1) 旧门禁当时用的证据：12-07 那 24 行
old = cross.summarize(conn, business_date="2026-12-07")
out["old_gate_evidence_2026_12_07"] = {
    "batch_id": old.get("batch_id"), "total": old["total"],
    "comparable": old["comparable"], "by_status": old["by_status"],
    "by_date_class": old["by_date_class"], "legacy_rows": old["legacy_rows"],
}
# 12-08 当天实际存在的行
row = conn.execute("SELECT COUNT(*) FROM nav_cross_check WHERE business_date='2026-12-08'"
                   ).fetchone()
out["rows_on_2026_12_08"] = row[0]

# 2) 新门禁取证据：必须绑定到本轮 run 的批次
batch = cross.batch_for_run(conn, SCREEN, kind="daily")
out["batch_for_incident_run"] = batch
out["new_gate_would_block"] = {
    "validation_batch": "block: 该运行没有 daily 校验批次" if not batch else "has batch",
    "validation_context": "block: 该运行没有 run_context_v2 快照"
    if not conn.execute("SELECT 1 FROM run_context_v2 WHERE screen_run_id=? OR run_id=?",
                        (SCREEN, SCREEN)).fetchone() else "has context",
}

# 3) 用新代码重放 12-08 的跨源校验（只写副本）
res = cross.check_daily(conn, "2026-12-08", cfg, run_id="replay-gen94", nav_as_of="2026-12-07")
summary = cross.summarize(conn, batch_id=res["batch_id"])
nav_rows = res["funds"]
out["replay_2026_12_08"] = {
    "batch_id": res["batch_id"], "written": res["written"], "funds": nav_rows,
    "pass": res["pass"], "mismatch": res["mismatch"], "soft": res["soft"],
    "date_shift_confirmed": res["date_shift_confirmed"],
    "date_shift_suspected": res["date_shift_suspected"],
    "stale": res["stale"], "undetermined": res["undetermined"],
    "by_date_class": summary["by_date_class"],
    "comparable": summary["comparable"], "mismatch_ratio": summary["mismatch_ratio"],
    "soft_ratio": summary["soft_ratio"], "date_issue": summary["date_issue"],
    "nav_rows": summary["nav_rows"], "date_ratio": summary["date_ratio"],
    "legacy_rows": summary["legacy_rows"],
}
# 第四阶段用推算值 37.56%，这里给真实值
out["compare_with_phase4_estimate"] = {
    "phase4_estimated_date_issue_ratio": 0.3756,
    "replayed_date_issue_ratio": summary["date_ratio"],
}

# 4) 新的 guard：正式榜盲区是否还漏
pre = guard_mod.precheck(conn, cfg, SCREEN, as_of="2026-12-07")
out["guard_precheck"] = {k: pre[k] for k in pre if k in
                         ("ok", "problems", "warnings", "counts", "formal_counts",
                          "formal_total", "as_of")}

conn.close()
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))

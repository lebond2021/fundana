"""A2 定点回放：把生产 12-08 那 17,062 条校验记录的原快照搬到隔离库，用新代码重判。

目的：验证"soft 吞掉日期错位"到底改了哪些行，而不是只看一个比例。
  - prod（只读 ATTACH）：src_snapshot_status 12-08 快照 + nav_cross_check 12-08 原始结论
  - drill（可写）：把快照替换成生产版本，跑新 check_daily，逐 code 对比新旧结论
"""
from __future__ import annotations

import json
import sys

sys.path.insert(0, "/app")

from fundana import db                                    # noqa: E402
from fundana.config import load_config                    # noqa: E402
from fundana.validate import cross                        # noqa: E402

PROD = sys.argv[1] if len(sys.argv) > 1 else "/prod/db/fundana.db"
DB = sys.argv[2] if len(sys.argv) > 2 else "/app/var/db/fundana.db"
BD = "2026-12-08"
out: dict = {}

cfg = load_config()
conn = db.connect(cfg)
conn.execute("ATTACH DATABASE ? AS prod", ("file:%s?mode=ro" % PROD,))

# 1) 生产侧原始结论（旧代码写的）
conn.execute("DROP TABLE IF EXISTS _orig_cross")
conn.execute("CREATE TEMP TABLE _orig_cross AS SELECT fcode, field, status, value_a, value_b,"
             " date_a, date_b, detail_json FROM prod.nav_cross_check WHERE business_date=?",
             (BD,))
orig_total = conn.execute("SELECT COUNT(*) FROM _orig_cross").fetchone()[0]
orig_unit = conn.execute("SELECT COUNT(*) FROM _orig_cross WHERE field='unit_nav'").fetchone()[0]
out["prod_orig_rows"] = {"total": orig_total, "unit_nav": orig_unit}
out["prod_orig_status"] = {
    r[0]: r[1] for r in conn.execute(
        "SELECT status, COUNT(*) FROM _orig_cross WHERE field='unit_nav' GROUP BY status")}

# 2) 把快照换成生产版本（drill 库只服务这一次回放）
conn.execute("DELETE FROM src_snapshot_status WHERE business_date=?", (BD,))
cols = [r[1] for r in conn.execute("PRAGMA prod.table_info(src_snapshot_status)")]
common = [c for c in cols if c in
          {r[1] for r in conn.execute("PRAGMA table_info(src_snapshot_status)")}]
conn.execute("INSERT INTO src_snapshot_status(%s) SELECT %s FROM prod.src_snapshot_status"
             " WHERE business_date=?" % (",".join(common), ",".join(common)), (BD,))
snap_rows = conn.execute("SELECT COUNT(*) FROM src_snapshot_status WHERE business_date=?",
                         (BD,)).fetchone()[0]
out["snapshot_rows_copied"] = snap_rows

# 3) 新代码重判
res = cross.check_daily(conn, BD, cfg, run_id="replay-prod-snap", nav_as_of="2026-12-07")
out["replay"] = {"batch_id": res["batch_id"], "written": res["written"], "funds": res["funds"],
                 "pass": res["pass"], "mismatch": res["mismatch"], "soft": res["soft"],
                 "date_shift_confirmed": res["date_shift_confirmed"],
                 "date_shift_suspected": res["date_shift_suspected"],
                 "stale": res["stale"], "undetermined": res["undetermined"]}

# 4) 逐 code 新旧对照（只看 unit_nav）
matrix: dict[str, dict[str, int]] = {}
moved: list[dict] = []
for r in conn.execute(
        "SELECT o.fcode, o.status AS old_status, o.value_a, o.date_a, n.status AS new_status,"
        " n.date_class AS new_class, n.basis AS new_basis, n.date_a AS new_date_a"
        " FROM _orig_cross o JOIN nav_cross_check n"
        "   ON n.fcode=o.fcode AND n.field=o.field AND n.business_date=?"
        " WHERE o.field='unit_nav' AND n.batch_id=?", (BD, res["batch_id"])):
    key = "%s -> %s/%s" % (r[1], r[4], r[5])
    matrix[key] = matrix.get(key, 0) + 1
    if r[1] in ("soft", "mismatch") and r[4] != r[1] and len(moved) < 15:
        moved.append({"fcode": r[0], "old": r[1], "value_a": r[2], "old_date_a": r[3],
                      "new": r[4], "new_class": r[5], "new_basis": r[6], "new_date_a": r[7]})
out["transition_matrix"] = matrix
out["sample_moved"] = moved

# 5) 汇总：新口径下的分母与占比
s = cross.summarize(conn, batch_id=res["batch_id"])
out["summary"] = {"comparable": s["comparable"], "mismatch": s["mismatch"], "soft": s["soft"],
                  "mismatch_ratio": s["mismatch_ratio"], "soft_ratio": s["soft_ratio"],
                  "date_issue": s["date_issue"], "nav_rows": s["nav_rows"],
                  "date_ratio": s["date_ratio"], "by_date_class": s["by_date_class"],
                  "legacy_rows": s["legacy_rows"]}
conn.close()
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))
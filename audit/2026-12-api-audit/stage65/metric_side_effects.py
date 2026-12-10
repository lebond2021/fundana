"""Stage 6.5 §3.3：12-09 21:30 事故对 12-04 历史指标的副作用核查（只读）。

对照三个物：
  * 事故前 = 07:39 日常备份的 fundana.db（本文件 /b/fundana.db，read-only）
  * 事故后 = 生产当前库（/p/db/fundana.db，immutable read-only；WAL 已 checkpoint）
判定口径（不靠 publication 指针推断）：
  * 12-04 指标键集合是否变化；
  * 同键行的业务列是否真的变了（排除只改 computed_at 的身份变化）；
  * 是否在 12-04 行里混入了 12-04 之后的数据（end_date 之外的 lookahead）；
  * 这些行是否被 PIT/快照/日表复制过。
"""
from __future__ import annotations

import json
import sqlite3

BEFORE = "file:/b/fundana.db?mode=ro"
# 生产库开着 WAL（实测 -wal 897,076,472B），immutable=1 会跳过 WAL 读到旧视图，
# 所以用 mode=ro + 可写挂载（shm 已存在）读到含 WAL 的一致视图；语句层仍只读。
AFTER = "file:/p/db/fundana.db?mode=ro"
DAY = "2026-12-04"

COLS = None


def cols(conn, table):
    return [r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)]


def load(conn, rest_cols):
    rows = {}
    q = ("SELECT " + ", ".join(["fcode", "period_days", "formula_contract"] + rest_cols)
         + " FROM fund_metric WHERE end_date=?")
    for r in conn.execute(q, (DAY,)):
        rows[(r[0], r[1], r[2])] = dict(zip(rest_cols, r[3:]))
    return rows


def main() -> int:
    b = sqlite3.connect(BEFORE, uri=True)
    a = sqlite3.connect(AFTER, uri=True)
    bcols, acols = cols(b, "fund_metric"), cols(a, "fund_metric")
    shared = [c for c in bcols if c in acols and c not in ("fcode", "period_days", "formula_contract")]
    biz = [c for c in shared if c not in ("computed_at", "created_at", "updated_at", "as_of")]
    out = {"day": DAY, "live_cols": acols, "backup_cols": bcols,
           "business_cols": biz}

    before = load(b, shared)
    after = load(a, shared)
    out["counts"] = {"before": len(before), "after": len(after),
                     "only_before": len(set(before) - set(after)),
                     "only_after": len(set(after) - set(before)),
                     "common": len(set(before) & set(after))}

    changed_biz = 0
    changed_identity_only = 0
    per_col = {}
    samples = []
    for k in (set(before) & set(after)):
        bv, av = before[k], after[k]
        biz_diff = [c for c in biz if bv.get(c) != av.get(c)]
        id_diff = [c for c in shared if c not in biz and bv.get(c) != av.get(c)]
        if biz_diff:
            changed_biz += 1
            for c in biz_diff:
                per_col[c] = per_col.get(c, 0) + 1
            if len(samples) < 12:
                samples.append({"key": list(k), "cols": biz_diff,
                                "before": {c: bv.get(c) for c in biz_diff},
                                "after": {c: av.get(c) for c in biz_diff}})
        elif id_diff:
            changed_identity_only += 1
    out["diff"] = {"changed_business_values": changed_biz,
                   "changed_identity_only": changed_identity_only,
                   "by_column": per_col, "samples": samples}

    # end_date 之外的时间边界：这些 12-04 行是否有越过 12-04 的输入
    out["as_of_and_created"] = {
        "computed_at_range_after": a.execute(
            "SELECT MIN(computed_at), MAX(computed_at) FROM fund_metric WHERE end_date=?", (DAY,)
        ).fetchone(),
        "distinct_computed_at_after": a.execute(
            "SELECT COUNT(DISTINCT computed_at) FROM fund_metric WHERE end_date=?", (DAY,)
        ).fetchone()[0],
        "rows_end_after_day": a.execute(
            "SELECT COUNT(*) FROM fund_metric WHERE end_date>?", (DAY,)).fetchone()[0],
        "rows_end_equal_day_with_late_compute": a.execute(
            "SELECT COUNT(*) FROM fund_metric WHERE end_date=? AND computed_at>'2026-12-09T20:00:00'",
            (DAY,)).fetchone()[0],
    }

    # 读取方：PIT 快照 / 日表 / 发布冻结
    def has(c, t):
        return c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (t,)).fetchone()

    readers = {}
    for t in ("fund_metric_snapshot", "fund_metric_daily", "screen_freeze", "fund_metric_invalid"):
        if not has(a, t):
            readers[t] = "table_missing"
            continue
        tcols = [r[1] for r in a.execute("PRAGMA table_info(%s)" % t)]
        if "end_date" in tcols:
            readers[t] = a.execute(
                "SELECT COUNT(*) FROM %s WHERE end_date=?" % t, (DAY,)).fetchone()[0]
        else:
            readers[t] = {"rows": a.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0],
                          "cols": tcols}
    out["readers"] = readers
    out["publication_unchanged"] = a.execute(
        "SELECT publication_id, generation, nav_as_of, metric_as_of, created_at"
        " FROM publication ORDER BY generation DESC LIMIT 3").fetchall()
    out["run_context_1204"] = a.execute(
        "SELECT run_id, business_date, nav_as_of, metric_as_of, created_at"
        " FROM run_context_v2 WHERE nav_as_of=? OR metric_as_of=?", (DAY, DAY)).fetchall()
    print(json.dumps(out, ensure_ascii=False, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

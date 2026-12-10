#!/usr/bin/env python
"""Stage 6.5 §10.3：腾讯 TX-01 真实容灾闭环（隔离卷，真实请求 → 融合 → 撤源 → 恢复）。

场景顺序（都在同一个隔离库上，逐步取证）：
  S1 主源整体故障/部分缺失：一半基金删掉 12-09 canonical，另一半保留 → 只填空档
  S2 腾讯只给旧值：目标日 12-09 但腾讯自报 12-08 的基金，不能写出 12-09
  S3 真实同日冲突：canonical 与腾讯同日值不同的基金（真实数据，不注入）
  S4 注入冲突（明确标注为合成）：故意改一只 canonical 值，验证冲突证据链
  S5 主源恢复：蛋卷/东财路径重新融合 → skipped_existing，不覆盖
  S6 关闭备用源：retract_source('tx_nav') → 归档 + 指标失效
  S7 再启用：重新融合 → 行回来、指标重算、幂等
"""
from __future__ import annotations

import json
import os
import random
import sqlite3
import sys
import time

sys.path.insert(0, "/app")
from fundana import config as config_mod, db, navfusion  # noqa: E402
from fundana.fetch.http import Fetcher  # noqa: E402

TARGET = "2026-12-09"
SEED = 20261210
OUT = "/out/tx_failover_result.json"


def sample(conn, limit=40):
    rows = conn.execute(
        "SELECT n.fcode FROM fund_nav_daily n JOIN fund f ON f.fcode=n.fcode"
        " WHERE n.nav_date=? AND f.identity_status IN ('ok','') "
        " AND f.fund_status NOT IN ('liquidated','terminated')", (TARGET,)).fetchall()
    codes = sorted({r[0] for r in rows})
    random.Random(SEED).shuffle(codes)
    return codes[:limit]


def main() -> int:
    cfg = config_mod.load_config()
    override = os.environ.get("S65_DB")
    if override:
        cfg.app["db"]["path"] = override      # 只改探测用副本，生产路径不动
    conn = db.connect(cfg)
    applied = db.migrate(conn)
    fetcher = Fetcher(cfg, conn, "stage65-tx-failover")
    res = {"target": TARGET, "seed": SEED, "started": db.now_iso(),
           "migrations_applied": applied}

    codes = sample(conn, 40)
    # 一半删掉 target 行（模拟主源整体/部分缺失），一半保留（模拟已有 canonical）
    missing = codes[: len(codes) // 2]
    kept = codes[len(codes) // 2:]
    conn.executemany("DELETE FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
                     [(c, TARGET) for c in missing])
    # 同时删掉这些基金 12-09 的 screen 关联不必要——本卷是备份库，未用于任何发布
    conn.commit()

    s1 = navfusion.fuse(conn, cfg, fetcher, codes, as_of=TARGET, source="tx_nav",
                        note="S1 real TX-01 failover fill")
    # 逐只结果：目标日是否有行 / 腾讯自报日期
    detail = []
    for c in codes:
        obs = navfusion.observations(fetcher, c, as_of=TARGET, source="tx_nav")
        row = conn.execute(
            "SELECT unit_nav, nav_source, date_evidence, raw_sha256 FROM fund_nav_daily"
            " WHERE fcode=? AND nav_date=?", (c, TARGET)).fetchone()
        detail.append({"code": c, "group": "missing" if c in missing else "kept",
                       "tx_date": (obs["observations"][0]["nav_date"] if obs["observations"] else None),
                       "tx_value": (obs["observations"][0]["unit_nav"] if obs["observations"] else None),
                       "target_row_source": (row[1] if row else None),
                       "target_row_value": (row[0] if row else None),
                       "stop": obs["stop_reason"]})
    res["S1_fill"] = {k: s1[k] for k in ("inserted", "skipped_existing", "conflicts",
                                        "skipped_invalid", "stop_reasons", "raw_missing")}
    # 目标日实际覆盖：S1 之后 missing 组里有多少只拿到了 12-09
    res["S1_target_rows"] = {
        "missing_group": sum(1 for d in detail if d["group"] == "missing" and d["target_row_source"]),
        "missing_group_size": len(missing),
        "kept_group": sum(1 for d in detail if d["group"] == "kept" and d["target_row_source"]),
        "kept_group_size": len(kept),
    }
    # S2：腾讯只给旧值 → 目标日仍空
    res["S2_stale_shadow"] = [{"code": d["code"], "tx_date": d["tx_date"]}
                              for d in detail if d["tx_date"] and d["tx_date"] != TARGET]
    res["S3_real_conflicts"] = s1["conflict_samples"]

    # S4 注入冲突（合成，明确标注）
    inject = missing[0] if missing else None
    inj = None
    if inject:
        cur = conn.execute("SELECT unit_nav FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
                           (inject, TARGET)).fetchone()
        if cur:
            conn.execute("UPDATE fund_nav_daily SET unit_nav=unit_nav+1.0"
                         " WHERE fcode=? AND nav_date=?", (inject, TARGET))
            conn.commit()
            s4 = navfusion.fuse(conn, cfg, fetcher, [inject], as_of=TARGET, source="tx_nav",
                                note="S4 synthetic conflict probe")
            conn.execute("UPDATE fund_nav_daily SET unit_nav=? WHERE fcode=? AND nav_date=?",
                         (cur[0], inject, TARGET))
            conn.commit()
            inj = {"code": inject, "synthetic": True,
                   "conflicts": s4["conflicts"], "samples": s4["conflict_samples"],
                   "restored_value": cur[0]}
    res["S4_synthetic_conflict"] = inj

    # S5 主源恢复：蛋卷对同一批再融合 → 已存在则跳过；若数值不一致就是真实冲突
    s5 = navfusion.fuse(conn, cfg, fetcher, missing, as_of=TARGET, source="dj_nav",
                        note="S5 primary recovery (danjuan legacy path)")
    res["S5_primary_recovery"] = {k: s5[k] for k in ("inserted", "skipped_existing",
                                                     "conflicts", "pages", "raw_missing")}

    # S6 关闭备用源：整批撤回 tx_nav 行
    s6 = navfusion.retract_source(conn, cfg, source="tx_nav", reason="S6 disable backup",
                                  as_of=TARGET)
    res["S6_retract"] = {"archived": s6["archived"], "codes": s6["codes"],
                         "metrics": s6["metrics"]}
    res["S6_after"] = {
        "tx_rows": conn.execute("SELECT COUNT(*) FROM fund_nav_daily"
                                " WHERE nav_source='tx_nav'").fetchone()[0],
        "target_rows_missing_group": conn.execute(
            "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_date=? AND fcode IN (%s)"
            % ",".join("?" * len(missing)), [TARGET, *missing]).fetchone()[0],
    }

    # S7 再启用：重新融合 + 幂等
    s7a = navfusion.fuse(conn, cfg, fetcher, missing, as_of=TARGET, source="tx_nav",
                         note="S7 re-enable backup")
    s7b = navfusion.fuse(conn, cfg, fetcher, missing, as_of=TARGET, source="tx_nav",
                         note="S7 idempotent re-fuse")
    res["S7_reenable"] = {k: s7a[k] for k in ("inserted", "skipped_existing", "conflicts")}
    res["S7_idempotent"] = {"inserted": s7b["inserted"],
                            "skipped_existing": s7b["skipped_existing"]}

    res["events"] = navfusion.events(conn, limit=12)
    res["raw_files"] = len([p for p in (os.listdir(os.path.join(cfg.root, "var", "raw"))
                                        if os.path.isdir(os.path.join(cfg.root, "var", "raw")) else [])])
    json.dump(res, open(OUT, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps({k: res[k] for k in ("S1_fill", "S1_target_rows",
                                          "S2_stale_shadow", "S5_primary_recovery",
                                          "S6_retract", "S7_reenable", "S7_idempotent")},
                     ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

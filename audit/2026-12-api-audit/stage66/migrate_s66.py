# -*- coding: utf-8 -*-
"""Stage 6.6：生产副本 0050 → 0055 迁移验证（隔离卷 fundana-s66）。

只读事实 → 迁移 → 事实对比 → 幂等重跑 → 完整性检查。
输出 JSON 到 stdout，由调用方落盘。
"""
import json
import os
import sqlite3
import sys
import time

sys.path.insert(0, "/app")

from fundana import db as db_mod  # noqa: E402

DB = "/app/var/db/fundana.db"


def facts(conn):
    def one(sql, *a):
        try:
            r = conn.execute(sql, a).fetchone()
            return r[0] if r else None
        except sqlite3.Error as exc:
            return "ERR:%s" % exc
    out = {
        "schema": one("SELECT MAX(version) FROM schema_migration"),
        "tables": one("SELECT COUNT(*) FROM sqlite_master WHERE type='table'"),
        "publication_rows": one("SELECT COUNT(*) FROM publication"),
        "generation": one("SELECT MAX(generation) FROM publication"),
        "nav_rows": one("SELECT COUNT(*) FROM fund_nav_daily"),
        "nav_max": one("SELECT MAX(nav_date) FROM fund_nav_daily"),
        "metric_rows": one("SELECT COUNT(*) FROM fund_metric"),
        "metric_max_end": one("SELECT MAX(end_date) FROM fund_metric"),
        "metric_daily_rows": one("SELECT COUNT(*) FROM fund_metric_daily"),
        "run_rows": one("SELECT COUNT(*) FROM run"),
        "ctx_rows": one("SELECT COUNT(*) FROM run_context_v2"),
        "gap_rows": one("SELECT COUNT(*) FROM nav_gap_queue"),
        "lock_rows": one("SELECT COUNT(*) FROM daily_lock"),
    }
    try:
        out["nav_cols"] = [r[1] for r in conn.execute("PRAGMA table_info(fund_nav_daily)")]
    except sqlite3.Error as exc:
        out["nav_cols"] = "ERR:%s" % exc
    try:
        out["has_invalid"] = bool(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='fund_metric_invalid'").fetchone())
    except sqlite3.Error:
        out["has_invalid"] = None
    return out


def main():
    res = {"db": DB, "size": os.path.getsize(DB)}
    conn = sqlite3.connect(DB, timeout=60)
    conn.row_factory = sqlite3.Row
    try:
        res["before"] = facts(conn)
        t0 = time.time()
        applied = db_mod.migrate(conn)
        res["migrate_s"] = round(time.time() - t0, 3)
        res["applied"] = applied
        res["after"] = facts(conn)
        t1 = time.time()
        res["applied_again"] = db_mod.migrate(conn)
        res["migrate_again_s"] = round(time.time() - t1, 3)
        res["quick_check"] = conn.execute("PRAGMA quick_check").fetchone()[0]
        res["fk_violations"] = len(conn.execute("PRAGMA foreign_key_check").fetchall())
        res["integrity"] = conn.execute("PRAGMA integrity_check").fetchone()[0]
        # 历史发布是否可读
        res["latest_pub"] = dict(conn.execute(
            "SELECT publication_id, run_id, generation, nav_as_of, status, context_id"
            " FROM publication ORDER BY generation DESC LIMIT 1").fetchone())
        res["ok"] = (res["quick_check"] == "ok" and res["applied_again"] == []
                     and res["fk_violations"] == 0)
    finally:
        conn.close()
    print(json.dumps(res, ensure_ascii=False, indent=2))


main()

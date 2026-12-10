"""G3：0045→0050 迁移演练（真实迁移 + 幂等 + 中断 + 约束检查）。

用法（容器内）：
  python migration_drill.py /restore/var/db/fundana.db          # 真实迁移 + 幂等
  BASE_0045=/restore/db-0045-copy.db python migration_drill.py ...  # 加做中断演练
"""
import json
import os
import shutil
import sqlite3
import sys
import tempfile
import time

from fundana import db

SRC = sys.argv[1]
WATCH = ("publication", "fund", "fund_nav_daily", "screen_run", "fund_metric",
         "nav_cross_check", "daily_lock", "raw_object", "run_context", "universe_scope")


def counts(conn):
    out = {}
    for t in WATCH:
        try:
            out[t] = conn.execute("SELECT COUNT(*) FROM %s" % t).fetchone()[0]
        except sqlite3.Error as exc:
            out[t] = "ERR:%s" % exc
    return out


def schema(conn):
    return conn.execute(
        "SELECT version FROM schema_migration ORDER BY version DESC LIMIT 1").fetchone()[0]


def tables(conn):
    return conn.execute(
        "SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]


def step_real():
    conn = sqlite3.connect(SRC)
    conn.row_factory = sqlite3.Row
    before = {"schema": schema(conn), "tables": tables(conn), "counts": counts(conn)}
    t0 = time.time()
    applied = db.migrate(conn)
    t1 = time.time()
    after = {"schema": schema(conn), "tables": tables(conn), "counts": counts(conn)}
    again = db.migrate(conn)
    qc = conn.execute("PRAGMA quick_check").fetchone()[0]
    fk = conn.execute("PRAGMA foreign_key_check").fetchall()
    conn.close()
    return {"applied": applied, "migrate_s": round(t1 - t0, 2), "applied_again": again,
            "quick_check": qc, "foreign_key_violations": len(fk),
            "before": before, "after": after}


def step_interrupt(base_0045):
    """模拟"DLL 跑完但版本号没记上"：手工执行 0046 后重跑 migrate。"""
    tmp = tempfile.mkdtemp()
    path = os.path.join(tmp, "int.db")
    src = sqlite3.connect(base_0045)
    dst = sqlite3.connect(path)
    src.backup(dst)
    src.close()
    dst.close()
    conn = sqlite3.connect(path)
    sql = open(os.path.join(os.path.dirname(db.__file__), "migrations",
                            "0046_run_snapshot_immutable.sql"), encoding="utf-8").read()
    conn.executescript(sql)
    conn.commit()
    conn.close()
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    before_tables = tables(conn)
    err = None
    t0 = time.time()
    try:
        db.migrate(conn)
    except Exception as exc:                     # noqa: BLE001
        err = "%s: %s" % (type(exc).__name__, exc)
    elapsed = round(time.time() - t0, 2)
    after_tables = tables(conn)
    conn.close()
    shutil.rmtree(tmp, ignore_errors=True)
    return {"error_on_rerun": err, "elapsed_s": elapsed,
            "tables_after_partial_ddl": before_tables, "tables_after_failed_rerun": after_tables,
            "recovery": "从状态包重新 restore（不是反复重试 migrate）"}


if __name__ == "__main__":
    out = {}
    if os.environ.get("ONLY") != "interrupt":
        out["real"] = step_real()
    base = os.environ.get("BASE_0045")
    if base:
        out["interrupt"] = step_interrupt(base)
    print(json.dumps(out, ensure_ascii=False, indent=1))
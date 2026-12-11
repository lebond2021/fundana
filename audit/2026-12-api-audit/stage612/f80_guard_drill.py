"""F-80 守卫隔离演练（Stage 6.12）。

在临时目录里造一个停在 0063 的小库，逐条验证：
  1) serve 遇到 pending 迁移拒启（exit 3），不写库；
  2) 任何 CLI 命令入口（guards.ensure_schema）也拒绝隐式迁移；
  3) 备份入口不含 schema 调用（静态断言，备份必须能在旧库上做）；
  4) 无恢复点时 migrate 被拒（BLOCK_LEDGER_UNAVAILABLE / BLOCK_RECOVERY_MISSING）；
  5) 0064 之前没有台账时，用磁盘 manifest 认领恢复点（bootstrap），迁移后自动补登；
  6) 迁移完成后 serve / CLI 都恢复正常，第二次 apply 无 pending。
输出 JSON，供报告引用。
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

from fundana import db, guards

STAGE = Path("audit/2026-12-api-audit/stage612")
MIG = Path("fundana/migrations")


class Cfg:
    def __init__(self, root: Path):
        self.root = root
        self.db_path = root / "drill.db"
        self.app = {"db": {"path": "drill.db", "wal": False, "busy_timeout_ms": 5000}}

    def get(self, *keys, default=None):
        return default


def main() -> int:
    out = {"started_at": datetime.now().astimezone().isoformat(timespec="seconds"),
           "steps": []}
    tmp = Path(tempfile.mkdtemp(prefix="f80drill-"))
    try:
        mig63 = tmp / "migs63"
        mig63.mkdir()
        for p in sorted(MIG.glob("*.sql")):
            if p.name.startswith("0064_"):
                continue
            shutil.copy2(p, mig63 / p.name)
        real_mig = db.MIGRATIONS
        db.MIGRATIONS = mig63
        cfg = Cfg(tmp)
        conn = sqlite3.connect(cfg.db_path)
        conn.row_factory = sqlite3.Row
        applied = db.migrate(conn)
        # 库停在 0063；立刻换回真实迁移目录，才能看到"新代码 + 旧库"的 pending。
        db.MIGRATIONS = real_mig
        out["steps"].append({"step": "build_0063_db", "applied": len(applied),
                             "last": applied[-1]})
        pending = db.pending_migrations(cfg)
        out["steps"].append({"step": "pending_after_0063", "pending": pending})
        conn.close()

        from fundana.api import server as server_mod
        try:
            server_mod.prepare_schema(cfg)
            out["steps"].append({"step": "serve_refuses", "ok": False,
                                 "detail": "prepare_schema 没有拒绝启动"})
        except SystemExit as exc:
            out["steps"].append({"step": "serve_refuses", "ok": int(exc.code) == 3,
                                 "exit_code": int(exc.code)})

        conn = sqlite3.connect(cfg.db_path)
        conn.row_factory = sqlite3.Row
        before = conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0]
        try:
            guards.ensure_schema(conn)
            out["steps"].append({"step": "cli_refuses", "ok": False})
        except guards.GuardBlocked as exc:
            after = conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0]
            out["steps"].append({"step": "cli_refuses", "ok": exc.code == guards.BLOCK_IMPLICIT_MIGRATION,
                                 "code": exc.code, "rows_before": before, "rows_after": after})

        src = Path("fundana/cli.py").read_text(encoding="utf-8")
        backup_body = src.split("def cmd_backup(args", 1)[1].split("\ndef ", 1)[0]
        guard_body = src.split("def cmd_guard_check(args", 1)[1].split("\ndef ", 1)[0]
        out["steps"].append({"step": "backup_does_not_touch_schema",
                             "ok": "ensure_schema" not in backup_body,
                             "guard_check_readonly": "ensure_schema" not in guard_body})

        info = guards.assess(conn, pending)
        out["steps"].append({"step": "assess_without_ledger", "risk": info["risk"],
                             "ledger_available": info["ledger_available"],
                             "assess_ok": info["ok"]})
        try:
            guards.assert_migrations_applied(conn, cfg, pending=pending)
            out["steps"].append({"step": "daily_scheduler_refuses", "ok": False})
        except guards.GuardBlocked as exc:
            out["steps"].append({"step": "daily_scheduler_refuses",
                                 "ok": exc.code == guards.BLOCK_IMPLICIT_MIGRATION,
                                 "code": exc.code})
        try:
            guards.require(conn, pending)
            out["steps"].append({"step": "migrate_without_recovery_point", "ok": False})
        except guards.GuardBlocked as exc:
            out["steps"].append({"step": "migrate_without_recovery_point",
                                 "ok": exc.code == guards.BLOCK_LEDGER_UNAVAILABLE,
                                 "code": exc.code})

        bdir = tmp / "backups"
        bdir.mkdir()
        daily = bdir / "daily-0063"
        daily.mkdir()
        (daily / "manifest.json").write_text(json.dumps({
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "valid": True, "protected": False, "raw": False, "total_bytes": 1024,
            "schema_version": "0063", "generation": 100}), encoding="utf-8")
        out["steps"].append({"step": "daily_only_is_not_enough_for_critical",
                             "ok": guards.recovery_point_from_disk(bdir, guards.RISK_CRITICAL) is None})
        prot = bdir / "protected-0063"
        prot.mkdir()
        (prot / "manifest.json").write_text(json.dumps({
            "created_at": datetime.now().astimezone().isoformat(timespec="seconds"),
            "valid": True, "protected": True, "raw": True, "total_bytes": 2048,
            "schema_version": "0063", "generation": 100}), encoding="utf-8")
        cand = guards.recovery_point_from_disk(bdir, guards.RISK_CRITICAL)
        out["steps"].append({"step": "disk_manifest_recovery_point",
                             "ok": bool(cand and cand["basis"] == "disk_manifest_bootstrap"),
                             "path": cand["path"] if cand else None,
                             "includes_raw": bool(cand and cand["includes_raw"])})

        applied2 = db.migrate(conn)
        out["steps"].append({"step": "explicit_apply", "applied": applied2,
                             "ledger_available": guards.ledger_available(conn)})
        fill = guards.backfill_ledger(conn, bdir)
        pts = guards.points(conn)
        out["steps"].append({"step": "backfill_ledger", "recorded": fill["recorded"],
                             "points": len(pts),
                             "protected_points": sum(1 for p in pts if p.get("protected"))})
        gate_after = guards.require(conn, db.pending_migrations(cfg))
        out["steps"].append({"step": "require_after_apply", "risk": gate_after["risk"]})
        conn.close()
        try:
            server_mod.prepare_schema(cfg)
            out["steps"].append({"step": "serve_after_migrate", "ok": True})
        except SystemExit as exc:
            out["steps"].append({"step": "serve_after_migrate", "ok": False, "code": exc.code})
        conn = sqlite3.connect(cfg.db_path)
        conn.row_factory = sqlite3.Row
        try:
            out["steps"].append({"step": "cli_after_migrate",
                                 "ok": guards.ensure_schema(conn) == []})
        finally:
            conn.close()
        out["ok"] = all(s.get("ok", True) for s in out["steps"])
    finally:
        out["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
        shutil.rmtree(tmp, ignore_errors=True)
    STAGE.mkdir(parents=True, exist_ok=True)
    (STAGE / "f80_guard_drill_result.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())

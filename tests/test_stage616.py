"""Stage 6.16 P0：发布证据投影（F-99）、健康口径拆分（F-100）、
成立日核验（F-83/F-103）、备份在途保护（F-102）、恢复点身份（F-101）。

这五项的共同点是"两套真相"：
* publication 有覆盖证据，screen_run 的 coverage_* 却是 NULL（F-99）；
* 健康页只比百分数、0.5pp 容差把 24 只成员漂移吞掉（F-100）；
* 未核验的未来成立日直接把基金移出义务分母，覆盖率被日期占位抬高（F-83/F-103）；
* 备份目录没有在途标记，进程被打断只留下"半套文件 + 无说明"（F-102）；
* 恢复点身份是路径字符串，同一份包换路径就变成两条台账（F-101）。

测试只锁"投影不重算、校验不过宁缺勿错、身份以内容为准、在途可判定"。
"""
from __future__ import annotations

import json
import os
import sqlite3
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fundana import backup as backup_mod
from fundana import coverage_evidence as ce
from fundana import guards, ops_health, universe
import importlib
# fundana.publish.__init__ 把 commit 这个名字绑成了函数，普通 import 会拿到函数而不是
# 模块；投影函数都在模块里，必须按模块路径取。
commit_mod = importlib.import_module("fundana.publish.commit")

CN = timezone(timedelta(hours=8))


def _now_iso() -> str:
    return datetime.now(CN).isoformat(timespec="seconds")


# ── F-99 投影 ────────────────────────────────────────────────────────────
def _evidence(ctx="ctx1", pct=94.85, den=8742, num=8292, qualified=True,
              denom_ok=True):
    payload = {
        "schema_version": ce.SCHEMA_VERSION,
        "business_date": "2026-12-12",
        "target_nav_date": "2026-12-11",
        "pool_size": den,
        "legacy_90": {"num": num, "den": den, "pct": pct, "threshold": 90.0,
                      "pass": True},
        "full_88": {"num": num, "den": den, "pct": pct, "threshold": 88.0,
                    "pass": True},
        "due_97": {"num": num, "den": den, "pct": 98.41, "threshold": 97.0,
                   "pass": True},
        "denominator_sums_ok": denom_ok,
        "qualified": qualified,
        "blocked_by": [],
        "source_snapshot": {"context_id": ctx, "policy_mode": "due_97"},
        "computed_at": _now_iso(),
    }
    payload["evidence_id"] = ce._evidence_id(
        {k: v for k, v in payload.items() if k not in ("computed_at", "evidence_id")})
    return payload


def _cov(evidence=None, *, ctx="ctx1", pct=94.85, as_of="2026-12-11",
         qualified=True):
    ev = evidence if evidence is not None else _evidence(ctx=ctx, pct=pct)
    return {"evidence": ev, "verify": {"ok": True, "status": "qualified"},
            "evidence_id": ev.get("evidence_id"), "coverage_as_of": as_of,
            "coverage_pct": pct, "qualified": qualified, "basis": "due_97"}


def _proj_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE screen_run(
            run_id TEXT PRIMARY KEY, context_id TEXT, business_date TEXT,
            nav_as_of TEXT, coverage_as_of TEXT, coverage_evidence_id TEXT,
            coverage_pct REAL);
        CREATE TABLE run_context_v2(
            context_id TEXT PRIMARY KEY, business_date TEXT, nav_as_of TEXT,
            coverage_evidence_json TEXT, coverage_evidence_id TEXT,
            coverage_as_of TEXT);
        CREATE TABLE screen_run_coverage_projection(
            run_id TEXT PRIMARY KEY, context_id TEXT, coverage_as_of TEXT,
            coverage_evidence_id TEXT, coverage_pct REAL, coverage_qualified INTEGER,
            coverage_basis TEXT, source TEXT, provenance_json TEXT, written_at TEXT);
    """)
    return conn


class ProjectionChecksTest(unittest.TestCase):
    def test_ok_when_everything_lines_up(self):
        out = commit_mod.projection_checks(
            {"run_id": "r1", "context_id": "ctx1", "nav_as_of": "2026-12-11"},
            _cov())
        self.assertTrue(out["ok"], out)

    def test_missing_evidence_and_context(self):
        out = commit_mod.projection_checks({"run_id": "r1"}, {})
        self.assertIn("evidence_id_missing", out["problems"])
        self.assertIn("context_id_missing", out["problems"])
        self.assertFalse(out["ok"])

    def test_context_and_nav_asof_mismatch(self):
        out = commit_mod.projection_checks(
            {"run_id": "r1", "context_id": "ctx2", "nav_as_of": "2026-12-10"},
            _cov())
        self.assertIn("context_mismatch", out["problems"])
        self.assertIn("nav_as_of_mismatch", out["problems"])

    def test_denominator_problems(self):
        ev = _evidence(den=0, num=0, denom_ok=False)
        out = commit_mod.projection_checks(
            {"run_id": "r1", "context_id": "ctx1", "nav_as_of": "2026-12-11"},
            _cov(ev))
        self.assertIn("denominator_sums_mismatch", out["problems"])
        self.assertIn("denominator_empty", out["problems"])


class ProjectionWriteTest(unittest.TestCase):
    def test_writes_screen_run_and_ledger(self):
        conn = _proj_conn()
        conn.execute("INSERT INTO screen_run(run_id, context_id, nav_as_of)"
                     " VALUES('r1','ctx1','2026-12-11')")
        res = commit_mod.write_coverage_projection(
            conn, {"run_id": "r1", "context_id": "ctx1", "nav_as_of": "2026-12-11"},
            _cov(), source="commit", provenance={"publication_id": "p1"})
        self.assertTrue(res["written"])
        row = conn.execute("SELECT * FROM screen_run WHERE run_id='r1'").fetchone()
        self.assertEqual(row["coverage_pct"], 94.85)
        self.assertEqual(row["coverage_evidence_id"], _evidence()["evidence_id"])
        led = conn.execute("SELECT * FROM screen_run_coverage_projection").fetchone()
        self.assertEqual(led["source"], "commit")
        self.assertEqual(led["coverage_qualified"], 1)
        self.assertTrue(json.loads(led["provenance_json"])["written"])

    def test_failed_checks_do_not_touch_screen_run(self):
        conn = _proj_conn()
        conn.execute("INSERT INTO screen_run(run_id, context_id, nav_as_of)"
                     " VALUES('r1','ctx1','2026-12-11')")
        bad = _cov(ctx="other")
        res = commit_mod.write_coverage_projection(
            conn, {"run_id": "r1", "context_id": "ctx1", "nav_as_of": "2026-12-11"},
            bad, source="commit")
        self.assertFalse(res["written"])
        row = conn.execute("SELECT * FROM screen_run WHERE run_id='r1'").fetchone()
        self.assertIsNone(row["coverage_pct"])
        led = conn.execute("SELECT * FROM screen_run_coverage_projection").fetchone()
        self.assertIn("context_mismatch", led["provenance_json"])

    def test_missing_columns_degrades_without_crash(self):
        conn = sqlite3.connect(":memory:")
        conn.execute("CREATE TABLE screen_run(run_id TEXT PRIMARY KEY)")
        res = commit_mod.write_coverage_projection(
            conn, {"run_id": "r1", "context_id": "ctx1"}, _cov(), source="commit")
        self.assertFalse(res["written"])
        self.assertFalse(res["columns_present"])


class BackfillTest(unittest.TestCase):
    def _seed(self, conn, run_id="r1", ctx="ctx1", evidence=None):
        ev = evidence if evidence is not None else _evidence(ctx=ctx)
        conn.execute("INSERT INTO screen_run(run_id, context_id, business_date,"
                     " nav_as_of) VALUES(?,?,?,?)",
                     (run_id, ctx, "2026-12-12", "2026-12-11"))
        conn.execute(
            "INSERT INTO run_context_v2(context_id, business_date, nav_as_of,"
            " coverage_evidence_json, coverage_evidence_id, coverage_as_of)"
            " VALUES(?,?,?,?,?,?)",
            (ctx, "2026-12-12", "2026-12-11", json.dumps(ev),
             ev["evidence_id"], "2026-12-11"))

    def test_backfill_writes_derived_projection(self):
        conn = _proj_conn()
        self._seed(conn)
        res = commit_mod.backfill_coverage_projection(conn)
        self.assertEqual(res["written"], 1)
        row = conn.execute("SELECT * FROM screen_run WHERE run_id='r1'").fetchone()
        self.assertEqual(row["coverage_pct"], 94.85)
        led = conn.execute("SELECT * FROM screen_run_coverage_projection").fetchone()
        self.assertEqual(led["source"], "derived_backfill")
        prov = json.loads(led["provenance_json"])
        self.assertTrue(prov["derived"])
        self.assertFalse(prov["reverified"])
        self.assertEqual(prov["id_scheme"], "content")

    def test_backfill_accepts_legacy_chained_id(self):
        # ≤1.0.28 的 runcontext 重算 id 时把上一版 evidence_id 一起喂进哈希，
        # 形成 H(payload + H(payload)) 的双哈希链。历史证据仍然完整，必须能补投影。
        conn = _proj_conn()
        ev = _evidence()
        base = {k: v for k, v in ev.items() if k not in ("computed_at", "evidence_id")}
        inner = ce._evidence_id(base)
        ev["evidence_id"] = ce._evidence_id(dict(base, evidence_id=inner))
        self.assertNotEqual(ev["evidence_id"], inner)
        self._seed(conn, evidence=ev)
        res = commit_mod.backfill_coverage_projection(conn)
        self.assertEqual(res["written"], 1)
        led = conn.execute("SELECT * FROM screen_run_coverage_projection").fetchone()
        prov = json.loads(led["provenance_json"])
        self.assertEqual(prov["id_scheme"], "chained_double_hash")
        self.assertEqual(led["coverage_evidence_id"], ev["evidence_id"])

    def test_backfill_rejects_tampered_evidence(self):
        conn = _proj_conn()
        ev = _evidence()
        ev["full_88"]["pct"] = 99.99            # 改数字不改 id
        self._seed(conn, evidence=ev)
        res = commit_mod.backfill_coverage_projection(conn)
        self.assertEqual(res["written"], 0)
        self.assertEqual(res["rows"][0]["reason"], "evidence_id_mismatch")
        row = conn.execute("SELECT * FROM screen_run WHERE run_id='r1'").fetchone()
        self.assertIsNone(row["coverage_pct"])

    def test_dry_run_does_not_write(self):
        conn = _proj_conn()
        self._seed(conn)
        res = commit_mod.backfill_coverage_projection(conn, dry_run=True)
        self.assertEqual(res["written"], 0)
        row = conn.execute("SELECT * FROM screen_run WHERE run_id='r1'").fetchone()
        self.assertIsNone(row["coverage_pct"])


# ── F-100 健康口径拆分 ───────────────────────────────────────────────────
def _drift_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.execute("CREATE TABLE universe_scope_v2(context_id TEXT, fcode TEXT,"
                 " included INTEGER, reason TEXT, pool TEXT)")
    return conn


class PoolDriftTest(unittest.TestCase):
    def _scope(self, codes, reasons=None):
        reasons = reasons or {}
        return {"included": list(codes), "should_disclose_size": len(codes),
                "members": [{"fcode": c, "reason": reasons.get(c, "included")}
                            for c in codes]}

    def test_added_and_removed_with_reason_codes(self):
        conn = _drift_conn()
        for code in ("A", "B"):
            conn.execute("INSERT INTO universe_scope_v2 VALUES('ctx1',?,1,'included',"
                         "'should_disclose')", (code,))
        scope = self._scope(["B", "C"], {"C": "grace_new_fund"})
        out = ops_health._pool_drift(conn, {"context_id": "ctx1"}, scope)
        self.assertEqual(out["basis"], "universe_scope_v2")
        self.assertEqual(out["frozen"], 2)
        self.assertEqual(out["added"], ["C"])
        self.assertEqual(out["removed"], ["A"])
        self.assertEqual(out["reason_counts"]["added:grace_new_fund"], 1)
        self.assertEqual(out["reason_counts"]["removed:excluded"], 1)

    def test_missing_scope_table_is_reported(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        out = ops_health._pool_drift(conn, {"context_id": "ctx1"}, self._scope([]))
        self.assertEqual(out["basis"], "scope_table_missing")

    def test_empty_frozen_members_is_reported(self):
        conn = _drift_conn()
        out = ops_health._pool_drift(conn, {"context_id": "ctx1"}, self._scope(["A"]))
        self.assertEqual(out["basis"], "frozen_members_missing")

    def test_no_context_short_circuits(self):
        conn = _drift_conn()
        out = ops_health._pool_drift(conn, None, self._scope(["A"]))
        self.assertEqual(out["basis"], "no_context")


# ── F-102 在途保护 ───────────────────────────────────────────────────────
class BackupStateTest(unittest.TestCase):
    def test_state_machine(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            empty = root / "empty"
            empty.mkdir()
            self.assertEqual(backup_mod.state_of(empty), "empty")
            self.assertEqual(backup_mod.state_of(root / "nope"), "missing")

            partial = root / "partial"
            partial.mkdir()
            (partial / "fundana.db").write_bytes(b"x")
            self.assertEqual(backup_mod.state_of(partial), "partial")

            flight = backup_mod.InFlight(partial, "t")
            self.assertEqual(backup_mod.state_of(partial), "in_flight")
            flight.phase("db", artifacts=[{"name": "fundana.db"}], bytes_done=1)
            self.assertEqual(json.loads((partial / backup_mod.IN_FLIGHT)
                                        .read_text("utf-8"))["phase"], "db")
            flight.complete()
            self.assertEqual(backup_mod.state_of(partial), "partial")

            done = root / "done"
            done.mkdir()
            (done / backup_mod.MANIFEST).write_text(
                json.dumps({"created_at": _now_iso(), "valid": True}), "utf-8")
            self.assertEqual(backup_mod.state_of(done), "complete")
            (done / backup_mod.MANIFEST).write_text(
                json.dumps({"created_at": _now_iso(), "valid": False}), "utf-8")
            self.assertEqual(backup_mod.state_of(done), "invalid")

            failed = root / "failed"
            failed.mkdir()
            (failed / backup_mod.FAILED_MARKER).write_text("{}", "utf-8")
            self.assertEqual(backup_mod.state_of(failed), "failed")

            stale = root / "stale"
            stale.mkdir()
            (stale / "x.bin").write_bytes(b"x")
            (stale / backup_mod.IN_FLIGHT).write_text(json.dumps(
                {"state": "running", "heartbeat_at":
                 (datetime.now(CN) - timedelta(hours=9)).isoformat(timespec="seconds")}),
                "utf-8")
            self.assertEqual(backup_mod.state_of(stale), "interrupted")

    def test_lock_is_exclusive_and_releasable(self):
        with tempfile.TemporaryDirectory() as tmp:
            first = backup_mod.acquire_lock(tmp)
            self.assertTrue(first["acquired"])
            second = backup_mod.acquire_lock(tmp)
            self.assertFalse(second["acquired"])
            self.assertEqual(second["holder"]["pid"], os.getpid())
            backup_mod.release_lock(tmp)
            third = backup_mod.acquire_lock(tmp)
            self.assertTrue(third["acquired"])
            backup_mod.release_lock(tmp)

    def test_stale_lock_is_taken_over(self):
        with tempfile.TemporaryDirectory() as tmp:
            lock = Path(tmp) / backup_mod.LOCK_NAME
            lock.write_text(json.dumps(
                {"pid": 999999, "started_at":
                 (datetime.now(CN) - timedelta(hours=8)).isoformat(timespec="seconds")}),
                "utf-8")
            res = backup_mod.acquire_lock(tmp)
            self.assertTrue(res["acquired"])
            backup_mod.release_lock(tmp)

    def test_sweep_cleans_empty_and_marks_partial(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            old = time.time() - 7200
            empty = root / "20261212T130405-daily"
            empty.mkdir()
            os.utime(empty, (old, old))
            partial = root / "20261212T131145-periodic"
            partial.mkdir()
            (partial / "fundana.db").write_bytes(b"x" * 10)
            os.utime(partial, (old, old))
            done = root / "20261212T100000-pre"
            done.mkdir()
            (done / backup_mod.MANIFEST).write_text(
                json.dumps({"created_at": _now_iso(), "valid": True}), "utf-8")
            fresh = root / "20261212T235959-new"
            fresh.mkdir()

            dry = backup_mod.sweep(root, dry_run=True, min_age_s=600)
            self.assertEqual(len(dry["cleaned"]), 1)
            self.assertTrue(empty.is_dir())

            res = backup_mod.sweep(root, min_age_s=600)
            self.assertFalse(empty.exists())
            self.assertEqual(res["marked"][0]["state"], "partial")
            marked = json.loads((partial / backup_mod.INTERRUPTED).read_text("utf-8"))
            self.assertEqual(marked["reason"], "no_manifest_no_inflight")
            self.assertTrue(fresh.is_dir())            # 太新，不判
            self.assertTrue(done.is_dir())             # 有 manifest，不碰


# ── F-101 恢复点身份 ─────────────────────────────────────────────────────
def _ledger_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE recovery_point(
            point_id TEXT PRIMARY KEY, created_at TEXT, kind TEXT, path TEXT,
            total_bytes INTEGER, schema_version TEXT, generation INTEGER,
            verified INTEGER, verified_at TEXT, protected INTEGER,
            includes_raw INTEGER, notes TEXT);
        CREATE TABLE recovery_point_alias(
            alias_id TEXT PRIMARY KEY, point_id TEXT, path TEXT, reason TEXT,
            created_at TEXT);
    """)
    return conn


def _write_manifest(path: Path, *, created_at="2026-12-12T12:27:59+08:00",
                    sha="a" * 64, generation=101):
    path.mkdir(parents=True, exist_ok=True)
    (path / "fundana.db").write_bytes(b"db")
    (path / backup_mod.MANIFEST).write_text(json.dumps({
        "created_at": created_at,
        "valid": True,
        "total_bytes": 2,
        "artifacts": [{"name": "fundana.db", "bytes": 2, "sha256": sha}],
        "db": {"generation": generation, "schema_version": "0066"},
    }), "utf-8")


class RecoveryIdentityTest(unittest.TestCase):
    def test_identity_follows_content_not_path(self):
        a = guards.manifest_identity({"created_at": "x",
                                      "artifacts": [{"name": "db", "bytes": 1,
                                                     "sha256": "s"}],
                                      "db": {"generation": 1, "schema_version": "1"}})
        b = guards.manifest_identity({"created_at": "x",
                                      "artifacts": [{"name": "db", "bytes": 1,
                                                     "sha256": "s"}],
                                      "db": {"generation": 1, "schema_version": "1"}})
        c = guards.manifest_identity({"created_at": "x",
                                      "artifacts": [{"name": "db", "bytes": 2,
                                                     "sha256": "s"}],
                                      "db": {"generation": 1, "schema_version": "1"}})
        self.assertEqual(a, b)
        self.assertNotEqual(a, c)
        self.assertIsNone(guards.manifest_identity({"artifacts": []}))

    def test_same_package_two_paths_is_one_point(self):
        conn = _ledger_conn()
        with tempfile.TemporaryDirectory() as tmp:
            first = Path(tmp) / "backups" / "20261212T122759-pre-1.0.27"
            second = Path(tmp) / "other-root" / "20261212T122759-pre-1.0.27"
            _write_manifest(first)
            _write_manifest(second)
            r1 = guards.record(conn, first)
            r2 = guards.record(conn, second)
            self.assertEqual(r1["point_id"], r2["point_id"])
            rows = guards.points(conn, include_unverified=True)
            self.assertEqual(len(rows), 1)
            aliases = [dict(x) for x in conn.execute(
                "SELECT * FROM recovery_point_alias").fetchall()]
            reasons = {a["reason"] for a in aliases}
            self.assertIn("same_package_other_path", reasons)
            self.assertIn("legacy_path_identity", reasons)
            self.assertIn(str(second), guards.point_paths(conn, rows[0]))

    def test_select_resolves_alias_path_when_primary_missing(self):
        conn = _ledger_conn()
        with tempfile.TemporaryDirectory() as tmp:
            primary = Path(tmp) / "gone" / "pkg"
            alias = Path(tmp) / "visible" / "pkg"
            _write_manifest(primary)
            _write_manifest(alias)
            guards.record(conn, primary)
            guards.record(conn, alias)
            import shutil
            shutil.rmtree(primary)
            picked = guards.select_recovery_point(conn, guards.RISK_MEDIUM)
            self.assertIsNotNone(picked)
            self.assertEqual(picked["path"], str(alias))


# ── F-83 / F-103 成立日核验 ──────────────────────────────────────────────
class EstabVerificationTest(unittest.TestCase):
    def _row(self, **kw):
        row = {"fcode": "031128", "estab_date": "2027-01-01", "fund_status": None,
               "first_seen_date": "2026-12-08", "first_nav": None, "last_nav": None,
               "nav_on_date": 0, "estab_verified_at": None, "estab_source": None}
        row.update(kw)
        return row

    def test_unverified_future_estab_stays_in_denominator(self):
        out = universe.classify(self._row(), "2026-12-11")
        self.assertEqual(out["included"], 1)
        self.assertEqual(out["reason"], "estab_future_unverified")
        self.assertEqual(out["pool"], universe.POOL_UNKNOWN)

    def test_verified_future_estab_leaves_denominator(self):
        row = self._row(estab_source="official:https://example.com/031128")
        out = universe.classify(row, "2026-12-11")
        self.assertEqual(out["included"], 0)
        self.assertEqual(out["reason"], "not_yet_effective")

    def test_verified_at_alone_is_enough(self):
        row = self._row(estab_verified_at="2026-12-12T10:00:00+08:00")
        self.assertEqual(universe.classify(row, "2026-12-11")["included"], 0)


# ── CLI 导入陷阱 ─────────────────────────────────────────────────────────
class CliImportTrapTest(unittest.TestCase):
    """publish 包把 commit 绑成同名函数，CLI 里 `from .publish import commit` 会拿到函数。

    生产上第一次跑 coverage-project 就撞上 AttributeError；这个测试锁住"必须按模块路径取"。
    """

    def test_package_attribute_is_function_not_module(self):
        import fundana.publish as publish_pkg
        self.assertTrue(callable(publish_pkg.commit))
        self.assertFalse(hasattr(publish_pkg.commit, "backfill_coverage_projection"))

    def test_module_path_has_backfill(self):
        self.assertTrue(callable(getattr(commit_mod, "backfill_coverage_projection", None)))

    def test_cli_handler_uses_import_module(self):
        import inspect
        from fundana import cli
        src = inspect.getsource(cli.cmd_coverage_project)
        self.assertIn("importlib.import_module", src)
        self.assertNotIn("from .publish import commit as commit_mod", src)


if __name__ == "__main__":
    unittest.main()

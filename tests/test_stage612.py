"""Stage 6.12：F-78 发布净值日与覆盖证据同日绑定（D-73 方案 A）+ F-80 变更守卫。

这些用例复现的是 gen100 的真实形态：published nav_as_of=2026-12-10，但
freshness.nav.effective_date=2026-12-04（95.09%）。旧实现允许这种并置，本轮起
发布行必须能指向"同一天、同一快照、同一基金池"算出来的冻结证据，否则阻断。
"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fundana import coverage_evidence as ce
from fundana import db, guards
from fundana.publish import emptycheck, gate
from fundana.publish.commit import PublicationError, commit


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self.report_root.mkdir(parents=True, exist_ok=True)

    def get(self, *keys, default=None):
        return default


def _report(*, target="2026-12-10", covered=7800, pool=8742, due_num=7720,
            due_den=7932, qualified=True, blocked=None, by_class=None,
            legacy_effective=None, exact=None):
    """构造一次 daily 内部的 coverage_report 快照（口径与生产一致）。"""
    if by_class is None:
        by_class = {"daily": {"due": 7818}, "irregular": {"due": 26},
                    "unknown_schedule": {"due": 83}, "weekly": {"due": 5}}
    return {
        "should_disclose": {
            "effective_date": legacy_effective or target,
            "coverage_pct": round(100.0 * covered / pool, 2),
            "size": pool, "covered": covered,
            "by_date": [{"date": target, "funds": covered,
                         "coverage_pct": round(100.0 * covered / pool, 2)}],
        },
        "coverage_policy": {
            "mode": "active_pilot", "target_date": target, "qualified": qualified,
            "blocked_by": blocked if blocked is not None else (
                [] if qualified else ["due_coverage_below_97"]),
            "exact_date_coverage": exact if exact is not None else {"num": covered, "den": pool},
            "due_universe_size": due_den, "verified_due_covered": due_num,
            "by_class": by_class,
        },
    }


class CoverageEvidenceBuildTest(unittest.TestCase):
    def test_qualified_binds_target_and_is_idempotent(self):
        ev = ce.build(_report(), business_date="2026-12-11", nav_as_of="2026-12-10",
                      universe_hash="h", context_id="c1", computed_at="2026-12-11T07:30:00")
        self.assertTrue(ev["qualified"])
        self.assertEqual(ev["eligible_nav_date"], "2026-12-10")
        self.assertEqual(ev["target_nav_date"], "2026-12-10")
        self.assertTrue(ev["denominator_sums_ok"])
        self.assertEqual(len(ev["evidence_id"]), 32)
        again = ce.build(_report(), business_date="2026-12-11", nav_as_of="2026-12-10",
                         universe_hash="h", context_id="c1", computed_at="2026-12-11T09:00:00")
        self.assertEqual(ev["evidence_id"], again["evidence_id"])

    def test_unqualified_policy_has_no_eligible_date(self):
        ev = ce.build(_report(qualified=False), business_date="2026-12-11",
                      nav_as_of="2026-12-10")
        self.assertFalse(ev["qualified"])
        self.assertIsNone(ev["eligible_nav_date"])
        self.assertIn("due_coverage_below_97", ev["blocked_by"])

    def test_denominator_mismatch_blocks_even_if_policy_says_qualified(self):
        ev = ce.build(_report(by_class={"daily": {"due": 7818}}),
                      business_date="2026-12-11", nav_as_of="2026-12-10")
        self.assertFalse(ev["denominator_sums_ok"])
        self.assertIn(ce.BLOCK_DENOM, ev["blocked_by"])
        self.assertFalse(ev["qualified"])

    def test_legacy_95pct_on_older_date_cannot_qualify_new_date(self):
        # gen100 形态：证据目标日 12-10，但旧口径有效日是 12-04（95.09%）。
        rep = _report(legacy_effective="2026-12-04")
        ev = ce.build(rep, business_date="2026-12-11", nav_as_of="2026-12-10")
        self.assertEqual(ev["source_snapshot"]["legacy_effective_date"], "2026-12-04")
        self.assertEqual(ev["target_nav_date"], "2026-12-10")
        self.assertAlmostEqual(ev["legacy_90"]["pct"], 89.22, places=2)

    def test_verify_codes(self):
        ev = ce.build(_report(), business_date="2026-12-11", nav_as_of="2026-12-10")
        ok = ce.verify(ev, nav_as_of="2026-12-10", business_date="2026-12-11")
        self.assertTrue(ok["ok"])
        self.assertEqual(ok["lag_days"], 1)
        bad = ce.verify(ev, nav_as_of="2026-12-04", business_date="2026-12-11")
        self.assertFalse(bad["ok"])
        self.assertIn(ce.BLOCK_DATE, bad["codes"])
        self.assertEqual(bad["status"], ce.STATUS_STALE)
        lag = ce.verify(ev, nav_as_of="2026-12-10", business_date="2026-12-25",
                        max_lag_days=10)
        self.assertIn(ce.BLOCK_REGRESSION, lag["codes"])
        future = ce.verify(ev, nav_as_of="2026-12-10", business_date="2026-12-09")
        self.assertIn(ce.BLOCK_FUTURE, future["codes"])
        missing = ce.verify(None, nav_as_of="2026-12-10")
        self.assertEqual(missing["codes"], [ce.BLOCK_MISSING])
        self.assertEqual(ce.status_label(None, nav_as_of="2026-12-10"),
                         ce.STATUS_UNVERIFIED)


class _DbBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cfg = StubCfg(self.root)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _evidence(self, **kw):
        nav = kw.pop("nav_as_of", None) or kw.get("target") or "2026-12-10"
        return ce.build(_report(**kw), business_date="2026-12-11", nav_as_of=nav,
                        universe_hash="h", context_id="ctx1")

    def _context(self, *, context_id="ctx1", run_id="run1", evidence=None,
                 nav_as_of="2026-12-10", evidence_json=None):
        raw = evidence_json if evidence_json is not None else (
            json.dumps(evidence or self._evidence(), ensure_ascii=False))
        self.conn.execute(
            "INSERT INTO run_context_v2(context_id, run_id, business_date, nav_as_of,"
            " coverage_evidence_json, created_at) VALUES(?,?,?,?,?,?)",
            (context_id, run_id, "2026-12-11", nav_as_of, raw, db.now_iso()))

    def _insert(self, table, data):
        """按 PRAGMA 补齐 NOT NULL 列，避免每个迁移加列都改测试。"""
        cols = {r[1]: r for r in self.conn.execute("PRAGMA table_info(%s)" % table)}
        row = dict(data)
        for name, meta in cols.items():
            if name in row:
                continue
            notnull = int(meta[3] or 0)
            default = meta[4]
            if notnull and default is None:
                if name.endswith("_at"):
                    row[name] = db.now_iso()
                elif name.endswith("_id") or name.endswith("hash"):
                    row[name] = "h"
                else:
                    row[name] = 0 if (meta[2] or "").upper() in ("INTEGER", "REAL") else "x"
        keys = [k for k in row if k in cols]
        self.conn.execute("INSERT INTO %s(%s) VALUES(%s)" % (table, ",".join(keys),
                                                            ",".join("?" * len(keys))),
                          tuple(row[k] for k in keys))

    def _run(self, *, run_id="run1", context_id="ctx1", nav_as_of="2026-12-10"):
        self._insert("screen_run", {
            "run_id": run_id, "business_date": "2026-12-11", "status": "success",
            "nav_as_of": nav_as_of, "metric_as_of": nav_as_of,
            "context_id": context_id, "universe_count": 8742,
            "base_pass_count": 3000, "formal_count": 40,
            "screen_contract": "c11", "formula_contract": "c12",
            "profile": "default", "config_hash": "h"})

    def _built(self):
        rev = self.cfg.report_root / "generations" / "rev1"
        rev.mkdir(parents=True, exist_ok=True)
        (rev / "validated.json").write_text('{"ok": true}', encoding="utf-8")
        return {"revision_path": str(rev), "revision_id": "rev1",
                "manifest": {"files": ["validated.json"], "gate": {"status": "warning"}}}


class CommitCoverageBindingTest(_DbBase):
    def test_commit_writes_coverage_fields(self):
        ev = self._evidence()
        self._context(evidence=ev)
        self._run()
        out = commit(self.cfg, self._built(), "run1", self.conn)
        self.assertTrue(out["coverage"]["ok"])
        row = self.conn.execute("SELECT nav_as_of, coverage_as_of, coverage_evidence_id,"
                                " coverage_pct, coverage_qualified, coverage_basis"
                                " FROM publication WHERE publication_id='rev1'").fetchone()
        self.assertEqual(row["nav_as_of"], "2026-12-10")
        self.assertEqual(row["coverage_as_of"], "2026-12-10")
        self.assertEqual(row["coverage_evidence_id"], ev["evidence_id"])
        self.assertAlmostEqual(row["coverage_pct"], 89.22, places=2)
        self.assertEqual(row["coverage_qualified"], 1)
        self.assertEqual(row["coverage_basis"], "active_pilot")

    def test_commit_blocks_when_evidence_target_differs(self):
        # gen100 形态：证据只证明 12-04，发布行却要写 12-10。
        self._context(evidence=self._evidence(target="2026-12-04", nav_as_of="2026-12-04"),
                      nav_as_of="2026-12-04")
        self._run(nav_as_of="2026-12-10")
        with self.assertRaises(PublicationError) as ctx:
            commit(self.cfg, self._built(), "run1", self.conn)
        self.assertIn("coverage_evidence_blocked", str(ctx.exception))
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM publication").fetchone()[0], 0)

    def test_commit_blocks_without_frozen_evidence(self):
        self._context(evidence_json="")
        self._run()
        with self.assertRaises(PublicationError) as ctx:
            commit(self.cfg, self._built(), "run1", self.conn)
        self.assertIn("coverage_evidence_missing", str(ctx.exception))

    def test_commit_without_any_context_is_recorded_as_unbound(self):
        # 库内完全没有本轮上下文（生产路径不会出现：daily 一定先 build 再发布）。
        # 这类历史/脚本路径允许写入，但只能标 no_context、coverage_qualified 必须为空，
        # 任何下游都不许把它当成"覆盖合格"。
        self._insert("screen_run", {
            "run_id": "run2", "business_date": "2026-12-11", "status": "success",
            "nav_as_of": "2026-12-10", "universe_count": 8742,
            "base_pass_count": 3000, "formal_count": 40})
        out = commit(self.cfg, self._built(), "run2", self.conn)
        self.assertEqual(out["coverage"]["basis"], "no_context")
        self.assertIsNone(out["coverage"]["qualified"])
        row = self.conn.execute(
            "SELECT coverage_qualified, coverage_basis, coverage_pct, coverage_as_of"
            " FROM publication WHERE run_id='run2'").fetchone()
        self.assertIsNone(row["coverage_qualified"])
        self.assertEqual(row["coverage_basis"], "no_context")
        self.assertIsNone(row["coverage_pct"])
        self.assertIsNone(row["coverage_as_of"])

    def test_commit_reuses_frozen_context_when_run_link_is_missing(self):
        # screen_run.context_id 为空但库内有同日同净值日的冻结上下文：按
        # (business_date, nav_as_of) 绑定，不能让一次漏写 context_id 丢掉证据。
        ev = self._evidence()
        self._context(evidence=ev)
        self._insert("screen_run", {
            "run_id": "run2", "business_date": "2026-12-11", "status": "success",
            "nav_as_of": "2026-12-10", "universe_count": 8742,
            "base_pass_count": 3000, "formal_count": 40})
        out = commit(self.cfg, self._built(), "run2", self.conn)
        self.assertEqual(out["coverage"]["evidence_id"], ev["evidence_id"])
        self.assertTrue(out["coverage"]["ok"])

    def test_commit_blocks_unlinked_run_when_frozen_context_is_older(self):
        # 同日上下文只有 12-04 的证据，run 却要发 12-10：即使能找回上下文也必须拒绝。
        self._context(evidence=self._evidence(target="2026-12-04"))
        self._insert("screen_run", {
            "run_id": "run2", "business_date": "2026-12-11", "status": "success",
            "nav_as_of": "2026-12-10", "universe_count": 8742,
            "base_pass_count": 3000, "formal_count": 40})
        with self.assertRaises(PublicationError) as ctx:
            commit(self.cfg, self._built(), "run2", self.conn)
        self.assertIn("coverage_evidence_blocked", str(ctx.exception))


class GateCoverageEvidenceTest(_DbBase):
    def test_pass_and_block(self):
        ev = self._evidence()
        ctx = {"coverage_evidence_json": json.dumps(ev, ensure_ascii=False),
               "business_date": "2026-12-11"}
        run = {"nav_as_of": "2026-12-10", "business_date": "2026-12-11"}
        ok = gate.coverage_evidence_check(self.conn, ctx, run)
        self.assertEqual(ok["status"], "pass")
        self.assertEqual(ok["code"], "coverage_evidence")

    def test_blocks_on_date_mismatch_and_missing_context(self):
        ev = self._evidence(target="2026-12-04", nav_as_of="2026-12-04")
        ctx = {"coverage_evidence_json": json.dumps(ev, ensure_ascii=False)}
        run = {"nav_as_of": "2026-12-10", "business_date": "2026-12-11"}
        bad = gate.coverage_evidence_check(self.conn, ctx, run)
        self.assertEqual(bad["status"], "block")
        none = gate.coverage_evidence_check(self.conn, None, run)
        self.assertEqual(none["severity"], "block")
        self.assertEqual(none["status"], "not_applicable")


class EmptyCheckCoverageTest(_DbBase):
    def test_non_empty_boards_still_blocked_by_coverage(self):
        self._context(evidence_json="")
        self._run()
        self.conn.execute(
            "INSERT INTO screen_pick(run_id, board, rank, fcode) VALUES(?,?,?,?)",
            ("run1", "bond_stable", 1, "000001"))
        out = emptycheck.classify(self.conn, "run1")
        self.assertEqual(out["class"], emptycheck.COVERAGE_UNQUALIFIED)
        self.assertFalse(out["publishable"])

    def test_qualified_coverage_keeps_ok(self):
        self._context()
        self._run()
        self.conn.execute(
            "INSERT INTO screen_pick(run_id, board, rank, fcode) VALUES(?,?,?,?)",
            ("run1", "bond_stable", 1, "000001"))
        out = emptycheck.classify(self.conn, "run1")
        self.assertEqual(out["class"], emptycheck.OK)


class GuardsTest(_DbBase):
    def _point(self, path, *, created=None, protected=False, raw=True,
               verified=True, generation=100, schema="0063"):
        manifest = {"created_at": created or db.now_iso(), "verified": verified,
                    "protected": protected, "includes_raw": raw,
                    "generation": generation, "schema_version": schema,
                    "total_bytes": 1024}
        Path(path).mkdir(parents=True, exist_ok=True)
        guards.record(self.conn, path, manifest,
                      kind="protected" if protected else "daily",
                      verified=verified)

    def test_auto_migrate_switch_is_forbidden(self):
        for v in ("1", "true", "YES"):
            with self.assertRaises(guards.GuardBlocked) as ctx:
                guards.assert_no_auto_migrate({"FUNDANA_AUTO_MIGRATE": v})
            self.assertEqual(ctx.exception.code, guards.BLOCK_AUTO_MIGRATE)
        guards.assert_no_auto_migrate({})

    def test_pending_migration_is_not_applied_implicitly(self):
        with self.assertRaises(guards.GuardBlocked) as ctx:
            guards.assert_migrations_applied(self.conn, self.cfg, pending=["0064_x.sql"])
        self.assertEqual(ctx.exception.code, guards.BLOCK_IMPLICIT_MIGRATION)
        self.assertTrue(guards.assert_migrations_applied(self.conn, self.cfg, pending=[])["ok"])

    def test_empty_database_may_be_created_but_not_migrated_implicitly(self):
        # 全新库：允许建表（bootstrap 路径）。
        fresh = sqlite3.connect(":memory:")
        fresh.row_factory = sqlite3.Row
        self.assertTrue(guards.ensure_schema(fresh))
        self.assertEqual(guards.ensure_schema(fresh), [])   # 已是当前 schema
        # 已建过表（哪怕一行都没迁）的库不再允许任何命令顺手迁移。
        stale = sqlite3.connect(":memory:")
        stale.row_factory = sqlite3.Row
        stale.execute("CREATE TABLE schema_migration(version TEXT PRIMARY KEY,"
                      " applied_at TEXT NOT NULL, sha256 TEXT NOT NULL)")
        with self.assertRaises(guards.GuardBlocked) as ctx:
            guards.ensure_schema(stale)
        self.assertEqual(ctx.exception.code, guards.BLOCK_IMPLICIT_MIGRATION)
        n = stale.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0]
        self.assertEqual(n, 0)

    def test_classify_change_levels(self):
        self.assertEqual(guards.classify_change(kind="read"), guards.RISK_LOW)
        self.assertEqual(guards.classify_change(kind="repair", tables=["fund_metric"]),
                         guards.RISK_CRITICAL)
        self.assertEqual(guards.classify_change(kind="repair", tables=["fund_holdings"]),
                         guards.RISK_MEDIUM)
        self.assertEqual(guards.classify_change(kind="rebuild", tables=["screen_run"]),
                         guards.RISK_HIGH)

    def test_classify_pending_reads_sql(self):
        info = guards.classify_pending(["0064_coverage_evidence_and_guard.sql"])
        self.assertIn(info["risk"], (guards.RISK_HIGH, guards.RISK_CRITICAL))
        unknown = guards.classify_pending(["0099_missing.sql"])
        self.assertEqual(unknown["risk"], guards.RISK_MEDIUM)

    def test_require_needs_protected_raw_point_for_critical(self):
        # 改数据的迁移（UPDATE 关键表）才是 critical 级
        mdir = self.root / "migs"
        mdir.mkdir(exist_ok=True)
        (mdir / "0099_rewrite_publication.sql").write_text(
            "UPDATE publication SET status='x';", encoding="utf-8")
        pending = ["0099_rewrite_publication.sql"]
        info = guards.classify_pending(pending, mdir)
        self.assertEqual(info["risk"], guards.RISK_CRITICAL)
        with self.assertRaises(guards.GuardBlocked):
            guards.require(self.conn, pending, migrations_dir=mdir)
        p = self.root / "backups" / "daily-only"
        self._point(str(p), protected=False)
        # 只有日常包（非 PROTECTED）不能满足 critical 级
        with self.assertRaises(guards.GuardBlocked):
            guards.require(self.conn, pending, migrations_dir=mdir)
        p2 = self.root / "backups" / "protected-one"
        self._point(str(p2), protected=True)
        out = guards.require(self.conn, pending, migrations_dir=mdir)
        self.assertTrue(out["recovery_point"]["protected"])

    def test_disk_manifest_can_bootstrap_before_ledger_exists(self):
        # 0064 之前没有 recovery_point 表，migrate 只能靠磁盘 manifest 认领恢复点。
        root = self.root / "backups"
        daily = root / "daily"
        daily.mkdir(parents=True)
        (daily / "manifest.json").write_text(json.dumps({
            "created_at": db.now_iso(), "valid": True, "protected": False,
            "raw": False, "schema_version": "0063"}), encoding="utf-8")
        self.assertIsNone(guards.recovery_point_from_disk(root, guards.RISK_CRITICAL))
        prot = root / "protected"
        prot.mkdir(parents=True)
        (prot / "manifest.json").write_text(json.dumps({
            "created_at": db.now_iso(), "valid": True, "protected": True,
            "raw": True, "schema_version": "0063"}), encoding="utf-8")
        point = guards.recovery_point_from_disk(root, guards.RISK_CRITICAL)
        self.assertIsNotNone(point)
        self.assertEqual(point["basis"], "disk_manifest_bootstrap")
        self.assertTrue(point["includes_raw"])

    def test_stale_recovery_point_is_rejected(self):
        old = (datetime.now(timezone.utc) - timedelta(hours=100)).isoformat()
        self._point(str(self.root / "backups" / "old"), created=old, protected=True)
        self.assertIsNone(guards.select_recovery_point(self.conn, guards.RISK_CRITICAL))

    def test_retention_plan_keeps_protected_and_recent_dailies(self):
        items = []
        base = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
        for i in range(6):
            items.append({"path": "d%d" % i,
                          "created_at": (base + timedelta(days=i)).isoformat(),
                          "protected": False, "generation": 90 + i})
        items.append({"path": "p1", "created_at": base.isoformat(),
                      "protected": True, "generation": 80})
        plan = guards.retention_plan(items, keep_daily=3, keep_weekly=2,
                                     now=base + timedelta(days=10))
        self.assertIn("p1", plan["keep"])
        daily_kept = [p for p in plan["keep"] if p.startswith("d")]
        self.assertLessEqual(len(daily_kept), 5)
        self.assertIn("d5", plan["keep"])
        self.assertIn("d0", plan["prune"])

class ManifestFactsTest(unittest.TestCase):
    """生产包的真实形态：manifest 里没有 raw/protected 字段，事实分散在
    artifacts 清单和 PROTECTED 标记文件里，而且 --out 父目录会多一层时间戳。
    这三件事任一漏读，0064 的首次迁移就会被自己的守卫挡住。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def _package(self, parent: Path, *, with_marker=True, artifacts=("fundana.db", "raw.tar.gz")):
        pkg = parent / "20261211T134056-pre-1.0.19"
        pkg.mkdir(parents=True)
        (pkg / "manifest.json").write_text(json.dumps({
            "created_at": db.now_iso(), "valid": True, "schema_version": "0063_fund_lifecycle.sql",
            "generation": 100, "total_bytes": 123,
            "artifacts": [{"name": a, "bytes": 1} for a in artifacts]}, ensure_ascii=False),
            encoding="utf-8")
        (pkg / "raw.tar.gz").write_bytes(b"x")
        if with_marker:
            (pkg / "PROTECTED").write_text("protected_at=now\n", encoding="utf-8")
        return pkg

    def test_disk_claim_reads_artifacts_marker_and_nested_dir(self):
        outer = self.root / "20261211T134800-pre-1.0.19"
        pkg = self._package(outer)
        point = guards.recovery_point_from_disk(self.root, guards.RISK_CRITICAL)
        self.assertIsNotNone(point, "父目录包（多一层时间戳）必须能被认领")
        self.assertEqual(Path(point["path"]), pkg)
        self.assertTrue(point["includes_raw"])
        self.assertTrue(point["protected"])
        self.assertEqual(point["basis"], "disk_manifest_bootstrap")

    def test_marker_supplies_protection_when_manifest_lacks_it(self):
        pkg = self._package(self.root / "b")
        facts = guards.manifest_facts({"artifacts": [{"name": "raw.tar.gz"}]}, pkg)
        self.assertTrue(facts["protected"])
        self.assertTrue(facts["includes_raw"])

    def test_raw_artifact_is_required_for_critical_claim(self):
        self._package(self.root / "b", artifacts=("fundana.db",))
        self.assertIsNone(guards.recovery_point_from_disk(self.root, guards.RISK_CRITICAL))

    def test_record_persists_raw_and_protected_from_files(self):
        pkg = self._package(self.root / "b")
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
        CREATE TABLE recovery_point(point_id TEXT PRIMARY KEY, kind TEXT, path TEXT, created_at TEXT,
          total_bytes INTEGER, schema_version TEXT, generation INTEGER, verified INTEGER,
          verified_at TEXT, protected INTEGER, includes_raw INTEGER, notes TEXT);
        """)
        guards.record(conn, pkg, json.loads((pkg / "manifest.json").read_text(encoding="utf-8")))
        row = conn.execute("SELECT protected, includes_raw FROM recovery_point").fetchone()
        self.assertEqual(row["includes_raw"], 1)
        self.assertEqual(row["protected"], 1)

    def test_nested_db_block_supplies_schema_and_generation(self):
        # 真实 manifest 把 schema/generation 放在 db 子对象里，顶层没有。
        facts = guards.manifest_facts({"valid": True, "db": {"schema_version": "0063_fund_lifecycle.sql",
                                                             "generation": 100}}, self.root)
        self.assertEqual(facts["schema_version"], "0063_fund_lifecycle.sql")
        self.assertEqual(facts["generation"], 100)

    def test_protect_updates_manifest(self):
        from fundana import backup as backup_mod
        pkg = self._package(self.root / "b", with_marker=False)
        backup_mod.protect(pkg)
        manifest = json.loads((pkg / "manifest.json").read_text(encoding="utf-8"))
        self.assertTrue(manifest.get("protected"))


if __name__ == "__main__":
    unittest.main()

"""Stage 6.9 专项：周频到期携带、备份 manifest 日期语义、serve 迁移守卫。

三条都属于"生产事实被口径写错"这一类问题，因此测试直接钉住口径本身：
- F-60：周频基金错过应披露周五后必须进入到期分母（携带到期），否则覆盖率永远虚高。
- F-58：备份 manifest 必须区分"已发布净值日"与"库里最新净值日"。
- §14：serve 遇到待应用迁移必须拒绝启动，只有显式 FUNDANA_AUTO_MIGRATE=1 才迁移。
"""
from __future__ import annotations

import os
import sqlite3
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from fundana import backup, coverage_policy
from fundana.api import server as server_mod


def _member(code: str, last_nav: str, *, nav_on: bool = False, pool: str = "daily") -> dict:
    return {"fcode": code, "included": True, "reason": None, "pool": pool,
            "estab_date": "2020-01-01", "first_nav_date": "2020-01-02",
            "last_nav_date": last_nav, "nav_on_date": nav_on}


def _fridays(end: str, n: int) -> list[str]:
    from datetime import date, timedelta
    d = date.fromisoformat(end)
    out = []
    while len(out) < n:
        if d.weekday() == 4:
            out.append(d.isoformat())
        d -= timedelta(days=1)
    return sorted(out)


class WeeklyCarryoverDueTest(unittest.TestCase):
    """F-60：周频到期必须包含"错过上一次应披露日"的基金。"""

    def _row(self, member, dates, as_of="2026-12-09"):
        meta = {"fund_status": "active", "estab_date": "2020-01-01",
                "first_seen_date": "2020-01-02"}
        return coverage_policy.build_row(member, meta, dates, as_of, None)

    def test_missed_friday_is_due_by_carryover(self):
        dates = _fridays("2026-11-20", 8)          # 最后一条净值 11-20
        row = self._row(_member("000001", "2026-11-20"), dates)
        self.assertEqual(row["schedule_class"], coverage_policy.WEEKLY)
        self.assertEqual(row["cadence_weekday"], 4)
        self.assertEqual(row["latest_expected"], "2026-12-04")
        self.assertTrue(row["missed_expected"])
        self.assertTrue(row["due"])
        self.assertEqual(row["due_basis"], coverage_policy.DUE_BASIS_CARRYOVER)

    def test_fresh_weekly_is_not_due_off_cadence(self):
        dates = _fridays("2026-12-04", 8)
        row = self._row(_member("000002", "2026-12-04"), dates)
        self.assertFalse(row["missed_expected"])
        self.assertFalse(row["due"])
        self.assertEqual(row["due_basis"], coverage_policy.DUE_BASIS_NOT_DUE)
        self.assertEqual(row["excluded_reason"], "not_disclosure_day_weekly_offcadence")

    def test_friday_is_due_by_calendar(self):
        dates = _fridays("2026-12-04", 8)
        row = self._row(_member("000003", "2026-12-04", nav_on=True), dates,
                        as_of="2026-12-04")
        self.assertTrue(row["due"])
        self.assertEqual(row["due_basis"], coverage_policy.DUE_BASIS_CALENDAR)

    def test_irregular_history_is_due_conservatively(self):
        # 只有 3 条、间隔不规则 → 分类是 unknown_schedule（不是 weekly），
        # 但到期口径必须保守计入，不能因为"说不清节奏"就从分母里消失。
        dates = ["2026-11-02", "2026-11-19", "2026-11-27"]
        row = self._row(_member("000004", "2026-11-27"), dates)
        self.assertEqual(row["schedule_class"], coverage_policy.UNKNOWN_SCHEDULE)
        self.assertTrue(row["due"])
        self.assertEqual(row["due_basis"], coverage_policy.DUE_BASIS_CONSERVATIVE)

    def test_weekly_without_cadence_basis_is_defensive(self):
        """weekly 缺 cadence 的兜底口径：真实 classify 目前不会产出这种组合，
        但一旦上游改判定（或历史行缺字段），到期分母不能因此把基金判成 not_due。"""
        basis = coverage_policy._due_basis(
            coverage_policy.WEEKLY, False, cadence_missing=True, missed_expected=False)
        self.assertEqual(basis, coverage_policy.DUE_BASIS_WEEKLY_NO_CADENCE)
        self.assertTrue(coverage_policy._is_due(coverage_policy.WEEKLY, basis))

    def test_summarize_reports_basis_mix_and_weekly_stale(self):
        stale = self._row(_member("000005", "2026-10-01"), _fridays("2026-10-01", 8))
        fresh = self._row(_member("000006", "2026-12-04"), _fridays("2026-12-04", 8))
        summary = coverage_policy.summarize([stale, fresh], "2026-12-09", "2026-12-09")
        self.assertEqual(summary["due_basis_mix"].get("carryover_missed"), 1)
        self.assertEqual(summary["due_basis_mix"].get("not_due_calendar"), 1)
        self.assertEqual(summary["weekly_stale_over_30td"], 1)
        self.assertEqual(summary["by_class"][coverage_policy.WEEKLY]["due_carryover"], 1)


class BackupManifestDatesTest(unittest.TestCase):
    """F-58：published_* 与 db_latest_* 必须是两套字段。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "fundana.db"
        conn = sqlite3.connect(self.db)
        conn.executescript("""
            CREATE TABLE schema_migration(version TEXT PRIMARY KEY, applied_at TEXT, sha256 TEXT);
            INSERT INTO schema_migration VALUES('0058','2026-12-10','x');
            CREATE TABLE publication(publication_id TEXT, run_id TEXT, generation INTEGER,
                created_at TEXT, revision_path TEXT, manifest_sha256 TEXT, status TEXT,
                screen_contract TEXT, formula_contract TEXT, nav_as_of TEXT,
                metric_as_of TEXT, context_id TEXT);
            INSERT INTO publication(publication_id, generation, status, nav_as_of, metric_as_of)
                VALUES('pub1', 97, 'committed', '2026-12-08', '2026-12-08');
            CREATE TABLE fund_nav_daily(fcode TEXT, nav_date TEXT, unit_nav REAL);
            INSERT INTO fund_nav_daily VALUES('000001','2026-12-09',1.01);
            CREATE TABLE fund_metric_daily(fcode TEXT, as_of TEXT);
            INSERT INTO fund_metric_daily VALUES('000001','2026-12-09');
            CREATE TABLE fund(fcode TEXT);
            INSERT INTO fund VALUES('000001');
            CREATE TABLE run(run_id TEXT, started_at TEXT, status TEXT);
            INSERT INTO run VALUES('r1','2026-12-10T12:00:00','success');
        """)
        conn.commit()
        conn.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_manifest_separates_published_and_db_dates(self):
        facts = backup._db_facts(self.db)
        self.assertEqual(facts["published_nav_as_of"], "2026-12-08")
        self.assertEqual(facts["published_metric_as_of"], "2026-12-08")
        self.assertEqual(facts["db_latest_nav_date"], "2026-12-09")
        self.assertEqual(facts["db_latest_metric_date"], "2026-12-09")
        # 兼容键跟随发布口径，且来源可见
        self.assertEqual(facts["nav_as_of"], "2026-12-08")
        self.assertEqual(facts["nav_as_of_source"], "published")
        self.assertEqual(facts["generation"], 97)
        self.assertEqual(facts["schema_version"], "0058")
        self.assertIn("backup_created_at", facts)

    def test_no_publication_falls_back_to_db_latest(self):
        conn = sqlite3.connect(self.db)
        conn.execute("DELETE FROM publication")
        conn.commit()
        conn.close()
        facts = backup._db_facts(self.db)
        self.assertIsNone(facts["published_nav_as_of"])
        self.assertEqual(facts["nav_as_of"], "2026-12-09")
        self.assertEqual(facts["nav_as_of_source"], "db_latest")


class ServeMigrationGuardTest(unittest.TestCase):
    """§14：服务启动不得隐式迁移生产库。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.cfg = types.SimpleNamespace(
            root=root, db_path=root / "fundana.db",
            app={"db": {"path": "fundana.db", "wal": True, "busy_timeout_ms": 5000}})
        conn = sqlite3.connect(self.cfg.db_path)
        conn.execute("CREATE TABLE schema_migration(version TEXT PRIMARY KEY,"
                     " applied_at TEXT NOT NULL, sha256 TEXT NOT NULL)")
        conn.commit()
        conn.close()

    def tearDown(self):
        self.tmp.cleanup()

    def test_refuses_implicit_migration(self):
        env = {k: v for k, v in os.environ.items() if k != "FUNDANA_AUTO_MIGRATE"}
        with mock.patch.dict(os.environ, env, clear=True):
            with self.assertRaises(SystemExit) as ctx:
                server_mod.prepare_schema(self.cfg)
        self.assertEqual(ctx.exception.code, 3)
        conn = sqlite3.connect(self.cfg.db_path)
        applied = conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0]
        conn.close()
        self.assertEqual(applied, 0)          # 一行都没迁移

    def test_explicit_opt_in_migrates(self):
        with mock.patch.dict(os.environ, {"FUNDANA_AUTO_MIGRATE": "1"}, clear=False):
            applied = server_mod.prepare_schema(self.cfg)
        self.assertTrue(applied)
        conn = sqlite3.connect(self.cfg.db_path)
        n = conn.execute("SELECT COUNT(*) FROM schema_migration").fetchone()[0]
        conn.close()
        self.assertEqual(n, len(applied))

    def test_up_to_date_schema_is_noop(self):
        with mock.patch.dict(os.environ, {"FUNDANA_AUTO_MIGRATE": "1"}, clear=False):
            server_mod.prepare_schema(self.cfg)
            again = server_mod.prepare_schema(self.cfg)
        self.assertEqual(again, [])


class StrategyEvidenceProvenanceTest(unittest.TestCase):
    """§12：断言值（历史报告）与计算值（季度队列重建）必须分开，不许互相冒充。"""

    def test_asserted_and_computed_are_separated(self):
        from fundana import strategy_evidence as se
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE forward_observation (status TEXT)")
        conn.execute("INSERT INTO forward_observation VALUES ('not_ready')")
        out = se.snapshot(conn, formula_contract="fundana-risk-2026.12.1")
        self.assertEqual(out["research"]["provenance"], "asserted")
        self.assertEqual(out["computed"]["provenance"], "recomputed_from_pit_snapshots")
        # 断言值保留（可追溯），但不得等于计算值，也不得被静默覆盖
        self.assertAlmostEqual(out["research"]["rank_ic"], 0.3722, places=4)
        self.assertLess(out["computed"]["rank_ic_fwd180_mean"], 0.0)
        self.assertNotAlmostEqual(out["research"]["rank_ic"],
                                  out["computed"]["rank_ic_fwd180_mean"], places=2)
        lo, hi = out["computed"]["rank_ic_fwd180_ci95"]
        self.assertLess(lo, 0.0)          # CI 含 0 → 不显著，必须如实体现
        self.assertGreater(hi, 0.0)

    def test_no_matured_cohort_keeps_level_1(self):
        from fundana import strategy_evidence as se
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE forward_observation (status TEXT)")
        conn.execute("INSERT INTO forward_observation VALUES ('not_ready')")
        out = se.snapshot(conn)
        self.assertEqual(out["evidence_level"], se.LEVEL_1)
        self.assertTrue(out["research_only"])


if __name__ == "__main__":
    unittest.main()

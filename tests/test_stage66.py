# -*- coding: utf-8 -*-
"""Stage 6.6 / P0 修复的回归用例。

覆盖四件事：
1. 有效净值日回到"应披露池全量"分母（P0-1），eligible 只做诊断；
2. 等待披露判定同源（P0-1）；
3. 未证实行不覆盖强证据、不作指标终点（P0-2）；
4. 未证实复核与指标重建（P0-2 / P0-3）。
"""
import sqlite3
import unittest

from fundana import navresolve, universe
from fundana.metrics import consistency
from fundana.metrics import engine as engine_mod


class Cfg:
    """最小 cfg 桩：只需要 universe.scope 与 risk 的少数键。"""
    def __init__(self, **sections):
        self.sections = sections

    def get(self, section, key=None, default=None):
        sec = self.sections.get(section) or {}
        if key is None:                     # scope_params 用 cfg.get("universe", default={})
            return sec
        return sec.get(key, default)


def _conn(with_evidence=True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    ev = ", date_evidence TEXT" if with_evidence else ""
    conn.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, type_group TEXT, fund_status TEXT,
                          estab_date TEXT, first_seen_date TEXT);
        CREATE TABLE fund_nav_daily(fcode TEXT NOT NULL, nav_date TEXT NOT NULL,
                                    unit_nav REAL, acc_nav REAL, growth_pct REAL,
                                    nav_source TEXT, raw_sha256 TEXT,
                                    revision_no INTEGER DEFAULT 0%s,
                                    PRIMARY KEY(fcode, nav_date));
        CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
                                 end_date TEXT, start_date TEXT, n_obs INTEGER,
                                 nav_sig TEXT, computed_at TEXT,
                                 PRIMARY KEY(fcode, period_days, formula_contract));
        CREATE TABLE fund_metric_invalid(fcode TEXT, period_days INTEGER,
                                         formula_contract TEXT, end_date TEXT,
                                         invalid_at TEXT, invalid_reason TEXT);
    """ % ev)
    return conn


def _fund(conn, code, *, estab="2023-01-05", status="active"):
    conn.execute("INSERT INTO fund(fcode, type_group, fund_status, estab_date,"
                 " first_seen_date) VALUES(?,?,?,?,?)",
                 (code, "bond", status, estab, "2023-01-05"))


def _nav(conn, code, day, value=1.0, evidence="change"):
    conn.execute("INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, nav_source,"
                 " date_evidence) VALUES(?,?,?,?,?)",
                 (code, day, value, "em_b1", evidence))


class EffectiveDenominatorTest(unittest.TestCase):
    """P0-1：选日用 eligible（F-37），发布资格认应披露池全量。"""

    def _pool(self, conn):
        # 20 只：18 只有净值历史，2 只从无净值；12-09 只有 17 只有净值。
        for i in range(20):
            _fund(conn, "%06d" % i)
        for i in range(18):
            _nav(conn, "%06d" % i, "2026-12-08", 1.0 + i / 1000)
        for i in range(17):
            _nav(conn, "%06d" % i, "2026-12-09", 1.0 + i / 1000)

    def test_effective_date_uses_eligible_but_publication_needs_full_pool(self):
        conn = _conn()
        self._pool(conn)
        rep = universe.coverage_report(conn, Cfg(), "2026-12-09")
        sd = rep["should_disclose"]
        # 12-09：eligible 17/18 = 94.4% → 选日合格；全量 17/20 = 85% → 不许发布。
        self.assertEqual(sd["effective_date"], "2026-12-09")
        self.assertFalse(sd["publish_qualified"])
        self.assertEqual(sd["publish_blocker"], "coverage_below_publish_threshold")
        self.assertAlmostEqual(sd["publish_coverage_pct"], 85.0, places=2)
        self.assertAlmostEqual(sd["effective_coverage_pct"], 94.44, places=1)
        self.assertAlmostEqual(sd["effective_coverage_pct_eligible"], 94.44, places=1)
        # 12-08 全量 18/20 = 90% → 那天才是可发布日期。
        row08 = [r for r in sd["by_date"] if r["date"] == "2026-12-08"][0]
        self.assertAlmostEqual(row08["coverage_pct"], 90.0, places=2)

    def test_not_before_blocks_older_qualified_date(self):
        conn = _conn()
        self._pool(conn)
        rep = universe.coverage_report(conn, Cfg(), "2026-12-09",
                                       not_before="2026-12-10")
        self.assertIsNone(rep["should_disclose"]["effective_date"])
        self.assertFalse(rep["should_disclose"]["publish_qualified"])

    def test_pending_decision_uses_full_pool(self):
        from fundana import daily
        ctx = {"min_coverage_pct": 90.0, "not_before": "2026-12-09",
               "universe": 20,
               "coverage_report": {"should_disclose": {
                   "effective_date": None,
                   "by_date": [{"date": "2026-12-09", "funds": 17,
                                "coverage_pct": 85.0,
                                "coverage_pct_eligible": 94.44}]}}}
        out = daily.pending_disclosure_decision(
            ctx, {"verdict": "normal", "written": 17}, "2026-12-08")
        self.assertTrue(out["defer"])
        self.assertEqual(out["blocked_by"], "coverage_below_publish_threshold")
        self.assertAlmostEqual(out["candidate_coverage_pct"], 85.0, places=2)


class EvidenceUpsertTest(unittest.TestCase):
    """P0-2：弱证据不得覆盖强证据（直接验证 CASE 表达式）。"""

    def test_weak_evidence_does_not_downgrade_strong(self):
        conn = _conn()
        _nav(conn, "000001", "2026-12-09", 1.0, "provider_dated")
        sql = ("INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, nav_source,"
               " date_evidence) VALUES(?,?,?,?,?) ON CONFLICT(fcode, nav_date) DO UPDATE SET"
               " unit_nav=excluded.unit_nav,"
               " date_evidence=CASE"
               " WHEN fund_nav_daily.date_evidence IN ('provider_dated','prev_pair','change')"
               "  AND excluded.date_evidence IN ('flat_unproven','unproven_no_reference')"
               " THEN fund_nav_daily.date_evidence"
               " ELSE excluded.date_evidence END")
        conn.execute(sql, ("000001", "2026-12-09", 1.0, "em_b1", "flat_unproven"))
        got = conn.execute("SELECT date_evidence FROM fund_nav_daily").fetchone()[0]
        self.assertEqual(got, "provider_dated")
        # 反向：强证据可以升级弱证据
        conn.execute("UPDATE fund_nav_daily SET date_evidence='flat_unproven'")
        conn.execute(sql, ("000001", "2026-12-09", 1.0, "tx_nav", "provider_dated"))
        got = conn.execute("SELECT date_evidence FROM fund_nav_daily").fetchone()[0]
        self.assertEqual(got, "provider_dated")


class SeriesEvidenceTest(unittest.TestCase):
    """P0-2：未证实的最新一日不能当指标终点。"""

    def test_unproven_as_of_row_is_excluded(self):
        conn = _conn()
        _nav(conn, "000001", "2026-12-08", 1.0, "change")
        _nav(conn, "000001", "2026-12-09", 1.0, "flat_unproven")
        rows = engine_mod.load_series(conn, "000001", "2026-12-09")
        self.assertEqual([r.nav_date for r in rows], ["2026-12-08"])

    def test_legacy_null_evidence_row_is_kept(self):
        # 0053 之前写入的历史行没有证据标记；NULL 不能被 SQL 三值逻辑当成"未证实"。
        conn = _conn()
        _nav(conn, "000001", "2026-12-07", 1.0, "change")
        _nav(conn, "000001", "2026-12-08", 1.1, None)
        rows = engine_mod.load_series(conn, "000001", "2026-12-08")
        self.assertEqual([r.nav_date for r in rows], ["2026-12-07", "2026-12-08"])

    def test_verified_as_of_row_is_kept(self):
        conn = _conn()
        _nav(conn, "000001", "2026-12-08", 1.0, "change")
        _nav(conn, "000001", "2026-12-09", 1.0, "provider_dated")
        rows = engine_mod.load_series(conn, "000001", "2026-12-09")
        self.assertEqual([r.nav_date for r in rows], ["2026-12-08", "2026-12-09"])


class FakeFetcher:
    def __init__(self, body):
        self.body = body
        self.calls = []

    def get(self, source, key=None, **kw):
        self.calls.append((source, key))
        class R:
            text = self.body
        return R()


class NavResolveTest(unittest.TestCase):
    """P0-2：同日同值才升级；不同日期同值不算证据。"""

    def _body(self, day, value):
        return ('v_jj000001="000001~测试债A~0~0~~%s~%s~0.00~%s~";'
                % (value, value, day))

    def test_same_day_same_value_is_confirmed(self):
        conn = _conn()
        _nav(conn, "000001", "2026-12-09", 1.0, "flat_unproven")
        out = navresolve.confirm(conn, FakeFetcher(self._body("2026-12-09", "1.0000")),
                                 "2026-12-09")
        self.assertEqual(out["resolved"], 1)
        got = conn.execute("SELECT date_evidence FROM fund_nav_daily").fetchone()[0]
        self.assertEqual(got, "provider_dated")

    def test_other_day_same_value_is_not_confirmed(self):
        conn = _conn()
        _nav(conn, "000001", "2026-12-09", 1.0, "flat_unproven")
        out = navresolve.confirm(conn, FakeFetcher(self._body("2026-12-08", "1.0000")),
                                 "2026-12-09")
        self.assertEqual(out["resolved"], 0)
        self.assertEqual(out["date_mismatch"], 1)
        got = conn.execute("SELECT date_evidence FROM fund_nav_daily").fetchone()[0]
        self.assertEqual(got, "flat_unproven")

    def test_value_mismatch_is_not_confirmed(self):
        conn = _conn()
        _nav(conn, "000001", "2026-12-09", 1.0, "flat_unproven")
        out = navresolve.confirm(conn, FakeFetcher(self._body("2026-12-09", "1.0100")),
                                 "2026-12-09")
        self.assertEqual(out["resolved"], 0)
        self.assertEqual(out["value_mismatch"], 1)


class RebuildTest(unittest.TestCase):
    """P0-3：重建先归档再重算，算不出的基金不留旧指标。

    这条用**真实迁移后的 schema**（内存库）：compute_fund 会写 33 列，
    手搓窄表只能测出 "no such column"，测不到重建语义。
    """

    def _real_conn(self):
        from fundana import db as db_mod
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        db_mod.migrate(conn)
        conn.execute("INSERT INTO fund(fcode, name, type_group, fund_status,"
                     " identity_status, estab_date, first_seen_date)"
                     " VALUES('000001','测试债A','bond','active','ok','2023-01-05','2023-01-05')")
        for i in range(1, 40):
            day = "2026-11-%02d" % i if i <= 30 else "2026-12-%02d" % (i - 30)
            conn.execute("INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, nav_source,"
                         " date_evidence) VALUES('000001',?,?,'em_b1','change')",
                         (day, 1.0 + i / 1000))
        conn.execute("INSERT INTO fund_metric(fcode, period_days, formula_contract,"
                     " end_date, nav_sig) VALUES('000001', 30, 'c1', '2026-12-04', 'old')")
        conn.commit()
        return conn

    def test_rebuild_archives_then_recomputes(self):
        conn = self._real_conn()
        out = consistency.rebuild(conn, Cfg(risk={}), as_of="2026-12-09",
                                  codes=["000001"])
        self.assertEqual(out["archived"], 1)
        self.assertEqual(out["failed"], 0)
        self.assertEqual(out["recomputed"], 1)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM fund_metric_invalid"
                                      " WHERE invalid_reason='basis_reset'").fetchone()[0], 1)
        ends = {r[0] for r in conn.execute(
            "SELECT end_date FROM fund_metric WHERE fcode='000001'")}
        self.assertEqual(ends, {"2026-12-09"})

    def test_rebuild_dry_run_keeps_rows(self):
        conn = self._real_conn()
        out = consistency.rebuild(conn, Cfg(risk={}), as_of="2026-12-09",
                                  codes=["000001"], dry_run=True)
        self.assertTrue(out["dry_run"])
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM fund_metric_invalid").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT COUNT(*) FROM fund_metric").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()

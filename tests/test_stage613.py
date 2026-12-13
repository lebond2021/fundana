"""Stage 6.13：F-84 数据集日期语义（datasets.inventory）+ F-78 force 不可绕过。

F-84 的真实形态：概览页曾同时显示「正式净值日 2026-12-10」与「指标日 2026-12-04」，
榜单页按 2026-12-10 的横截面展示，JSON.current 又写 metric_as_of=2026-12-10。
本文件锁定三件事：

1. 冻结值（publication.nav_as_of / metric_as_of）与库内当前值必须分开报告；
2. 指标横截面只能取 end_date<=发布净值日，不得用 MAX(end_date) 越过发布日；
3. `daily --force` 只跳过"内容无变化"的幂等跳过，不能绕过覆盖门禁与 commit 校验。
"""
from __future__ import annotations

import ast
import sqlite3
import unittest
from pathlib import Path

from fundana import coverage_policy, daily, datasets


def _conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE publication (publication_id TEXT PRIMARY KEY, generation INTEGER,
            created_at TEXT, nav_as_of TEXT, metric_as_of TEXT, status TEXT,
            coverage_as_of TEXT, coverage_pct REAL, coverage_qualified INTEGER,
            coverage_basis TEXT, context_id TEXT, coverage_evidence_id TEXT);
        CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, unit_nav REAL);
        CREATE TABLE fund_metric (fcode TEXT, period_days INTEGER, end_date TEXT,
            formula_contract TEXT, computed_at TEXT);
        CREATE TABLE fund_metric_daily (fcode TEXT, as_of TEXT, end_date TEXT,
            computed_at TEXT);
        CREATE TABLE run_context_v2 (context_id TEXT, run_id TEXT, business_date TEXT,
            created_at TEXT, completed_at TEXT, universe_size INTEGER,
            coverage_pct REAL, universe_hash TEXT, coverage_as_of TEXT,
            coverage_evidence_json TEXT, coverage_evidence_id TEXT);
        CREATE TABLE screen_run (run_id TEXT, business_date TEXT, created_at TEXT,
            nav_as_of TEXT, metric_as_of TEXT, status TEXT, screen_contract TEXT,
            universe_count INTEGER, base_pass_count INTEGER);
        CREATE TABLE fund_holding_bond (fcode TEXT, report_period TEXT);
        CREATE TABLE src_zqcc_holding (fcode TEXT, observed_at TEXT);
        CREATE TABLE fund_fee_meta (fcode TEXT, observed_at TEXT);
        CREATE TABLE forward_observation (cohort_id TEXT, fcode TEXT, status TEXT,
            end_date TEXT, computed_at TEXT);
        """
    )
    return conn


class StubCfg:
    def get(self, *keys, default=None):
        if keys[:2] == ("risk", "formula_contract"):
            return "fundana-risk-2026.12.1"
        return default


def _seed(conn, *, pub_nav="2026-12-10", db_nav="2026-12-11"):
    conn.execute("INSERT INTO publication VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                 ("pub1", 100, "2026-12-11T07:43:00+08:00", pub_nav, pub_nav, "committed",
                  pub_nav, 88.88, 1, "coverage_evidence", None, None))
    conn.executemany("INSERT INTO fund_nav_daily VALUES (?,?,?)",
                     [("000001", pub_nav, 1.0), ("000002", db_nav, 1.0)])
    conn.executemany(
        "INSERT INTO fund_metric VALUES (?,?,?,?,?)",
        [("000001", 365, pub_nav, "fundana-risk-2026.12.1", "2026-12-11T07:50:00"),
         ("000002", 365, db_nav, "fundana-risk-2026.12.1", "2026-12-11T12:00:00"),
         ("000001", 90, db_nav, "fundana-risk-2026.12.1", "2026-12-11T12:00:00")])
    conn.execute("INSERT INTO fund_metric_daily VALUES (?,?,?,?)",
                 ("000001", pub_nav, pub_nav, "2026-12-11T07:51:00"))
    conn.execute("INSERT INTO run_context_v2 VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                 ("ctx1", "run1", pub_nav, "2026-12-11T07:40:00+08:00",
                  "2026-12-11T07:42:00+08:00", 8742, 88.88, "uh1", pub_nav,
                  '{"status": "qualified", "computed_at": "2026-12-11T07:41:00+08:00"}',
                  "ev1"))
    conn.execute("INSERT INTO screen_run VALUES (?,?,?,?,?,?,?,?,?)",
                 ("run1", "2026-12-11", "2026-12-11T07:43:00+08:00", pub_nav, pub_nav,
                  "ok", "fundana-screen-2026.11.1", 8720, 3075))
    conn.execute("INSERT INTO fund_holding_bond VALUES (?,?)", ("000001", "2026-09-30"))
    conn.execute("INSERT INTO src_zqcc_holding VALUES (?,?)",
                 ("000001", "2026-11-11T10:00:00+08:00"))
    conn.execute("INSERT INTO fund_fee_meta VALUES (?,?)",
                 ("000001", "2026-12-09T03:00:00+08:00"))
    conn.execute("INSERT INTO forward_observation VALUES (?,?,?,?,?)",
                 ("c1", "000001", "matured", pub_nav, "2026-12-11T07:52:00"))
    conn.execute("INSERT INTO forward_observation VALUES (?,?,?,?,?)",
                 ("c2", "000002", "not_ready", None, "2026-12-11T07:52:00"))
    conn.commit()


def _item(inv, key):
    for it in inv["datasets"]:
        if it["dataset"] == key:
            return it
    raise AssertionError("missing dataset %s" % key)


class DatasetInventoryTest(unittest.TestCase):
    def test_nav_drift_when_db_has_unpublished_date(self):
        conn = _conn()
        _seed(conn)
        inv = datasets.inventory(conn, StubCfg())
        nav = _item(inv, "nav")
        self.assertEqual(nav["as_of"], "2026-12-11")
        self.assertEqual(nav["frozen_value"], "2026-12-10")
        self.assertEqual(nav["status"], "drift")
        self.assertFalse(nav["frozen_matches"])
        self.assertEqual(nav["lag_days"], 0)          # business_date 12-11 - as_of 12-11
        self.assertTrue(any("净值" in w and "不一致" in w for w in inv["warnings"]))

    def test_metric_cross_section_never_exceeds_published_nav(self):
        conn = _conn()
        _seed(conn)
        inv = datasets.inventory(conn, StubCfg())
        metric = _item(inv, "metric")
        # 库内有 12-11 的 365 天指标，但发布净值日是 12-10，横截面必须停在 12-10
        self.assertEqual(metric["as_of"], "2026-12-10")
        self.assertEqual(metric["frozen_value"], "2026-12-10")
        self.assertEqual(metric["frozen_matches"], True)
        self.assertEqual(metric["version"], "fundana-risk-2026.12.1")
        self.assertEqual(metric["rows"], 1)
        self.assertEqual(metric["available_at"], "2026-12-11T07:50:00")

    def test_publication_dataset_is_frozen_and_reports_generation(self):
        conn = _conn()
        _seed(conn)
        pub = _item(datasets.inventory(conn, StubCfg()), "publication")
        self.assertTrue(pub["frozen"])
        self.assertEqual(pub["status"], "frozen")
        self.assertEqual(pub["as_of"], "2026-12-10")
        self.assertEqual(pub["extra"] if "extra" in pub else pub["generation"], 100)
        self.assertEqual(pub["coverage_qualified"], 1)

    def test_coverage_dataset_reads_frozen_evidence_status(self):
        conn = _conn()
        _seed(conn)
        cov = _item(datasets.inventory(conn, StubCfg()), "coverage")
        self.assertEqual(cov["as_of"], "2026-12-10")
        # status 表达"数据集是否冻结/漂移"，证据合格与否是另一个字段，不得混用
        self.assertEqual(cov["status"], "frozen")
        self.assertEqual(cov["evidence_status"], "qualified")
        self.assertTrue(cov["has_evidence"])
        self.assertEqual(cov["available_at"], "2026-12-11T07:41:00+08:00")
        self.assertTrue(cov["frozen"])

    def test_coverage_dataset_without_evidence_is_unverified_not_qualified(self):
        conn = _conn()
        _seed(conn)
        conn.execute("UPDATE run_context_v2 SET coverage_evidence_json=NULL,"
                     " coverage_as_of=NULL, coverage_evidence_id=NULL")
        cov = _item(datasets.inventory(conn, StubCfg()), "coverage")
        self.assertIsNone(cov["as_of"])
        self.assertEqual(cov["status"], "unverified")
        self.assertFalse(cov["has_evidence"])
        self.assertIsNone(cov["evidence_status"])
        self.assertIn("没有冻结覆盖证据", cov["status_reason"])
        self.assertIn("不等于当天覆盖合格", cov["note"])

    def test_empty_database_reports_unknown_instead_of_today(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        inv = datasets.inventory(conn, StubCfg())
        for key in ("nav", "metric", "publication"):
            it = _item(inv, key)
            self.assertIsNone(it["as_of"])
            self.assertEqual(it["status"], "unknown")
        # F-92：没有发布上下文时，池必须显式 unbound，不能当作"未知日期"糊过去
        pool = _item(inv, "pool")
        self.assertIsNone(pool["as_of"])
        self.assertEqual(pool["status"], "unbound")
        self.assertEqual(pool["binding"], "unbound")
        self.assertTrue(inv["warnings"])
        self.assertEqual(inv["publication"]["nav_as_of"], None)


class ForceCannotBypassCoverageTest(unittest.TestCase):
    """`--force` 只作用于签名幂等跳过，不得作用于覆盖门禁与 commit。"""

    def test_publish_gate_has_no_force_parameter(self):
        import inspect
        sig = inspect.signature(daily.publish_gate)
        self.assertNotIn("force", sig.parameters)

    def test_unqualified_policy_is_not_allowed_in_active_pilot(self):
        ctx = {"coverage_report": {"should_disclose": {"publish_qualified": False}},
               "coverage_policy": {"mode": "active_pilot", "qualified": False,
                                   "blocked_by": ["due_coverage_below_97"]}}
        gate = daily.publish_gate(ctx)
        self.assertFalse(gate["allowed"])
        self.assertFalse(gate["policy_qualified"])
        # 即使旧 90% 线通过，active_pilot 也不放行
        ctx2 = {"coverage_report": {"should_disclose": {"publish_qualified": True}},
                "coverage_policy": {"mode": "active_pilot", "qualified": False,
                                    "blocked_by": ["due_coverage_below_97"]}}
        self.assertFalse(daily.publish_gate(ctx2)["allowed"])
        # formal 档两条都要过
        ctx3 = {"coverage_report": {"should_disclose": {"publish_qualified": False}},
                "coverage_policy": {"mode": "formal", "qualified": True, "blocked_by": []}}
        self.assertFalse(daily.publish_gate(ctx3)["allowed"])
        self.assertEqual(coverage_policy.normalize_mode(None), "active_pilot")

    def test_no_force_guard_wraps_publish_commit(self):
        src = Path(daily.__file__).read_text(encoding="utf-8")
        tree = ast.parse(src)
        offenders = []
        for node in ast.walk(tree):
            if not isinstance(node, ast.If):
                continue
            test_src = ast.dump(node.test)
            if "force" not in test_src:
                continue
            body_src = ast.dump(ast.Module(body=node.body, type_ignores=[]))
            if "publish" in body_src and ("commit" in body_src or "build" in body_src):
                offenders.append(node.lineno)
        self.assertEqual(offenders, [], "publish.commit/build 不得被 force 分支包住")
        # 并且 force 分支本身只影响 should_skip 的返回值
        self.assertIn('return False, "force"', src)


class GuardWriteTest(unittest.TestCase):
    """F-80 第二层：重大非迁移写入必须能证明"有恢复点"，否则拒绝执行。"""

    def _ledger(self, conn):
        conn.executescript(
            """
            CREATE TABLE recovery_point (point_id TEXT PRIMARY KEY, created_at TEXT NOT NULL,
                kind TEXT NOT NULL, path TEXT, total_bytes INTEGER, schema_version TEXT,
                generation INTEGER, verified INTEGER NOT NULL DEFAULT 0, verified_at TEXT,
                protected INTEGER NOT NULL DEFAULT 0, includes_raw INTEGER NOT NULL DEFAULT 0,
                notes TEXT);
            """
        )

    def _point(self, conn, tmp, *, hours_ago=1.0, protected=True, raw=True, verified=1):
        from datetime import datetime, timedelta
        path = Path(tmp) / ("pkg-%s-%s" % (protected, raw))
        path.mkdir(parents=True, exist_ok=True)
        created = (datetime.now().astimezone() - timedelta(hours=hours_ago)).isoformat()
        conn.execute(
            "INSERT INTO recovery_point VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (path.name, created, "protected" if protected else "daily", str(path), 100,
             "0064_coverage_evidence_and_guard.sql", 100, verified, created,
             1 if protected else 0, 1 if raw else 0, "{}"))
        conn.commit()
        return str(path)

    def test_dry_run_is_allowed_without_ledger(self):
        from fundana import guards
        conn = sqlite3.connect(":memory:")
        res = guards.guard_write(conn, kind="repair-metrics", dry_run=True)
        self.assertTrue(res["ok"])
        self.assertEqual(res["skipped"], "dry_run")
        self.assertEqual(res["risk"], guards.RISK_CRITICAL)

    def test_missing_ledger_blocks_real_write(self):
        from fundana import guards
        conn = sqlite3.connect(":memory:")
        with self.assertRaises(guards.GuardBlocked) as ctx:
            guards.guard_write(conn, kind="nav-retract")
        self.assertEqual(ctx.exception.code, guards.BLOCK_LEDGER_UNAVAILABLE)

    def test_missing_point_blocks(self):
        from fundana import guards
        conn = sqlite3.connect(":memory:")
        self._ledger(conn)
        with self.assertRaises(guards.GuardBlocked) as ctx:
            guards.guard_write(conn, kind="holdings-repair")
        self.assertEqual(ctx.exception.code, guards.BLOCK_RECOVERY_MISSING)
        self.assertIn("24h", ctx.exception.detail)

    def test_critical_requires_protected_and_raw(self):
        from fundana import guards
        import tempfile
        conn = sqlite3.connect(":memory:")
        self._ledger(conn)
        with tempfile.TemporaryDirectory() as tmp:
            self._point(conn, tmp, protected=False, raw=True)
            with self.assertRaises(guards.GuardBlocked):
                guards.guard_write(conn, kind="repair-metrics")
            self._point(conn, tmp, protected=True, raw=False)
            with self.assertRaises(guards.GuardBlocked):
                guards.guard_write(conn, kind="repair-metrics")
            good = self._point(conn, tmp, protected=True, raw=True)
            res = guards.guard_write(conn, kind="repair-metrics")
            self.assertTrue(res["ok"])
            self.assertEqual(res["point"]["path"], good)
            self.assertTrue(res["point"]["protected"])
            self.assertTrue(res["point"]["includes_raw"])

    def test_medium_accepts_older_pack_without_raw(self):
        from fundana import guards
        import tempfile
        conn = sqlite3.connect(":memory:")
        self._ledger(conn)
        with tempfile.TemporaryDirectory() as tmp:
            self._point(conn, tmp, hours_ago=48, protected=False, raw=False)
            res = guards.guard_write(conn, kind="lifecycle-sync")
            self.assertTrue(res["ok"])
            self.assertEqual(res["risk"], guards.RISK_MEDIUM)

    def test_stale_pack_is_rejected(self):
        from fundana import guards
        import tempfile
        conn = sqlite3.connect(":memory:")
        self._ledger(conn)
        with tempfile.TemporaryDirectory() as tmp:
            self._point(conn, tmp, hours_ago=30, protected=True, raw=True)
            with self.assertRaises(guards.GuardBlocked) as ctx:
                guards.guard_write(conn, kind="repair-metrics")
            self.assertEqual(ctx.exception.code, guards.BLOCK_RECOVERY_MISSING)

    def test_write_risk_table_covers_named_commands(self):
        from fundana import guards
        for kind in ("repair-metrics", "holdings-repair", "corporate-actions",
                     "nav-retract", "republish", "publish", "prune-contracts",
                     "lifecycle-sync", "fees-recompute", "nav-fuse"):
            self.assertIn(kind, guards.WRITE_RISK)


if __name__ == "__main__":
    unittest.main()

class AssessVerdictTest(unittest.TestCase):
    """assess_publication 的五种判定：证据不足 ≠ 不合格。"""

    def _ev(self, **kw):
        ev = {"schema_version": "coverage-evidence-2026.12.2",
              "target_nav_date": "2026-12-10", "qualified": True,
              "status": "qualified", "denominator_sums_ok": True,
              "evidence_id": "ev1", "blocked_by": [],
              "full_88": {"pct": 88.9}, "due_97": {"pct": 97.3},
              "legacy_90": {"pct": 88.9}}
        ev.update(kw)
        return ev

    def _verdict(self, ev, nav="2026-12-10"):
        from fundana import coverage_evidence as ce
        return ce.assess_publication(ev, publication_id="p", run_id="r",
                                     nav_as_of=nav, business_date="2026-12-11")

    def test_qualified(self):
        rec = self._verdict(self._ev())
        self.assertEqual(rec["verdict"], "qualified")
        self.assertEqual(rec["codes"], [])

    def test_unbound_is_not_unqualified(self):
        rec = self._verdict(self._ev(qualified=False, status="unbound"))
        self.assertEqual(rec["verdict"], "unbound")
        self.assertIn("coverage_evidence_unbound", rec["codes"])

    def test_incomplete_and_inconsistent_keep_their_own_verdict(self):
        self.assertEqual(
            self._verdict(self._ev(qualified=False, status="incomplete"))["verdict"],
            "incomplete")
        self.assertEqual(
            self._verdict(self._ev(qualified=False, status="inconsistent"))["verdict"],
            "inconsistent")

    def test_explicit_gate_failure_is_unqualified(self):
        rec = self._verdict(self._ev(qualified=False, status="unqualified"))
        self.assertEqual(rec["verdict"], "unqualified")

    def test_date_mismatch_kept_separate(self):
        rec = self._verdict(self._ev(), nav="2026-12-09")
        self.assertEqual(rec["verdict"], "date_mismatch")
        self.assertIn("coverage_date_mismatch", rec["codes"])



if __name__ == "__main__":
    unittest.main()


class AttachBuyableTest(unittest.TestCase):
    """榜单「可申购」列：数据在 fund_buyable_daily 里，必须 join 进榜单行。"""

    def _conn(self, rows=(("a1", "confirmed_yes"), ("a2", "confirmed_no"),
                          ("a3", "unknown"))):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.execute("CREATE TABLE fund_buyable_daily (fcode TEXT, business_date TEXT,"
                     " purchase_status TEXT, redemption_status TEXT, buyable_state TEXT,"
                     " next_open_date TEXT, min_purchase REAL, fee_pct REAL)")
        for code, st in rows:
            conn.execute("INSERT INTO fund_buyable_daily (fcode, business_date, buyable_state)"
                         " VALUES (?,?,?)", (code, "2026-12-11", st))
        return conn

    def test_attach_states_and_missing(self):
        from fundana.api import server
        conn = self._conn()
        out = [{"fcode": "a1"}, {"fcode": "a2"}, {"fcode": "zz"}, {}]
        server.Handler._attach_buyable(conn, out)
        self.assertEqual(out[0]["buyable_state"], "confirmed_yes")
        self.assertEqual(out[0]["buyable_as_of"], "2026-12-11")
        self.assertTrue(out[0]["buyable_label"])
        self.assertEqual(out[1]["buyable_state"], "confirmed_no")
        self.assertEqual(out[2]["buyable_label"], "未提供")
        self.assertIsNone(out[2]["buyable_as_of"])
        self.assertEqual(out[3]["buyable_label"], "未提供")

    def test_no_table_is_noop(self):
        from fundana.api import server
        conn = sqlite3.connect(":memory:")
        out = [{"fcode": "a1"}]
        server.Handler._attach_buyable(conn, out)
        self.assertNotIn("buyable_state", out[0])

    def test_latest_date_only(self):
        from fundana.api import server
        conn = self._conn()
        conn.execute("INSERT INTO fund_buyable_daily (fcode, business_date, buyable_state)"
                     " VALUES ('old','2026-12-01','confirmed_no')")
        out = [{"fcode": "old"}]
        server.Handler._attach_buyable(conn, out)
        # 旧日期的状态不能冒充今天：显式 None + 「未提供」
        self.assertIsNone(out[0]["buyable_state"])
        self.assertEqual(out[0]["buyable_label"], "未提供")
        self.assertIsNone(out[0]["buyable_as_of"])
        conn.close()

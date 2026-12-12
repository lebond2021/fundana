"""C 批（F-04/F-05/F-06/F-16）：三池口径、缺口发现、健康页统一。

这些用例对应第四阶段确认的缺陷，不是"补覆盖率"用的装饰：
  F-04 有效净值日双口径     → 应披露池才是分母，健康页与门禁共用同一套定义
  F-05 236 只新基金永久排除 → no_nav_never / unknown_lifecycle 进分母并单列
  F-06 缺口队列三个盲区     → 当天缺失 / 历史单日 / 从未净值都要入队，且退避限速
"""
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fundana import ops_health, universe

CN = timezone(timedelta(hours=8))


def _now() -> datetime:
    return datetime(2026, 12, 8, 9, 0, tzinfo=CN)


class _Cfg:
    def __init__(self, root, ops=None, universe_cfg=None):
        self.root = Path(root)
        self._data = {"ops": ops or {}, "universe": universe_cfg or {},
                      "paths": {"state_dir": "var/state"}}

    def get(self, *keys, default=None):
        node = self._data
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, type_group TEXT, fund_status TEXT,
                          estab_date TEXT, first_seen_date TEXT);
        CREATE TABLE fund_nav_daily(fcode TEXT NOT NULL, nav_date TEXT NOT NULL,
                                    unit_nav REAL, PRIMARY KEY(fcode, nav_date));
        CREATE TABLE screen_run(run_id TEXT PRIMARY KEY, status TEXT, created_at TEXT,
                                nav_as_of TEXT);
        CREATE TABLE screen_run_input(run_id TEXT, fcode TEXT, passed INTEGER);
        CREATE TABLE nav_gap_queue(
            fcode TEXT NOT NULL, gap_date TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0, first_seen_at TEXT NOT NULL,
            last_attempt_at TEXT, last_status TEXT, resolved_at TEXT,
            reason TEXT, priority INTEGER NOT NULL DEFAULT 100,
            next_attempt_at TEXT, gave_up_at TEXT, context_id TEXT,
            PRIMARY KEY(fcode, gap_date));
    """)
    return conn


def _fund(conn, code, *, estab="2023-01-05", status="active", navs=(), seen="2023-01-05"):
    conn.execute("INSERT INTO fund(fcode, type_group, fund_status, estab_date,"
                 " first_seen_date) VALUES(?,?,?,?,?)",
                 (code, "bond", status, estab, seen))
    conn.executemany("INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav) VALUES(?,?,1.0)",
                     [(code, d) for d in navs])


class ThreePoolTest(unittest.TestCase):
    """F-04/F-05：分母语义。"""

    def setUp(self):
        self.conn = _conn()
        self.cfg = _Cfg(tempfile.gettempdir())
        bd = "2026-12-08"
        # 6 只：2 只有当天净值 / 2 只宽限期内无净值 / 1 只超期无净值 / 1 只元数据缺失
        _fund(self.conn, "A1", navs=(bd,))
        _fund(self.conn, "A2", navs=(bd,))
        _fund(self.conn, "B1", estab="2026-11-01")
        _fund(self.conn, "B2", estab="2026-11-20")
        _fund(self.conn, "C1", estab="2023-01-05")
        _fund(self.conn, "D1", estab=None, seen=None)
        self.conn.commit()

    def test_pool_sizes_and_membership(self):
        pools = universe.build_pools(self.conn, self.cfg, "2026-12-08", None)
        self.assertEqual(pools["monitor_size"], 6)
        # 分母 = 应披露池 = 有净值的 + 宽限期内 + 超期无净值 + 元数据缺失
        self.assertEqual(pools["should_disclose_size"], 6)
        self.assertEqual(pools["screening_size"], 2)     # 只有当天真有净值的
        self.assertEqual(pools["unknown_lifecycle"], 1)
        self.assertEqual(pools["pending_size"], 2)
        self.assertEqual(pools["by_reason"]["no_nav_never"], 1)
        self.assertEqual(pools["by_reason"]["grace_new_fund"], 2)
        self.assertEqual(pools["by_reason"]["unknown_lifecycle"], 1)

    def test_excluded_funds_are_only_proven_dead_or_stale(self):
        _fund(self.conn, "E1", status="liquidated", navs=("2026-11-01",))
        _fund(self.conn, "E2", navs=("2024-01-01",))     # 超 max_stale_days
        self.conn.commit()
        pools = universe.build_pools(self.conn, self.cfg, "2026-12-08", None)
        reasons = {r["fcode"]: r["reason"] for r in pools["excluded"]}
        self.assertEqual(reasons.get("E1"), "lifecycle_liquidated")
        self.assertEqual(reasons.get("E2"), "stale_no_nav")
        self.assertEqual(pools["should_disclose_size"], 6)   # 被排除的两只不进分母

    def test_never_had_nav_fund_is_not_dropped_from_denominator(self):
        """F-05 的核心断言：236 只新基金不能再从分母里消失。"""
        cov = universe.coverage_report(self.conn, self.cfg, "2026-12-08", None)
        self.assertEqual(cov["should_disclose"]["size"], 6)
        self.assertEqual(cov["should_disclose"]["coverage_pct"], round(100 * 2 / 6, 2))

    def test_effective_date_ignores_funds_without_any_nav(self):
        """F-37：从无净值的成员不能把有效净值日拖回去（覆盖率仍然如实报 33%）。"""
        cov = universe.coverage_report(self.conn, self.cfg, "2026-12-08", None)
        # 有净值历史的只有 A1/A2，它们 12-08 都有值 → 有效日 = 12-08
        self.assertEqual(cov["should_disclose"]["effective_date"], "2026-12-08")
        self.assertEqual(cov["should_disclose"]["effective_coverage_pct"], 100.0)
        # 但对外覆盖率口径不变：2/6
        self.assertEqual(cov["should_disclose"]["coverage_pct"], round(100 * 2 / 6, 2))

    def test_denominator_gap_conflict_is_reported(self):
        # 筛选池 2/2 = 100% 达标，应披露池 2/6 = 33% —— 旧口径会只报前者
        cov = universe.coverage_report(self.conn, self.cfg, "2026-12-08", None)
        self.assertEqual(cov["screening"]["coverage_pct"], 100.0)
        joined = " ".join(cov["conflicts"])
        self.assertIn("denominator_gap", joined)
        self.assertIn("unknown_lifecycle_in_denominator", joined)

    def test_new_fund_backfill_rate_is_separate_from_threshold(self):
        _fund(self.conn, "N1", estab="2026-12-01", seen="2026-12-01", navs=("2026-12-08",))
        _fund(self.conn, "N2", estab="2026-12-02", seen="2026-12-02")
        self.conn.commit()
        cov = universe.coverage_report(self.conn, self.cfg, "2026-12-08", None)
        self.assertEqual(cov["new_funds"]["size"], 2)
        self.assertEqual(cov["new_funds"]["with_nav"], 1)
        self.assertEqual(cov["new_funds"]["backfill_pct"], 50.0)

    def test_universe_hash_ignores_order(self):
        a = universe.build_pools(self.conn, self.cfg, "2026-12-08", None)
        b = universe.build_pools(self.conn, self.cfg, "2026-12-08", None)
        self.assertEqual(a["universe_hash"], b["universe_hash"])
        self.assertEqual(a["screening_hash"], b["screening_hash"])


class DiscoverGapsTest(unittest.TestCase):
    """F-06：三个盲区各一条用例。"""

    def setUp(self):
        self.conn = _conn()
        self.cfg = _Cfg(tempfile.gettempdir())
        self.bd = "2026-12-08"
        self.as_of = "2026-12-05"

    def _enqueue(self, **kw):
        return ops_health.discover_gaps(self.conn, self.cfg, self.bd,
                                        as_of=self.as_of, now=_now(), **kw)

    def test_missing_on_as_of_enters_queue_even_when_coverage_is_high(self):
        # 10 只里 9 只有 12-05 净值，整日覆盖 90%：旧逻辑（<50% 才发现）永远不入队
        for i in range(9):
            _fund(self.conn, "A%02d" % i, navs=("2026-12-04", self.as_of))
        _fund(self.conn, "A99", navs=("2026-12-04",))
        self.conn.commit()
        out = self._enqueue()
        self.assertEqual(out["missing_on_as_of"], 1)
        rows = self.conn.execute("SELECT fcode, reason, priority FROM nav_gap_queue").fetchall()
        self.assertEqual([(r["fcode"], r["reason"]) for r in rows],
                         [("A99", "missing_on_as_of")])
        self.assertEqual(rows[0]["priority"], 5)

    def test_base_pass_fund_gets_highest_priority(self):
        self.conn.execute("INSERT INTO screen_run VALUES('r1','success','2026-12-04T10:00:00','2026-12-05')")
        self.conn.execute("INSERT INTO screen_run_input VALUES('r1','A01',1)")
        for i in range(3):
            _fund(self.conn, "A%02d" % i, navs=("2026-12-04",))
        self.conn.commit()
        self._enqueue()
        prio = {r["fcode"]: r["priority"] for r in
                self.conn.execute("SELECT fcode, priority FROM nav_gap_queue")}
        self.assertEqual(prio["A01"], 1)
        self.assertEqual(prio["A00"], 5)

    def test_historical_single_day_gap_is_found(self):
        _fund(self.conn, "H1", navs=("2026-12-01", "2026-12-03", self.as_of))
        self.conn.commit()
        out = self._enqueue()
        self.assertGreaterEqual(out["historical_gap"], 1)
        rows = {(r["fcode"], r["gap_date"]): r["reason"] for r in self.conn.execute(
            "SELECT fcode, gap_date, reason FROM nav_gap_queue")}
        self.assertEqual(rows.get(("H1", "2026-12-02")), "historical_gap")

    def test_never_nav_fund_is_enqueued(self):
        _fund(self.conn, "N1", estab="2023-01-05")          # 从没净值
        _fund(self.conn, "U1", estab=None, seen=None)       # 元数据缺失
        self.conn.commit()
        out = self._enqueue()
        self.assertEqual(out["never_nav"], 2)
        rows = {(r["fcode"]): r["reason"] for r in self.conn.execute(
            "SELECT fcode, reason FROM nav_gap_queue")}
        self.assertEqual(rows.get("N1"), "never_nav")
        self.assertEqual(rows.get("U1"), "never_nav")

    def test_rerun_keeps_first_seen_and_raises_priority(self):
        _fund(self.conn, "A00", navs=("2026-12-04",))
        self.conn.commit()
        first = self._enqueue()
        again = self._enqueue()
        self.assertEqual((first["enqueued"], again["enqueued"]), (1, 0))
        row = self.conn.execute("SELECT first_seen_at, attempts FROM nav_gap_queue").fetchone()
        self.assertEqual(row["first_seen_at"], _now().isoformat(timespec="seconds"))
        self.assertEqual(row["attempts"], 0)

    def test_gave_up_gap_still_counts_as_open(self):
        _fund(self.conn, "A00", navs=("2026-12-04",))
        self.conn.commit()
        self._enqueue()
        for _ in range(5):
            ops_health.mark_gap(self.conn, "A00", self.as_of, "still_missing", now=_now())
        stats = ops_health.gap_stats(self.conn, now=_now())
        self.assertEqual((stats["open"], stats["gave_up"]), (1, 1))
        self.assertEqual(ops_health.take_gaps(self.conn, now=_now()), [])

    def test_backoff_delays_retry(self):
        _fund(self.conn, "A00", navs=("2026-12-04",))
        self.conn.commit()
        self._enqueue()
        ops_health.mark_gap(self.conn, "A00", self.as_of, "still_missing", now=_now())
        self.assertEqual(ops_health.take_gaps(self.conn, now=_now()), [])
        later = _now() + timedelta(minutes=61)
        self.assertEqual([r["fcode"] for r in ops_health.take_gaps(self.conn, now=later)],
                         ["A00"])


class HealthPoolTest(unittest.TestCase):
    """F-16：健康页与门禁共用同一套定义，并把其他口径单列出来。"""

    def setUp(self):
        self.conn = _conn()
        self.cfg = _Cfg(tempfile.gettempdir())

    def test_nav_block_reports_three_pools(self):
        for i in range(10):
            _fund(self.conn, "A%02d" % i, navs=("2026-12-08",) if i < 9 else ())
        self.conn.commit()
        block = ops_health._nav_block(self.conn, self.cfg, _now())
        self.assertEqual(block["pools"]["should_disclose"]["size"], 10)
        self.assertEqual(block["pools"]["should_disclose"]["coverage_pct"], 90.0)
        self.assertEqual(block["pools"]["screening"]["size"], 9)
        self.assertEqual(block["excluded"]["unknown_lifecycle"], 0)
        self.assertEqual(block["effective_date"], "2026-12-08")

    def test_health_and_gate_share_one_denominator(self):
        for i in range(4):
            _fund(self.conn, "A%02d" % i, navs=("2026-12-08",) if i < 2 else ())
        self.conn.commit()
        block = ops_health._nav_block(self.conn, self.cfg, _now())
        report = universe.coverage_report(self.conn, self.cfg, "2026-12-08", None)
        self.assertEqual(block["pools"]["should_disclose"]["size"],
                         report["should_disclose"]["size"])
        self.assertEqual(block["pools"]["should_disclose"]["coverage_pct"],
                         report["should_disclose"]["coverage_pct"])

    def test_ctx_recompute_mismatch_warns(self):
        self.conn.executescript("""
            CREATE TABLE run_context(business_date TEXT PRIMARY KEY, run_id TEXT,
                nav_as_of TEXT, metric_as_of TEXT, universe_size INTEGER,
                covered_on_as_of INTEGER, coverage_pct REAL, universe_hash TEXT,
                type_codes TEXT, source TEXT, created_at TEXT, screen_run_id TEXT);
        """)
        for i in range(10):
            _fund(self.conn, "A%02d" % i, navs=("2026-12-08",) if i < 9 else ())
        self.conn.execute(
            "INSERT INTO run_context VALUES('2026-12-08','r1','2026-12-08','2026-12-08',"
            "10,10,100.0,'h','bond','universe_scope_v1','2026-12-08T09:00:00','s1')")
        self.conn.commit()
        block = ops_health._nav_block(self.conn, self.cfg, _now())
        self.assertEqual(block["source"], "run_context")
        # F-100：冲突改名并且两个口径同时暴露；10pp 的差必须升级为 warn。
        self.assertTrue(any("published_vs_current_candidate" in c
                            for c in block["conflicts"]))
        self.assertEqual(block["coverage"]["published"]["coverage_pct"], 100.0)
        self.assertEqual(block["coverage"]["current_candidate"]["coverage_pct"], 90.0)
        self.assertEqual(block["coverage"]["delta_pp"], 10.0)
        self.assertEqual(block["status"], "warn")


if __name__ == "__main__":
    unittest.main()

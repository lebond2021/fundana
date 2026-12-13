"""P0-1：僵尸 run 回收、缺口队列、日更健康快照的单元测试。"""
import json
import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from fundana import db, ops_health

CN = db.CN


def _now() -> datetime:
    return datetime(2026, 11, 20, 8, 0, 0, tzinfo=CN)


def _ts(delta_minutes: float = 0.0) -> str:
    return (_now() + timedelta(minutes=delta_minutes)).isoformat(timespec="seconds")


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""
        CREATE TABLE run(
            run_id TEXT PRIMARY KEY, mode TEXT, started_at TEXT, finished_at TEXT,
            status TEXT, config_hash TEXT, code_version TEXT, notes TEXT,
            heartbeat_at TEXT, abandon_reason TEXT);
        CREATE TABLE nav_gap_queue(
            fcode TEXT NOT NULL, gap_date TEXT NOT NULL,
            attempts INTEGER NOT NULL DEFAULT 0, first_seen_at TEXT NOT NULL,
            last_attempt_at TEXT, last_status TEXT, resolved_at TEXT,
            reason TEXT, priority INTEGER NOT NULL DEFAULT 100,
            next_attempt_at TEXT, gave_up_at TEXT, context_id TEXT,
            PRIMARY KEY(fcode, gap_date));
        CREATE TABLE fund(fcode TEXT PRIMARY KEY, type_group TEXT, fund_status TEXT);
        CREATE TABLE fund_nav_daily(
            fcode TEXT NOT NULL, nav_date TEXT NOT NULL, unit_nav REAL,
            PRIMARY KEY(fcode, nav_date));
        CREATE TABLE publication(
            publication_id TEXT PRIMARY KEY, run_id TEXT, generation INTEGER,
            created_at TEXT, revision_path TEXT, manifest_sha256 TEXT, status TEXT,
            nav_as_of TEXT);
        CREATE TABLE publication_gate(
            publication_id TEXT PRIMARY KEY, run_id TEXT, status TEXT,
            blocks_json TEXT, warnings_json TEXT, checks_json TEXT, created_at TEXT);
    """)
    return conn


def _add_run(conn, run_id, status="running", started=-120.0, heartbeat=-5.0,
             finished=None):
    conn.execute(
        "INSERT INTO run(run_id, mode, started_at, finished_at, status, config_hash,"
        " code_version, notes, heartbeat_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (run_id, "daily", _ts(started), _ts(finished) if finished is not None else None,
         status, "h", "0.1.0", None, _ts(heartbeat) if heartbeat is not None else None))
    conn.commit()


class _Cfg:
    """最小 Config 替身：只要 get(*keys) 与 root。"""

    def __init__(self, root, ops=None, types=("bond",)):
        self.root = Path(root)
        self._data = {"ops": ops or {}, "universe": {"types": list(types)},
                      "paths": {"state_dir": "var/state"}}

    def get(self, *keys, default=None):
        node = self._data
        for key in keys:
            if not isinstance(node, dict) or key not in node:
                return default
            node = node[key]
        return node

    @property
    def app(self):
        return self._data

    @property
    def db_path(self):
        return self.root / "var" / "db" / "test.db"


class StaleRunTest(unittest.TestCase):
    def test_stale_only_when_heartbeat_silent(self):
        conn = _conn()
        _add_run(conn, "dead", heartbeat=-120.0)      # 沉默 2 小时
        _add_run(conn, "alive", heartbeat=-1.0)       # 刚刚还在写阶段
        stale = [r["run_id"] for r in ops_health.stale_runs(conn, 45, now=_now())]
        self.assertEqual(stale, ["dead"])
        self.assertEqual(ops_health.stale_runs(conn, 45, now=_now())[0]["silent_minutes"],
                         120.0)

    def test_missing_heartbeat_falls_back_to_started_at(self):
        conn = _conn()
        _add_run(conn, "old", heartbeat=None, started=-300.0)
        self.assertEqual([r["run_id"] for r in ops_health.stale_runs(conn, 45, now=_now())],
                         ["old"])

    def test_finished_run_is_never_stale(self):
        conn = _conn()
        _add_run(conn, "done", status="success", heartbeat=-600.0, finished=-600.0)
        self.assertEqual(ops_health.stale_runs(conn, 45, now=_now()), [])


class ReapTest(unittest.TestCase):
    def test_dry_run_does_not_write(self):
        conn = _conn()
        _add_run(conn, "dead", heartbeat=-120.0)
        victims = ops_health.reap(conn, 45, now=_now(), dry_run=True)
        self.assertEqual([v["run_id"] for v in victims], ["dead"])
        self.assertEqual(conn.execute("SELECT status FROM run").fetchone()[0], "running")

    def test_marks_abandoned_with_reason_and_finish_time(self):
        conn = _conn()
        _add_run(conn, "dead", heartbeat=-120.0)
        reaped = ops_health.reap(conn, 45, now=_now())
        self.assertEqual(len(reaped), 1)
        row = conn.execute("SELECT * FROM run WHERE run_id='dead'").fetchone()
        self.assertEqual(row["status"], "abandoned")
        self.assertEqual(row["abandon_reason"], "heartbeat_silent_120.0min")
        self.assertEqual(row["finished_at"], _ts(0))
        self.assertIn("看门狗", row["notes"])

    def test_second_call_is_noop(self):
        conn = _conn()
        _add_run(conn, "dead", heartbeat=-120.0)
        ops_health.reap(conn, 45, now=_now())
        self.assertEqual(ops_health.reap(conn, 45, now=_now()), [])

    def test_success_and_failed_are_untouched(self):
        conn = _conn()
        _add_run(conn, "ok", status="success", heartbeat=-900.0, finished=-900.0)
        _add_run(conn, "bad", status="failed", heartbeat=-900.0, finished=-900.0)
        ops_health.reap(conn, 45, now=_now())
        self.assertEqual({r[0] for r in conn.execute("SELECT status FROM run")},
                         {"success", "failed"})

    def test_stale_minutes_reads_config_with_floor(self):
        self.assertEqual(ops_health.stale_minutes(_Cfg("/tmp", {"stale_run_minutes": 90})), 90)
        self.assertEqual(ops_health.stale_minutes(_Cfg("/tmp", {"stale_run_minutes": 1})), 5)
        self.assertEqual(ops_health.stale_minutes(_Cfg("/tmp", {"stale_run_minutes": "x"})), 45)


class GapQueueTest(unittest.TestCase):
    def test_enqueue_dedupes_and_keeps_first_seen(self):
        conn = _conn()
        self.assertEqual(ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")],
                                                 now=_now()), 1)
        self.assertEqual(ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")],
                                                 now=_now()), 0)
        row = conn.execute("SELECT * FROM nav_gap_queue").fetchone()
        self.assertEqual(row["first_seen_at"], _ts(0))
        self.assertEqual(row["attempts"], 0)

    def test_take_gaps_orders_by_date_then_attempts(self):
        conn = _conn()
        ops_health.enqueue_gaps(conn, [("000002", "2026-11-04"), ("000001", "2026-11-05"),
                                       ("000003", "2026-11-04")], now=_now())
        conn.execute("UPDATE nav_gap_queue SET attempts=3 WHERE fcode='000003'")
        conn.commit()
        self.assertEqual([r["fcode"] for r in ops_health.take_gaps(conn)],
                         ["000002", "000003", "000001"])

    def test_mark_gap_resolved_hides_from_open(self):
        conn = _conn()
        ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")], now=_now())
        ops_health.mark_gap(conn, "000001", "2026-11-04", "ok", resolved=True, now=_now())
        self.assertEqual(ops_health.take_gaps(conn), [])
        stats = ops_health.gap_stats(conn, now=_now())
        self.assertEqual((stats["open"], stats["resolved_7d"]), (0, 1))

    def test_resolved_older_than_7d_is_excluded(self):
        conn = _conn()
        ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")], now=_now())
        ops_health.mark_gap(conn, "000001", "2026-11-04", "ok", resolved=True, now=_now())
        stats = ops_health.gap_stats(conn, now=_now() + timedelta(days=10))
        self.assertEqual(stats["resolved_7d"], 0)

    def test_missing_codes_on_only_flags_single_day_gap(self):
        conn = _conn()
        conn.executemany("INSERT INTO fund VALUES(?, 'bond', 'active')",
                         [("000001",), ("000002",), ("000003",)])
        conn.executemany("INSERT INTO fund_nav_daily VALUES(?,?,1.0)", [
            # 000001：前后都有，只缺 11-04 → 真缺口
            ("000001", "2026-11-03"), ("000001", "2026-11-05"),
            # 000002：后面再也没有数据 → 清盘/长期缺数，不入队
            ("000002", "2026-11-03"),
            # 000003：11-04 有数据
            ("000003", "2026-11-03"), ("000003", "2026-11-04"), ("000003", "2026-11-05"),
        ])
        conn.commit()
        self.assertEqual(ops_health.missing_codes_on(conn, "2026-11-04", types=["bond"]),
                         ["000001"])

    def test_missing_codes_on_skips_liquidated(self):
        conn = _conn()
        conn.execute("INSERT INTO fund VALUES('000009', 'bond', 'liquidated')")
        conn.executemany("INSERT INTO fund_nav_daily VALUES(?,?,1.0)",
                         [("000009", "2026-11-03"), ("000009", "2026-11-05")])
        conn.commit()
        self.assertEqual(ops_health.missing_codes_on(conn, "2026-11-04", types=["bond"]), [])

    def test_sync_gaps_expands_days(self):
        conn = _conn()
        conn.execute("INSERT INTO fund VALUES('000001', 'bond', 'active')")
        conn.executemany("INSERT INTO fund_nav_daily VALUES(?,?,1.0)",
                         [("000001", "2026-11-03"), ("000001", "2026-11-05"),
                          ("000001", "2026-11-06")])
        conn.commit()
        added = ops_health.sync_gaps(conn, [{"date": "2026-11-04"}, {"date": "2026-11-07"}],
                                     types=["bond"], now=_now())
        self.assertEqual(added, 1)                      # 11-07 之后没有净值，不算缺口
        self.assertEqual([r["gap_date"] for r in ops_health.take_gaps(conn)],
                         ["2026-11-04"])

    def test_consume_marks_resolved_only_when_nav_present(self):
        conn = _conn()
        ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")], now=_now())

        def fetch_without_data(code):
            return {"ok": True}

        stats = ops_health.consume_gaps(conn, fetch_without_data, now=_now())
        self.assertEqual((stats["attempted"], stats["still_missing"], stats["resolved"]),
                         (1, 1, 0))
        row = conn.execute("SELECT attempts, last_status FROM nav_gap_queue").fetchone()
        self.assertEqual((row["attempts"], row["last_status"]), (1, "still_missing"))

        def fetch_and_write(code):
            conn.execute("INSERT INTO fund_nav_daily VALUES('000001','2026-11-04',1.0)")
            return {"ok": True}

        # 退避生效：同一时刻不再重复打上游（F-06 要求限速+退避）
        self.assertEqual(ops_health.take_gaps(conn, now=_now()), [])
        stats = ops_health.consume_gaps(conn, fetch_and_write,
                                        now=_now() + timedelta(minutes=61))
        self.assertEqual((stats["resolved"], ops_health.take_gaps(conn)), (1, []))

    def test_consume_respects_max_attempts(self):
        conn = _conn()
        ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")], now=_now())
        conn.execute("UPDATE nav_gap_queue SET attempts=5")
        conn.commit()
        stats = ops_health.consume_gaps(conn, lambda code: {"ok": True},
                                        max_attempts=5, now=_now())
        self.assertEqual((stats["attempted"], stats["gave_up"]), (0, 1))

    def test_consume_counts_fetch_exception_as_failure(self):
        conn = _conn()
        ops_health.enqueue_gaps(conn, [("000001", "2026-11-04")], now=_now())

        def boom(code):
            raise RuntimeError("pzd 502")

        stats = ops_health.consume_gaps(conn, boom, now=_now())
        self.assertEqual(stats["fetch_failed"], 1)
        self.assertEqual(conn.execute(
            "SELECT last_status FROM nav_gap_queue").fetchone()[0], "fetch_failed")


class SnapshotTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = _Cfg(self.tmp)
        self.conn = _conn()

    def test_empty_db_is_fail(self):
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        self.assertEqual(data["status"], "fail")
        self.assertEqual(data["checks"]["run"]["status"], "fail")
        self.assertEqual(data["checks"]["publish"]["status"], "fail")
        self.assertEqual(data["checks"]["scheduler"]["status"], "unknown")

    def test_healthy_run_and_publish_is_ok(self):
        _add_run(self.conn, "r1", status="success", started=-30.0, heartbeat=-1.0,
                 finished=-1.0)
        self.conn.execute("INSERT INTO publication(publication_id, run_id, generation,"
                          " created_at, revision_path, status, nav_as_of)"
                          " VALUES('p1','r1',1,?,'rev/1','ok','2026-11-19')", (_ts(-30),))
        self.conn.execute("INSERT INTO publication_gate VALUES('p1','r1','pass','[]','[]',"
                          "'[]',?)", (_ts(-30),))
        self.conn.execute("INSERT INTO fund VALUES('000001','bond','active')")
        self.conn.execute("INSERT INTO fund_nav_daily VALUES('000001','2026-11-19',1.0)")
        self.conn.commit()
        data = ops_health.snapshot(self.conn, self.cfg, now=_now())
        self.assertEqual(data["checks"]["run"]["status"], "ok")
        self.assertEqual(data["checks"]["publish"]["status"], "ok")
        self.assertEqual(data["checks"]["nav"]["status"], "ok")
        self.assertEqual(data["status"], "unknown")   # 没有调度器心跳 → unknown 最高

    def test_blocked_gate_is_fail(self):
        self.conn.execute("INSERT INTO publication(publication_id, run_id, generation,"
                          " created_at, revision_path, status, nav_as_of)"
                          " VALUES('p1','r1',1,?,'rev/1','ok','2026-11-19')", (_ts(-30),))
        self.conn.execute("INSERT INTO publication_gate VALUES('p1','r1','blocked','[]',"
                          "'[]','[]',?)", (_ts(-30),))
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["publish"]
        self.assertEqual(block["status"], "fail")
        self.assertIn("blocked", block["detail"])

    def test_abandoned_last_run_is_fail(self):
        # F-111：abandoned 是"没跑完就被回收"，不是告警。旧实现报 warn，等于
        # 把一次真实中断降到"可忽略"；classify 里它仍映射 FAILED，这里保持 fail。
        _add_run(self.conn, "r1", status="abandoned", started=-300.0, heartbeat=-300.0,
                 finished=-300.0)
        self.conn.execute("UPDATE run SET abandon_reason='heartbeat_silent_300.0min'")
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["run"]
        self.assertEqual(block["status"], "fail")
        self.assertIn("看门狗", block["detail"])

    def test_nav_lag_warns_after_threshold(self):
        self.conn.execute("INSERT INTO fund VALUES('000001','bond','active')")
        self.conn.execute("INSERT INTO fund_nav_daily VALUES('000001','2026-11-16',1.0)")
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["nav"]
        self.assertEqual(block["status"], "warn")          # 3 天：越过 warn 阈值（2），未到 fail 阈值（5）
        self.assertEqual(block["lag_days"], 3)
        self.assertEqual(block["expected_business_date"], "2026-11-19")

    def test_nav_stale_fails_after_fail_threshold(self):
        # §十一：连续 14 天没有新有效净值日必须变红，不能只停在 warn
        self.conn.execute("INSERT INTO fund VALUES('000001','bond','active')")
        self.conn.execute("INSERT INTO fund_nav_daily VALUES('000001','2026-11-05',1.0)")
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["nav"]
        self.assertEqual(block["status"], "fail")
        self.assertEqual(block["lag_days"], 14)

    def test_publish_silent_too_long_fails(self):
        # §十一：长期没有新的成功发布也要变红（生产 12-04→12-08 停过 4 天没报警）
        self.conn.execute("INSERT INTO publication(publication_id, run_id, generation,"
                          " created_at, revision_path, status, nav_as_of)"
                          " VALUES('p1','r1',1,?,'rev/1','ok',?)",
                          (_ts(-30), "2026-11-19"))
        self.conn.commit()
        self.conn.execute("UPDATE publication SET created_at=?",
                          ((_now() - timedelta(days=6)).isoformat(timespec="seconds"),))
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["publish"]
        self.assertEqual(block["status"], "fail")
        self.assertIn("没有新的成功发布", block["detail"])

    def test_scheduler_heartbeat_stale_is_fail(self):
        path = self.cfg.root / "var" / "state" / "scheduler-heartbeat.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"updated_at": "%s", "last_exit": 0}' % _ts(-60), encoding="utf-8")
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["scheduler"]
        self.assertEqual(block["status"], "fail")
        self.assertEqual(block["age_seconds"], 3600.0)

    def test_scheduler_heartbeat_fresh_with_bad_exit_is_warn(self):
        path = self.cfg.root / "var" / "state" / "scheduler-heartbeat.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('{"updated_at": "%s", "last_exit": 1}' % _ts(-1), encoding="utf-8")
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["scheduler"]
        self.assertEqual(block["status"], "warn")
        self.assertIn("退出码 1", block["detail"])

    def test_scheduler_epoch_heartbeat_is_parsed(self):
        # 容器调度器写的是 epoch 秒（float），不是 ISO 串；认不出来就会永远报 warn
        path = self.cfg.root / "var" / "state" / "scheduler-heartbeat.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        stamp = (_now() - timedelta(seconds=5)).timestamp()
        path.write_text(json.dumps({"updated_at": stamp, "last_exit": 0}),
                        encoding="utf-8")
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["scheduler"]
        self.assertEqual(block["status"], "ok")
        self.assertLess(block["age_seconds"], 120)

    def test_gate_warning_does_not_escalate_overall(self):
        self.conn.execute("INSERT INTO publication(publication_id, run_id, generation,"
                          " created_at, revision_path, status, nav_as_of)"
                          " VALUES('p1','r1',1,?,'rev/1','ok','2026-11-19')", (_ts(-30),))
        self.conn.execute("INSERT INTO publication_gate VALUES('p1','r1','warning','[]',"
                          "'[]','[]',?)", (_ts(-30),))
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["publish"]
        self.assertEqual(block["status"], "ok")
        self.assertEqual(block["gate_status"], "warning")

    def test_publication_behind_effective_nav_is_warn(self):
        self.conn.execute("INSERT INTO fund VALUES('000001','bond','active')")
        self.conn.execute("INSERT INTO fund_nav_daily VALUES('000001','2026-11-19',1.0)")
        self.conn.execute("INSERT INTO publication(publication_id, run_id, generation,"
                          " created_at, revision_path, status, nav_as_of)"
                          " VALUES('p1','r1',1,?,'rev/1','ok','2026-11-18')", (_ts(-30),))
        self.conn.commit()
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["publish"]
        self.assertEqual(block["status"], "warn")
        self.assertIn("落后有效净值日", block["detail"])

    def test_reap_first_collects_zombie_in_same_call(self):
        _add_run(self.conn, "dead", heartbeat=-300.0)
        data = ops_health.snapshot(self.conn, self.cfg, now=_now(), reap_first=True)
        self.assertEqual([r["run_id"] for r in data["reaped"]], ["dead"])
        self.assertEqual(data["checks"]["run"]["last"]["status"], "abandoned")

    def test_gap_backlog_marks_warn(self):
        _add_run(self.conn, "r1", status="success", heartbeat=-1.0, finished=-1.0)
        ops_health.enqueue_gaps(self.conn, [("000001", "2026-11-04")], now=_now())
        block = ops_health.snapshot(self.conn, self.cfg, now=_now())["checks"]["gap"]
        self.assertEqual(block["status"], "warn")
        self.assertEqual(block["open"], 1)


class MigrationTest(unittest.TestCase):
    def test_0041_applies_and_adds_columns(self):
        tmp = Path(tempfile.mkdtemp())
        cfg = _Cfg(tmp)
        cfg._data["db"] = {"path": "var/db/test.db", "wal": True, "busy_timeout_ms": 5000}
        conn = db.connect(cfg)
        applied = db.migrate(conn)
        self.assertIn("0041_watchdog_gap.sql", applied)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(run)")}
        self.assertTrue({"heartbeat_at", "abandon_reason"} <= cols)
        self.assertIsNotNone(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE name='nav_gap_queue'").fetchone())
        # 再跑一次不应重复应用
        self.assertEqual(db.migrate(conn), [])


class NavBlockSourceTest(unittest.TestCase):
    """P0-02 复发点：健康页的有效净值日必须取 run_context，不是 fund 表重算。"""

    def _with_context(self, conn):
        conn.executescript("""
            CREATE TABLE run_context(
                business_date TEXT PRIMARY KEY, run_id TEXT, nav_as_of TEXT,
                metric_as_of TEXT, universe_size INTEGER, covered_on_as_of INTEGER,
                coverage_pct REAL, universe_hash TEXT, type_codes TEXT, source TEXT,
                created_at TEXT, screen_run_id TEXT);
        """)
        for i in range(10):                      # 10 只池内基金，只有 8 只有 11-19 净值
            code = "A%02d" % i
            conn.execute("INSERT INTO fund(fcode, type_group, fund_status)"
                         " VALUES(?,?,?)", (code, "bond", "active"))
            if i < 8:
                conn.execute("INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav)"
                             " VALUES(?,?,?)", (code, "2026-11-19", 1.0))
        conn.execute(
            "INSERT INTO run_context(business_date, run_id, nav_as_of, metric_as_of,"
            " universe_size, covered_on_as_of, coverage_pct, universe_hash, type_codes,"
            " source, created_at, screen_run_id) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-19", "daily-1", "2026-11-19", "2026-11-19", 10, 8, 80.0,
             "hash", "bond", "universe_scope_v1", _ts(0), "screen-1"))
        conn.commit()

    def test_context_wins_over_fund_table_recompute(self):
        conn = _conn()
        self._with_context(conn)
        block = ops_health._nav_block(conn, _Cfg(tempfile.gettempdir()), _now())
        # F-37 之后：日期判定的分母只算"有净值历史"的成员，8/8 = 100% → 11-19；
        # 覆盖率口径仍是 8/10 = 80%（两只从无净值的进 never_nav 队列，不消失）。
        self.assertEqual(block["recomputed"]["effective_date"], "2026-11-19")
        self.assertEqual(block["pools"]["should_disclose"]["coverage_pct"], 80.0)
        # 发布口径：run_context 说 11-19，健康页必须照它
        self.assertEqual(block["effective_date"], "2026-11-19")
        self.assertEqual(block["source"], "run_context")
        self.assertEqual(block["universe"], 10)
        self.assertEqual(block["effective_coverage_pct"], 80.0)
        self.assertEqual(block["business_date"], "2026-11-19")
        self.assertEqual(block["metric_as_of"], "2026-11-19")
        self.assertEqual(block["lag_days"], 0)
        self.assertEqual(block["status"], "ok")
        self.assertIn("池口径 10 只", block["detail"])

    def test_falls_back_to_fund_table_without_context_table(self):
        conn = _conn()
        for i in range(10):
            conn.execute("INSERT INTO fund(fcode, type_group, fund_status) VALUES(?,?,?)",
                         ("B%02d" % i, "bond", "active"))
            if i < 9:
                conn.execute("INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav)"
                             " VALUES(?,?,?)", ("B%02d" % i, "2026-11-19", 1.0))
        conn.commit()
        block = ops_health._nav_block(conn, _Cfg(tempfile.gettempdir()), _now())
        self.assertEqual(block["source"], "fund_table")
        self.assertEqual(block["effective_date"], "2026-11-19")
        # 没有 run_context 时三口径仍要算出来（不能因为缺表就退化成单一口径）
        self.assertEqual(block["recomputed"]["effective_date"], "2026-11-19")
        self.assertEqual(block["pools"]["should_disclose"]["size"], 10)


if __name__ == "__main__":
    unittest.main()

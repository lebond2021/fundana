"""Stage 6.17 / F-111：告警→技术失败的转换口径统一（原任务书里的 `alert_conversion`）。

背景：代码里没有 `alert_conversion` 这个符号（全仓 0 命中），三轮 OPEN 的根因是
标签没有代码锚点。可复现的真实缺陷是同一件事的另一种叫法：**受控跳过 / 门禁拦截
被转换成技术失败**的规则只落地了两处（`_technical_block`、`_scheduler_block`），
第三处 `_run_block` 漏了 —— 于是同一行 run 在同一份快照里给出相反结论，而 HTTP 503
只看后者。本文件锁定五条：

* `_run_block` 走 health.classify：受控跳过=ok、并发=warn、进行中=ok、abandoned=fail；
* 没有墙钟上限时，心跳还在刷的僵尸 run 永远是 ok → 加 ops.max_run_minutes（默认 180）；
* `_stall_block` 统一 classify：BUSY/PENDING 单列，不算"没有成功"，也不切断连续计数；
* `status_effective = worst(blocks, technical)`，503 用它；run 与 technical 分类不一致要自报；
* gate 的 warning/blocking 数量与码表要被健康页读到，warning 不等于被拦下。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fundana import ops_health

from tests.test_ops_health import _Cfg, _conn, _add_run, _now, _ts


MISRECORD_NOTES = ('{"reason": "no_effective_nav_date", "universe": 8742,'
                   ' "effective_date": "2026-11-19", "effective_coverage_pct": 96.38,'
                   ' "blocked_by": "no_deferral_needed", "min_coverage_pct": 90.0,'
                   ' "by_date": [{"date": "2026-11-19", "funds": 8111,'
                   ' "coverage_pct": 92.78}]}')


def _set_notes(conn, run_id, notes):
    conn.execute("UPDATE run SET notes=? WHERE run_id=?", (notes, run_id))
    conn.commit()


def _set(conn, run_id, **cols):
    sets = ", ".join("%s=?" % k for k in cols)
    conn.execute("UPDATE run SET %s WHERE run_id=?" % sets,
                 (*cols.values(), run_id))
    conn.commit()


class RunBlockClassifyTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()
        self.cfg = _Cfg(tempfile.mkdtemp())

    def test_gate_blocked_failed_is_controlled_skip_not_fail(self):
        _add_run(self.conn, "gate", status="failed", started=-300, heartbeat=-290,
                 finished=-10)
        _set_notes(self.conn, "gate", MISRECORD_NOTES)
        data = ops_health._run_block(self.conn, _now(), 45, self.cfg)
        self.assertEqual(data["status"], "ok", data.get("detail"))
        self.assertEqual(data["outcome"]["outcome"], "controlled_skip")
        self.assertEqual(data["raw_status"], "failed")     # 历史原样保留

    def test_plain_failure_stays_fail(self):
        _add_run(self.conn, "bad", status="failed", started=-300, heartbeat=-290,
                 finished=-10)
        _set_notes(self.conn, "bad", '{"reason": "as_of_mismatch"}')
        data = ops_health._run_block(self.conn, _now(), 45, self.cfg)
        self.assertEqual(data["status"], "fail")

    def test_skipped_with_legit_reason_is_ok(self):
        _add_run(self.conn, "skip", status="skipped", started=-60, heartbeat=-55,
                 finished=-5)
        _set_notes(self.conn, "skip", '{"reason": "no_new_effective_date"}')
        self.assertEqual(ops_health._run_block(self.conn, _now(), 45, self.cfg)["status"],
                         "ok")

    def test_abandoned_is_fail_after_classify(self):
        _add_run(self.conn, "zombie", status="abandoned", started=-6000,
                 heartbeat=-5000, finished=-100)
        _set(self.conn, "zombie", abandon_reason="heartbeat_silent_4850min")
        data = ops_health._run_block(self.conn, _now(), 45, self.cfg)
        self.assertEqual(data["status"], "fail")
        self.assertIn("看门狗", data["detail"])

    def test_long_running_with_fresh_heartbeat_is_not_ok(self):
        # 旧实现：心跳 5 分钟前 → ok，即使已经跑了 30 小时。
        _add_run(self.conn, "long", status="running", started=-1800, heartbeat=-5)
        data = ops_health._run_block(self.conn, _now(), 45, self.cfg)
        self.assertNotEqual(data["status"], "ok")
        self.assertEqual(data["status"], "fail")      # 1800min > 2 x 180min
        self.assertIn("180", data["detail"])

    def test_long_running_within_wall_clock_is_ok(self):
        _add_run(self.conn, "busyish", status="running", started=-170, heartbeat=-2)
        data = ops_health._run_block(self.conn, _now(), 45, self.cfg)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["outcome"]["outcome"], "pending")

    def test_block_reads_latest_daily_not_latest_any_mode(self):
        _add_run(self.conn, "daily-ok", status="success", started=-400,
                 heartbeat=-395, finished=-390)
        self.conn.execute(
            "INSERT INTO run(run_id, mode, started_at, finished_at, status,"
            " config_hash, code_version, notes, heartbeat_at)"
            " VALUES('fuse-x','fuse',?,?, 'failed','h','0.1.0',NULL,NULL)",
            (_ts(-30), _ts(-20)))
        self.conn.commit()
        data = ops_health._run_block(self.conn, _now(), 45, self.cfg)
        self.assertEqual(data["last"]["run_id"], "daily-ok")
        self.assertEqual(data["status"], "ok")


class StallBlockTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()

    def test_busy_and_pending_do_not_count_as_stall(self):
        _add_run(self.conn, "r1", status="running", started=-5, heartbeat=-1)
        _add_run(self.conn, "r2", status="locked_out", started=-10, heartbeat=-9,
                 finished=-8)
        _add_run(self.conn, "s1", status="skipped", started=-40, heartbeat=-35,
                 finished=-35)
        _set_notes(self.conn, "s1", '{"reason": "coverage_below_publish_threshold"}')
        _add_run(self.conn, "ok1", status="success", started=-80, heartbeat=-75,
                 finished=-75)
        data = ops_health._stall_block(self.conn, _now(), warn_windows=3)
        self.assertEqual(data["consecutive_windows"], 1)
        self.assertEqual(data["pending_count"], 2)
        self.assertEqual(data["status"], "ok")

    def test_three_controlled_skips_warn(self):
        for i, run_id in enumerate(("a", "b", "c")):
            _add_run(self.conn, run_id, status="skipped", started=-10 * (i + 1),
                     heartbeat=-5, finished=-5)
            _set_notes(self.conn, run_id, '{"reason": "no_new_effective_date"}')
        data = ops_health._stall_block(self.conn, _now(), warn_windows=3)
        self.assertEqual(data["consecutive_windows"], 3)
        self.assertEqual(data["status"], "warn")
        self.assertEqual(data["reasons"][0], "no_new_effective_date")

    def test_success_resets_counter(self):
        _add_run(self.conn, "ok1", status="success", started=-10, heartbeat=-5,
                 finished=-5)
        _add_run(self.conn, "s1", status="skipped", started=-40, heartbeat=-35,
                 finished=-35)
        data = ops_health._stall_block(self.conn, _now(), warn_windows=3)
        self.assertEqual(data["consecutive_windows"], 0)
        self.assertEqual(data["status"], "ok")


class EffectiveStatusTest(unittest.TestCase):
    def test_technical_failure_breaks_503_even_when_run_block_is_ok(self):
        conn = _conn()
        root = Path(tempfile.mkdtemp())
        cfg = _Cfg(root)
        state = root / "var" / "state"
        state.mkdir(parents=True)
        # 心跳 60 分钟没更新（阈值 900s）→ technical=fail；run 块这一行是成功的。
        (state / "scheduler-heartbeat.json").write_text(json.dumps({
            "updated_at": _now().timestamp() - 3600, "last_status": "success"}),
            encoding="utf-8")
        _add_run(conn, "ok1", status="success", started=-400, heartbeat=-395,
                 finished=-390)
        conn.commit()
        data = ops_health.snapshot(conn, cfg, now=_now())
        self.assertEqual(data["checks"]["run"]["status"], "ok")
        self.assertEqual(data["technical"]["status"], "fail")
        self.assertEqual(data["status_effective"], "fail")
        self.assertIn("60 分钟", data["technical"]["detail"])
        # 端点判据必须跟着 status_effective 走，否则 technical 红了还是 200。
        from fundana.api import server as api_server
        msg = api_server._daily_unhealthy_message(data)
        self.assertIn("心跳", msg)

    def test_run_and_technical_agree_on_the_same_row(self):
        conn = _conn()
        root = Path(tempfile.mkdtemp())
        cfg = _Cfg(root)
        (root / "var" / "state").mkdir(parents=True)
        _add_run(conn, "gate", status="failed", started=-300, heartbeat=-290,
                 finished=-10)
        _set_notes(conn, "gate", MISRECORD_NOTES)
        data = ops_health.snapshot(conn, cfg, now=_now())
        run_out = data["checks"]["run"]["outcome"]["outcome"]
        tech_out = data["technical"]["last_run_outcome"]["outcome"]
        self.assertEqual(run_out, tech_out)
        self.assertEqual(run_out, "controlled_skip")
        self.assertNotIn("分类不一致", " ".join(data["technical"].get("problems") or []))


class GateCountsTest(unittest.TestCase):
    def test_warning_counts_are_visible_and_not_blocking(self):
        conn = _conn()
        cfg = _Cfg(tempfile.mkdtemp())
        conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, created_at,"
            " revision_path, manifest_sha256, status, nav_as_of)"
            " VALUES('p1','r1',1,?, 'x','h','committed','2026-11-19')",
            (_ts(-60),))
        conn.execute(
            "INSERT INTO publication_gate(publication_id, run_id, status, blocks_json,"
            " warnings_json, checks_json, created_at) VALUES('p1','r1','warning','[]',?,"
            " '[]', ?)",
            (json.dumps(["validation_cross_source", "stale_publication"]), _ts(-60)))
        conn.commit()
        data = ops_health._publish_block(conn, "2026-11-19", cfg, _now())
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["warning_count"], 2)
        self.assertEqual(data["blocking_count"], 0)
        self.assertIn("validation_cross_source", data["warning_codes"])

    def test_blocked_gate_counts_as_blocking(self):
        conn = _conn()
        cfg = _Cfg(tempfile.mkdtemp())
        conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, created_at,"
            " revision_path, manifest_sha256, status, nav_as_of)"
            " VALUES('p1','r1',1,?, 'x','h','committed','2026-11-19')",
            (_ts(-60),))
        conn.execute(
            "INSERT INTO publication_gate(publication_id, run_id, status, blocks_json,"
            " warnings_json, checks_json, created_at) VALUES('p1','r1','blocked',?,'[]',"
            " '[]', ?)",
            (json.dumps(["as_of_mismatch"]), _ts(-60)))
        conn.commit()
        data = ops_health._publish_block(conn, "2026-11-19", cfg, _now())
        self.assertEqual(data["status"], "fail")
        self.assertEqual(data["blocking_count"], 1)


class ApiMessageTest(unittest.TestCase):
    def test_message_points_at_the_red_surface(self):
        from fundana.api import server as api_server

        msg = api_server._daily_unhealthy_message({
            "checks": {"run": {"status": "ok", "detail": "最近一次日更为成功"}},
            "technical": {"status": "fail", "detail": "调度器心跳已 1200 分钟未更新"}})
        self.assertIn("1200", msg)
        msg2 = api_server._daily_unhealthy_message({
            "checks": {"run": {"status": "fail", "detail": "最近一次日更为技术异常"}},
            "technical": {"status": "fail", "detail": "调度器心跳"}})
        self.assertIn("技术异常", msg2)


class StrategyEvidenceNamingTest(unittest.TestCase):
    def test_matured_cohorts_counts_distinct_cohorts_not_rows(self):
        import sqlite3
        from fundana import strategy_evidence

        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        conn.executescript("""
            CREATE TABLE forward_observation(
                observation_id TEXT PRIMARY KEY, cohort_id TEXT, fcode TEXT,
                horizon_days INTEGER, status TEXT);
        """)
        for i in range(5):
            conn.execute("INSERT INTO forward_observation VALUES(?,?,?,?,?)",
                         ("o%d" % i, "c1", "00000%d" % i, 90, "matured"))
        conn.execute("INSERT INTO forward_observation VALUES('x','c2','000009',90,'pending')")
        conn.commit()
        snap = strategy_evidence.snapshot(conn)
        self.assertEqual(snap["research"]["matured_cohorts"], 1)     # 队列数
        self.assertEqual(snap["research"]["matured_observations"], 5)  # 行数
        self.assertEqual(snap["research"]["total_observations"], 6)
        # 1 个成熟队列 < 验收线 2，等级仍是 LEVEL_1（未达 LEVEL_2 也不算验证）
        self.assertEqual(snap["evidence_level"], strategy_evidence.LEVEL_1)


class ForwardCohortsRouteTest(unittest.TestCase):
    def test_route_exists_in_server(self):
        from pathlib import Path
        text = Path(__file__).resolve().parents[1].joinpath(
            "fundana", "api", "server.py").read_text(encoding="utf-8")
        self.assertIn('"/api/v1/forward/cohorts"', text)
        self.assertIn("def _forward_cohorts", text)


if __name__ == "__main__":
    unittest.main()

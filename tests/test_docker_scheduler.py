"""容器内调度器：双窗口解析、逐窗口补跑、四判据健康检查。

deploy/docker/scheduler.py 是独立脚本（容器里只有它自己，没有 fundana 包可依赖），
所以这里用 importlib 直接按路径加载，避免把它改成包内模块。
"""
import importlib.util
import json
import tempfile
import time
import unittest
from datetime import datetime, time as dtime
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "scheduler.py"


def load_scheduler():
    spec = importlib.util.spec_from_file_location("docker_scheduler", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class SchedulerBase(unittest.TestCase):
    def setUp(self):
        self.mod = load_scheduler()
        self.tmp = tempfile.TemporaryDirectory()
        self.mod.HEARTBEAT = Path(self.tmp.name) / "heartbeat.json"

    def tearDown(self):
        self.tmp.cleanup()


class TestSlots(SchedulerBase):
    def test_parse_slots(self):
        self.assertEqual(self.mod.parse_slots("07:30,21:30"), [dtime(7, 30), dtime(21, 30)])
        self.assertEqual(self.mod.parse_slots("21:30, 07:30,21:30"), [dtime(7, 30), dtime(21, 30)])
        self.assertEqual(self.mod.parse_slots(None), [dtime(7, 30), dtime(22, 50)])

    def test_default_slot_matches_config(self):
        """默认窗口必须与 config/app.yaml 的 scheduler.at 一致（F-95：22:50 才能吃到当日净值）。"""
        import yaml
        from pathlib import Path
        cfg = yaml.safe_load((Path(self.mod.__file__).resolve().parents[2] / "config" / "app.yaml").read_text(encoding="utf-8"))
        at = cfg["scheduler"]["at"]
        self.assertEqual(at, self.mod.DEFAULT_AT)
        self.assertEqual(self.mod.parse_slots(at)[-1], dtime(22, 50))

    def test_parse_slots_rejects_bad_input(self):
        for bad in ("0730", "07:30:00", "25:00", "07:70", "abc", ""):
            with self.assertRaises(SystemExit):
                self.mod.parse_slots(bad)

    def test_next_target_dual_window(self):
        slots = self.mod.parse_slots("07:30,21:30")
        self.assertEqual(self.mod.next_target(datetime(2026, 11, 6, 7, 29), slots),
                         datetime(2026, 11, 6, 7, 30))
        self.assertEqual(self.mod.next_target(datetime(2026, 11, 6, 7, 31), slots),
                         datetime(2026, 11, 6, 21, 30))
        self.assertEqual(self.mod.next_target(datetime(2026, 11, 6, 21, 31), slots),
                         datetime(2026, 11, 7, 7, 30))

    def test_due_slot_per_window(self):
        slots = self.mod.parse_slots("07:30,21:30")
        now = datetime(2026, 11, 6, 7, 31)
        self.assertEqual(self.mod.due_slot(now, slots, None), datetime(2026, 11, 6, 7, 30))
        # 早窗口跑过之后，晚间窗口到点仍要触发
        ran_morning = datetime(2026, 11, 6, 7, 31).timestamp()
        self.assertIsNone(self.mod.due_slot(now, slots, ran_morning))
        evening = datetime(2026, 11, 6, 21, 31)
        self.assertEqual(self.mod.due_slot(evening, slots, ran_morning),
                         datetime(2026, 11, 6, 21, 30))
        ran_evening = evening.timestamp()
        self.assertIsNone(self.mod.due_slot(evening, slots, ran_evening))

    def test_due_slot_respects_catchup_window(self):
        slots = self.mod.parse_slots("07:30,21:30")
        # 关机一整天：早窗口早过了补跑窗口，只补最近一个（21:30）
        late = datetime(2026, 11, 6, 23, 59)
        self.assertEqual(self.mod.due_slot(late, slots, None),
                         datetime(2026, 11, 6, 21, 30))
        # 第二天 12:00 时早窗口还在 12h 补跑窗口内（07:30+12h=19:30）
        self.assertEqual(self.mod.due_slot(datetime(2026, 11, 7, 12, 0), slots, None),
                         datetime(2026, 11, 7, 7, 30))
        # 20:00 时早窗口已过期、晚窗口还没到，没有可补的
        self.assertIsNone(self.mod.due_slot(datetime(2026, 11, 7, 20, 0), slots, None))


class TestBeatPayload(SchedulerBase):
    def test_run_details_survive_polling(self):
        """轮询写心跳不能把上一轮耗时/窗口覆盖掉（线上就是这么丢的）。"""
        prev = {"last_duration_s": 41.5, "last_slot": "2026-12-04T07:30", "pid": 9}
        payload = self.mod.beat_payload(
            prev, slots=["07:30", "21:30"], next_run="2026-12-04T21:30:00",
            last_run_at=1_700_000_000.0, last_exit=0)
        self.assertEqual(payload["last_duration_s"], 41.5)
        self.assertEqual(payload["last_slot"], "2026-12-04T07:30")
        self.assertNotIn("pid", payload)
        self.assertEqual(payload["last_exit"], 0)

    def test_fresh_run_overrides_previous(self):
        prev = {"last_duration_s": 41.5, "last_slot": "2026-12-04T07:30"}
        payload = self.mod.beat_payload(
            prev, slots=["07:30"], next_run="2026-12-04T21:30:00",
            last_run_at=1_700_000_000.0, last_exit=0,
            extra={"last_duration_s": 3.7, "last_slot": "2026-12-04T21:30"})
        self.assertEqual(payload["last_duration_s"], 3.7)
        self.assertEqual(payload["last_slot"], "2026-12-04T21:30")

    def test_missing_prev_fields_stay_absent(self):
        payload = self.mod.beat_payload(
            {}, slots=["07:30"], next_run="2026-12-04T21:30:00",
            last_run_at=None, last_exit=None)
        self.assertNotIn("last_duration_s", payload)
        self.assertIsNone(payload["last_run_at_local"])


class TestHealth(SchedulerBase):
    def _beat(self, **fields):
        payload = {"pid": 1, "updated_at": time.time(),
                   "updated_at_local": datetime.now().isoformat(timespec="seconds")}
        payload.update(fields)
        self.mod.HEARTBEAT.parent.mkdir(parents=True, exist_ok=True)
        self.mod.HEARTBEAT.write_text(json.dumps(payload), encoding="utf-8")

    def test_missing_heartbeat_fails(self):
        self.assertEqual(self.mod.check_health(), 1)

    def test_healthy(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=0,
                   last_run_at_local="x", slots=["07:30", "21:30"])
        self.assertEqual(self.mod.check_health(), 0)

    def test_stale_heartbeat_fails(self):
        self._beat(updated_at=time.time() - 10_000,
                   next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=0)
        self.assertEqual(self.mod.check_health(), 1)

    def test_next_run_in_past_fails(self):
        self._beat(next_run=(datetime.now()).replace(year=2020).isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=0)
        self.assertEqual(self.mod.check_health(), 1)

    def test_missing_next_run_fails(self):
        self._beat(last_run_at=time.time() - 3600, last_exit=0)
        self.assertEqual(self.mod.check_health(), 1)

    def test_bad_exit_fails(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=2)
        self.assertEqual(self.mod.check_health(), 1)

    def test_never_ran_fails(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"), last_exit=None)
        self.assertEqual(self.mod.check_health(), 1)

    def test_too_old_run_fails(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3 * 86400, last_exit=0)
        self.assertEqual(self.mod.check_health(), 1)

    # F-96：受控跳过（门禁拦截/无新有效日/等披露）不是技术故障。
    def test_controlled_skip_is_healthy(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=0,
                   last_outcome="controlled_skip", last_status="skipped",
                   last_reason="coverage_below_publish_threshold")
        self.assertEqual(self.mod.check_health(), 0)

    def test_busy_lock_is_healthy(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=0,
                   last_outcome="busy", last_status="locked_out",
                   last_reason="lock_held")
        self.assertEqual(self.mod.check_health(), 0)

    def test_technical_failure_is_unhealthy(self):
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=1,
                   last_outcome="failed", last_status="failed",
                   last_reason="source_failure")
        self.assertEqual(self.mod.check_health(), 1)

    def test_legacy_heartbeat_without_outcome_still_fails(self):
        # 旧心跳没有分层字段：保留原判据，并在信息行标 legacy（不静默改历史）
        self._beat(next_run=datetime.now().isoformat(timespec="seconds"),
                   last_run_at=time.time() - 3600, last_exit=2)
        self.assertEqual(self.mod.check_health(), 1)


class DailyOutputTest(SchedulerBase):
    """daily 的 JSON 结果必须被解析出 status/reason/blocked_by（F-96 的前提）。"""

    def test_parse_daily_output_takes_last_object(self):
        text = ('progress line\n{"status": "skipped", "reason":'
                ' "coverage_below_publish_threshold", "blocked_by": ["due_coverage_below_97"]}\n')
        out = self.mod.parse_daily_output(text)
        self.assertEqual(out["status"], "skipped")
        self.assertEqual(out["blocked_by"], ["due_coverage_below_97"])

    def test_parse_daily_output_empty(self):
        self.assertEqual(self.mod.parse_daily_output(""), {})
        self.assertEqual(self.mod.parse_daily_output(None), {})

    def test_classify_outcome_maps_status(self):
        self.assertEqual(self.mod.classify_outcome("skipped")["outcome"],
                         "controlled_skip")
        self.assertEqual(self.mod.classify_outcome("failed")["outcome"], "failed")
        self.assertEqual(self.mod.classify_outcome("success")["outcome"], "success")


class ExitHandoverTest(SchedulerBase):
    """手工补跑成功后，心跳里的 exit=1 必须被清掉（否则健康页永远红）。"""

    def _db(self, finished_at):
        import sqlite3
        path = Path(self.tmp.name) / "fundana.db"
        conn = sqlite3.connect(path)
        conn.executescript(
            "CREATE TABLE run(run_id TEXT, mode TEXT, status TEXT, finished_at TEXT);")
        conn.execute("INSERT INTO run VALUES(?,?,?,?)",
                     ("d1", "daily", "success", finished_at))
        conn.execute("INSERT INTO run VALUES(?,?,?,?)",
                     ("s1", "screen", "success", finished_at))
        conn.commit()
        conn.close()
        self.mod.DB_PATH = path

    def test_zero_stays_zero_even_without_db(self):
        self.mod.DB_PATH = Path(self.tmp.name) / "missing.db"
        self.assertEqual(self.mod.effective_last_exit(None, 0), 0)
        self.assertIsNone(self.mod.effective_last_exit(None, None))

    def test_success_after_scheduler_run_clears_failure(self):
        self._db("2026-12-08T13:27:28+08:00")
        last_run = datetime(2026, 12, 8, 7, 32, 30).timestamp()
        self.assertEqual(self.mod.effective_last_exit(last_run, 1), 0)

    def test_success_before_scheduler_run_keeps_failure(self):
        self._db("2026-12-07T07:40:00+08:00")
        last_run = datetime(2026, 12, 8, 7, 32, 30).timestamp()
        self.assertEqual(self.mod.effective_last_exit(last_run, 1), 1)

    def test_missing_db_keeps_failure(self):
        self.mod.DB_PATH = Path(self.tmp.name) / "missing.db"
        self.assertEqual(self.mod.effective_last_exit(time.time(), 1), 1)

    def test_daily_rows_only(self):
        # 只有 screen 成功、没有 daily 成功 → 不能清失败
        import sqlite3
        path = Path(self.tmp.name) / "fundana.db"
        conn = sqlite3.connect(path)
        conn.executescript(
            "CREATE TABLE run(run_id TEXT, mode TEXT, status TEXT, finished_at TEXT);")
        conn.execute("INSERT INTO run VALUES(?,?,?,?)",
                     ("s1", "screen", "success", "2026-12-08T13:27:28+08:00"))
        conn.commit()
        conn.close()
        self.mod.DB_PATH = path
        self.assertEqual(self.mod.effective_last_exit(None, 1), 1)


class BeatDuringJobTest(SchedulerBase):
    """D-1：长任务（daily 5～8 分钟、卷外备份 20 分钟）期间心跳必须继续推进。

    旧实现只在主循环迭代末尾写心跳，daily+备份两段一阻塞就超过 900 秒，
    生产上线首轮就把 /api/v1/health/daily 与容器 healthcheck 一起判死。
    """

    def test_heartbeat_advances_while_job_runs(self):
        self.mod.write_heartbeat(next_run=datetime.now().isoformat(timespec="seconds"))
        first = self.mod.read_heartbeat()["updated_at"]

        def job():
            time.sleep(0.6)
            return 7, 0.6

        beats = []
        code, _ = self.mod.run_with_beat(job, lambda: beats.append(time.time()), interval=0.1)
        self.assertEqual(code, 7)
        self.assertGreaterEqual(len(beats), 3)
        self.assertGreater(max(beats), first)

    def test_job_exception_stops_keeper_thread(self):
        import threading

        def job():
            raise RuntimeError("boom")

        before = threading.active_count()
        with self.assertRaises(RuntimeError):
            self.mod.run_with_beat(job, lambda: None, interval=0.05)
        # 守护线程已 join，不会泄漏
        self.assertLessEqual(threading.active_count(), before)

    def test_keeper_writes_real_heartbeat(self):
        def job():
            time.sleep(0.5)
            return 0, 0.5

        self.mod.run_with_beat(job, lambda: self.mod.write_heartbeat(next_run="2099-01-01T00:00:00"),
                               interval=0.1)
        beat = self.mod.read_heartbeat()
        self.assertEqual(beat["next_run"], "2099-01-01T00:00:00")
        self.assertLess(time.time() - beat["updated_at"], 5)


if __name__ == "__main__":
    unittest.main()

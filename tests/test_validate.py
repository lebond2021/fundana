"""跨源核对：容差、日期证据、阶段收益去重（Batch A）。"""
import json
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.validate import cross


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


class CompareTest(unittest.TestCase):
    def test_missing_is_not_zero(self):
        self.assertEqual(cross.compare(None, 1.0, 0.001, 0.01), ("missing_a", None, None))
        self.assertEqual(cross.compare(1.0, None, 0.001, 0.01), ("missing_b", None, None))
        self.assertEqual(cross.compare(None, None, 0.001, 0.01), ("missing", None, None))

    def test_abs_or_rel_tolerance(self):
        status, delta, _ = cross.compare(1.1440, 1.1444, 0.001, 0.01)
        self.assertEqual(status, "pass")
        self.assertAlmostEqual(delta, 0.0004, places=6)
        # 相对容差命中（差 0.02 但相对 1% 内）
        self.assertEqual(cross.compare(1.0, 1.005, 0.001, 0.01)[0], "pass")
        self.assertEqual(cross.compare(1.0, 1.05, 0.001, 0.01)[0], "mismatch")


class CheckDailyTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.conn.execute("INSERT INTO fund(fcode, name, type_group, identity_status)"
                          " VALUES(?,?,?,?)", ("000003", "样本债基", "bond", "ok"))
        # 上游 E3 状态快照：只给 MM-DD
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-01", "2026-11-01T08:00:00+08:00", "000003", "样本债基", "债券型-混合二级",
             "1.1440", "10-30", "开放申购", "开放赎回", "0" * 64))
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)",
            ("000003", "2026-10-30", 1.1440, 1.30, 0.07, "em_b1"))
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _rows(self):
        return {r["field"]: dict(r) for r in self.conn.execute(
            "SELECT * FROM nav_cross_check WHERE fcode=?", ("000003",))}

    def test_nav_and_date_rows(self):
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg)
        self.assertGreaterEqual(res.get("rows", res.get("written", 0)), 1)
        rows = self._rows()
        self.assertEqual(rows["unit_nav"]["status"], "pass")
        self.assertAlmostEqual(rows["unit_nav"]["delta_abs"], 0.0, places=9)
        # 日期行没有数值，两侧原始日期必须落 detail，前端才能显示证据
        det = json.loads(rows["nav_date"]["detail_json"])
        self.assertEqual(det["status_snapshot_date"], "10-30")
        self.assertEqual(det["nav_daily_date"], "2026-10-30")
        self.assertEqual(rows["nav_date"]["status"], "pass")

    def test_mismatch_keeps_both_values(self):
        self.conn.execute("UPDATE fund_nav_daily SET unit_nav=1.2000 WHERE fcode=? AND nav_date=?",
                          ("000003", "2026-10-30"))
        self.conn.commit()
        cross.check_daily(self.conn, "2026-11-01", self.cfg)
        row = self._rows()["unit_nav"]
        self.assertEqual(row["status"], "mismatch")
        self.assertAlmostEqual(row["value_a"], 1.1440, places=6)
        self.assertAlmostEqual(row["value_b"], 1.2000, places=6)

    def test_upstream_date_lag_is_not_mismatch(self):
        # 上游状态列表刷新的中间态：净值已经走到 11-01，净值日期列还停在 10-30。
        # 这种行 A 的值与它自己声明的旧日期本就不可比，不能判成两源打架。
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)",
            ("000003", "2026-11-01", 1.2000, 1.31, 0.52, "em_b1"))
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-02", "2026-11-02T08:00:00+08:00", "000003", "样本债基", "债券型-混合二级",
             "1.2000", "10-30", "开放申购", "开放赎回", "1" * 64))
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-02", self.cfg)
        # 不是数值冲突：A 自报 10-30 却给出 11-01 的值，属于日期错位。
        self.assertEqual(res["mismatch"], 0)
        self.assertEqual(res["date_shift"], 1)
        self.assertEqual(res["date_lag"], 1)  # 兼容别名
        row = self.conn.execute(
            "SELECT status, basis, pair_kind, detail_json FROM nav_cross_check"
            " WHERE fcode=? AND field='unit_nav' AND business_date=?",
            ("000003", "2026-11-02")).fetchone()
        self.assertEqual(row["status"], "date_shift")
        # 但绝不能因为"值像隔壁那天"就当成通过。
        self.assertNotEqual(row["status"], "pass")
        self.assertEqual(row["basis"], "same_day_label_conflict")
        self.assertEqual(row["pair_kind"], "same_source")
        det = json.loads(row["detail_json"])
        self.assertEqual(det["value_matches_nav_date"], "2026-11-01")
        self.assertEqual(det["basis"], "same_day_label_conflict")
        # 库内日期没有被改写
        dates = [r["nav_date"] for r in self.conn.execute(
            "SELECT nav_date FROM fund_nav_daily WHERE fcode=? ORDER BY nav_date", ("000003",))]
        self.assertEqual(dates, ["2026-10-30", "2026-11-01"])

    def test_shifted_date_without_local_row_is_date_shift(self):
        # 快照自报 10-31（库里没有这天），值等于库里 11-01 的净值 → 日期错位，不是 pass。
        self.conn.execute("DELETE FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
                          ("000003", "2026-10-30"))
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", ("000003", "2026-11-01", 1.2000, 1.31, 0.52, "em_b1"))
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-02", "2026-11-02T08:00:00+08:00", "000003", "样本债基", "债券型-混合二级",
             "1.2000", "10-31", "开放申购", "开放赎回", "2" * 64))
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-02", self.cfg)
        self.assertEqual(res["mismatch"], 0)
        self.assertEqual(res["date_shift"], 1)
        row = self.conn.execute(
            "SELECT status, basis, detail_json FROM nav_cross_check"
            " WHERE fcode=? AND field='unit_nav' AND business_date=?",
            ("000003", "2026-11-02")).fetchone()
        self.assertEqual(row["status"], "date_shift")
        self.assertEqual(row["basis"], "shifted")
        self.assertEqual(json.loads(row["detail_json"])["value_matches_nav_date"], "2026-11-01")

    def test_stale_source_keeps_latest_local_row(self):
        # 上游停在 10-30（本地已无这天的行），本地已走到 11-01 → 记 stale，不是 mismatch。
        self.conn.execute("DELETE FROM fund_nav_daily WHERE fcode=? AND nav_date=?",
                          ("000003", "2026-10-30"))
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", ("000003", "2026-11-01", 1.2000, 1.31, 0.52, "em_b1"))
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            ("2026-11-02", "2026-11-02T08:00:00+08:00", "000003", "样本债基", "债券型-混合二级",
             "1.1440", "10-30", "开放申购", "开放赎回", "3" * 64))
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-02", self.cfg)
        self.assertEqual(res["mismatch"], 0)
        self.assertEqual(res["stale"], 1)
        row = self.conn.execute(
            "SELECT status, basis FROM nav_cross_check"
            " WHERE fcode=? AND field='unit_nav' AND business_date=?",
            ("000003", "2026-11-02")).fetchone()
        self.assertEqual(row["status"], "stale")
        self.assertEqual(row["basis"], "stale")

    def test_rerun_is_idempotent(self):
        cross.check_daily(self.conn, "2026-11-01", self.cfg)
        first = self.conn.execute("SELECT COUNT(*) c FROM nav_cross_check").fetchone()["c"]
        cross.check_daily(self.conn, "2026-11-01", self.cfg)
        second = self.conn.execute("SELECT COUNT(*) c FROM nav_cross_check").fetchone()["c"]
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()

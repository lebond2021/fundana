"""A1/A2/A3：校验批次、日期分类、同源跨源判定。

对应第四阶段的三个确认缺陷：
  F-01 门禁看错日期        → 批次把"哪一轮的校验"变成一等公民
  F-02 soft 吞掉 date_shift → 先定日期归属，再做数值容差
  F-19 跨源统计失真         → pair_kind 按独立性五级判；本批先 DELETE；missing 单列
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.validate import cross


class StubCfg:
    def __init__(self, root: Path, sources=()):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False},
                    "validation": {"nav_abs": 0.001, "nav_rel": 0.01,
                                   "nav_strict_enabled": True}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self.sources = list(sources)

    def get(self, *keys, default=None):
        return default


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.conn.execute("INSERT INTO fund(fcode, name, type_group, identity_status)"
                          " VALUES('000003','样本债基','bond','ok')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _snapshot(self, code="000003", nav="1.1440", date_md="10-30", bd="2026-11-01"):
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (bd, bd + "T08:00:00+08:00", code, "样本债基", "债券型-混合二级", nav, date_md,
             "开放申购", "开放赎回", "0" * 64))

    def _nav(self, code, d, v, src="em_b1"):
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", (code, d, v, v, 0.0, src))

    def _raw_status(self, code="000003", nav="1.1500", date_md="12-07"):
        """写入一条真实形状的 E3 原始响应（gzip 存 raw_object），返回 sha256。"""
        import gzip
        import hashlib
        body = ('var reData={"datas":[["%s","样本债基","债券型-混合二级",%s,"%s",'
                '"开放申购","开放赎回","","","","","",""]],"record":"1"};'
                % (code, nav, date_md))
        raw = body.encode("utf-8")
        blob = gzip.compress(raw)
        sha = hashlib.sha256(blob).hexdigest()
        self.conn.execute(
            "INSERT INTO raw_object(sha256, bytes_gz, raw_size, content_type, encoding,"
            " url, http_status, fetched_at) VALUES(?,?,?,?,?,?,?,?)",
            (sha, blob, len(raw), "text/html", "gzip",
             "http://fund.eastmoney.com/Data/Fund_JJJZ_Data.aspx?t=8", 200,
             "2026-12-08T13:25:02+08:00"))
        return sha


class BatchIsolationTest(Base):
    def test_two_runs_keep_separate_batches_and_rows(self):
        """A1：同日两轮不能互相 REPLACE（check_id 现在含 batch_id）。"""
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        r1 = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        # 第二轮：上游快照数值变了（同日净值行同步更新，避免 UNIQUE 冲突）
        self.conn.execute("UPDATE src_snapshot_status SET unit_nav='1.2000'")
        self.conn.execute("UPDATE fund_nav_daily SET unit_nav=1.2000, acc_nav=1.2000"
                          " WHERE fcode='000003' AND nav_date='2026-10-30'")
        self.conn.commit()
        r2 = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-2")
        self.assertNotEqual(r1["batch_id"], r2["batch_id"])
        n1 = self.conn.execute("SELECT COUNT(*) FROM nav_cross_check WHERE batch_id=?",
                               (r1["batch_id"],)).fetchone()[0]
        n2 = self.conn.execute("SELECT COUNT(*) FROM nav_cross_check WHERE batch_id=?",
                               (r2["batch_id"],)).fetchone()[0]
        self.assertGreater(n1, 0)
        self.assertGreater(n2, 0)
        # 第一轮的值没被第二轮改写
        first = self.conn.execute(
            "SELECT value_a FROM nav_cross_check WHERE batch_id=? AND field='unit_nav'",
            (r1["batch_id"],)).fetchone()
        self.assertAlmostEqual(first["value_a"], 1.1440, places=6)

    def test_summarize_by_batch_ignores_other_batches(self):
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        r1 = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        self.conn.execute("UPDATE src_snapshot_status SET unit_nav='9.9999'")
        self.conn.commit()
        r2 = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-2")
        s1 = cross.summarize(self.conn, batch_id=r1["batch_id"])
        s2 = cross.summarize(self.conn, batch_id=r2["batch_id"])
        self.assertEqual(s1["batch_id"], r1["batch_id"])
        self.assertEqual(s2["batch_id"], r2["batch_id"])
        self.assertEqual(s1["by_status"].get("pass", 0), 2)   # unit_nav + nav_date
        self.assertGreaterEqual(s2["by_status"].get("mismatch", 0), 1)

    def test_batch_for_run_is_strict(self):
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1",
                          nav_as_of="2026-10-30")
        got = cross.batch_for_run(self.conn, "run-1", kind="daily")
        self.assertIsNotNone(got)
        self.assertEqual(got["business_date"], "2026-11-01")
        self.assertEqual(got["nav_as_of"], "2026-10-30")
        self.assertIsNone(cross.batch_for_run(self.conn, "run-other", kind="daily"))

    def test_batch_is_finished_and_counted(self):
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        row = self.conn.execute("SELECT status, rows FROM validation_batch WHERE batch_id=?",
                                (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "completed")
        self.assertEqual(row["rows"], res["written"])
        self.assertGreater(row["rows"], 0)


class DateClassTest(Base):
    def test_soft_with_exact_value_elsewhere_is_suspected_shift(self):
        """A2：数值落在 soft 带且精确等于另一交易日 → 日期错位「疑似」，不是已证实。

        债基连续多日净值完全相同并不罕见，数值相等只能算证据之一；只有第三方
        同日同值记录才能升级为 date_shift_confirmed。
        """
        self._snapshot(nav="1.1500", date_md="10-30")
        self._nav("000003", "2026-10-30", 1.1440)
        self._nav("000003", "2026-11-02", 1.1500)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, basis, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["date_class"], "date_shift_suspected")
        self.assertEqual(row["status"], "date_shift")
        self.assertEqual(row["basis"], "same_day_label_conflict")
        det = json.loads(row["detail_json"])
        self.assertEqual(det["evidence"], "value_only")
        self.assertEqual(det["value_matches_nav_date"], "2026-11-02")
        # 不能进同日可比分母
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["comparable"], 0)
        self.assertGreaterEqual(s["date_issue"], 1)
        self.assertEqual(s["by_date_class"].get("date_shift_confirmed"), None)

    def test_third_party_same_value_upgrades_to_confirmed(self):
        """有第三方（非东财系）同日同值记录 → 才能判 date_shift_confirmed。"""
        self._snapshot(nav="1.1500", date_md="10-30")
        self._nav("000003", "2026-10-30", 1.1440)
        self._nav("000003", "2026-11-02", 1.1500, src="dj_nav")
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["date_class"], "date_shift_confirmed")
        self.assertEqual(row["status"], "date_shift")
        self.assertEqual(json.loads(row["detail_json"])["evidence"], "third_party_same_value")
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["by_date_class"].get("date_shift_confirmed"), 1)
        self.assertEqual(s["date_issue"], 1)

    def test_same_day_pass_with_equal_other_date_is_ambiguous(self):
        """同日数值通过、但数值也等于另一交易日 → 不改判，只披露 ambiguous。"""
        self._snapshot(nav="1.1440", date_md="10-30")
        self._nav("000003", "2026-10-30", 1.1440)
        self._nav("000003", "2026-11-02", 1.1440)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "pass")
        self.assertEqual(row["date_class"], "same_day")
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["comparable"], 1)
        self.assertEqual(s["ambiguous_equal_dates"], 1)

    def test_raw_response_date_beats_stale_stored_date(self):
        """F-24：库内 nav_date_md 陈旧时以原始响应日期为准，并计 stale_snapshot_date。"""
        sha = self._raw_status(code="000003", nav="1.1500", date_md="12-07")
        self.conn.execute(
            "INSERT INTO src_snapshot_status(business_date, observed_at, code, name, type_text,"
            " unit_nav, nav_date_md, purchase_status, redemption_status, raw_sha256)"
            " VALUES('2026-12-08','2026-12-08T13:25:02+08:00','000003','样本债基',"
            " '债券型-混合二级',1.1500,'12-04','开放申购','开放赎回',?)", (sha,))
        self._nav("000003", "2026-12-07", 1.1500)
        self._nav("000003", "2026-12-04", 1.1400)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-12-08", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, date_a, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["date_a"], "2026-12-07")     # 原始响应的日期
        self.assertEqual(row["status"], "pass")           # 与 12-07 同日同值
        self.assertEqual(row["date_class"], "same_day")
        # 通过行不写 detail（省空间），日期来源由 check_daily 的计数证明
        self.assertEqual(res["date_source"].get("raw"), 1)
        self.assertEqual(res["stale_snapshot_date"], 1)
        self.assertEqual(res["date_source"]["raw"], 1)
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["stale_snapshot_date"], 1)


    def test_far_away_equal_value_is_not_date_shift(self):
        """数值等于很多年前的某一天不算日期错位（12-09 生产里 28 条全是这种）。

        净值 1.0000 在新基金成立初期会连续多日出现，也会在别的年份同月同日出现；
        不加窗口时"数值精确命中"会把 2016-09-27 当成 2026-09-27 的错位证据。
        """
        self._snapshot(nav="1.0000", date_md="09-28", bd="2026-09-29")
        self._nav("000003", "2026-09-28", 1.0100)
        self._nav("000003", "2016-09-28", 1.0000)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-09-29", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertNotEqual(row["status"], "date_shift")
        self.assertEqual(row["date_class"], "same_day")

    def test_weekend_snapshot_date_is_unverifiable(self):
        """快照 MM-DD 落在周末 → 该日期不可能有正式净值，判 undetermined 而不是错位。

        12-09 生产 28 条 date_shift 抽样 20 条里有 9 条 date_a 是周六/周日
        （2026-09-27、2026-03-08、2026-06-27…），根因是快照日期字段不可信。
        """
        self._snapshot(nav="1.0000", date_md="09-27", bd="2026-09-28")
        self._nav("000003", "2026-09-25", 0.9990)   # 与快照值不等，排除"数值命中"干扰
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-09-28", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, basis, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "undetermined")
        self.assertEqual(row["date_class"], "undetermined")
        self.assertEqual(row["basis"], "non_trading_snapshot_date")
        self.assertEqual(json.loads(row["detail_json"])["reason"], "snapshot_date_not_trading")

    def test_weekend_with_numeric_hit_is_still_suspected(self):
        """非交易日 + 数值精确命中另一交易日 → 数值证据更强，判 suspected 而非 undetermined。"""
        self._snapshot(nav="1.0000", date_md="09-27", bd="2026-09-28")
        self._nav("000003", "2026-09-25", 1.0000)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-09-28", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "date_shift")
        self.assertEqual(row["date_class"], "date_shift_suspected")
        det = json.loads(row["detail_json"])
        self.assertTrue(det["snapshot_date_not_trading"])
        self.assertEqual(det["value_matches_nav_date"], "2026-09-25")

    def test_nearby_equal_value_is_suspected(self):
        """邻近窗口（±10 天）内数值精确命中另一交易日 → date_shift_suspected。"""
        self._snapshot(nav="1.1500", date_md="10-30")
        self._nav("000003", "2026-10-30", 1.1440)
        self._nav("000003", "2026-11-05", 1.1500)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class, detail_json FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "date_shift")
        self.assertEqual(row["date_class"], "date_shift_suspected")
        self.assertEqual(json.loads(row["detail_json"])["value_matches_nav_date"], "2026-11-05")

    def test_soft_without_evidence_stays_soft(self):
        self._snapshot(nav="1.1500", date_md="10-30")
        self._nav("000003", "2026-10-30", 1.1440)
        self._nav("000003", "2026-11-02", 1.1490)  # 近似但不等
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        row = self.conn.execute(
            "SELECT status, date_class FROM nav_cross_check"
            " WHERE batch_id=? AND field='unit_nav'", (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "soft")
        self.assertEqual(row["date_class"], "same_day")
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["comparable"], 1)
        self.assertEqual(s["soft"], 1)

    def test_legacy_rows_are_counted_but_not_used(self):
        """A3：basis 为空的旧语义行单列 legacy，不进同日分母。"""
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        res = cross.check_daily(self.conn, "2026-11-01", self.cfg, run_id="run-1")
        self.conn.execute(
            "INSERT INTO nav_cross_check(check_id, business_date, fcode, source_a, source_b,"
            " field, value_a, value_b, status, checked_at, pair_kind, basis, date_class, batch_id)"
            " VALUES('legacy-1','2026-11-01','000003','em_pzd','dj_nav','unit_nav',1.0,1.0,"
            " 'pass','2026-11-01T09:00:00+08:00','cross_source',NULL,'legacy',?)",
            (res["batch_id"],))
        self.conn.commit()
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["legacy_rows"], 1)
        self.assertEqual(s["comparable"], 1)  # 只有本轮那一条

    def test_missing_second_source_is_recorded(self):
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        cfg = StubCfg(Path(self.tmp.name), sources=["dj_nav"])
        from fundana.fetch import http as http_mod

        class DeadFetcher:
            def __init__(self, *a, **kw):
                pass

            def get(self, sid, key, **kw):
                class R:
                    business_ok = False
                    text = ""
                return R()

        orig = http_mod.Fetcher
        http_mod.Fetcher = DeadFetcher
        try:
            res = cross.check_sample(self.conn, cfg, ["000003"], "run-1",
                                     business_date="2026-11-01")
        finally:
            http_mod.Fetcher = orig
        self.assertEqual(res["degraded"], 1)
        self.assertEqual(res["missing"], 1)
        row = self.conn.execute(
            "SELECT status, date_class FROM nav_cross_check WHERE batch_id=?",
            (res["batch_id"],)).fetchone()
        self.assertEqual(row["status"], "missing_b")
        self.assertEqual(row["date_class"], "missing")
        # 重跑同一批次不双计
        http_mod.Fetcher = DeadFetcher
        try:
            res2 = cross.check_sample(self.conn, cfg, ["000003"], "run-1",
                                      business_date="2026-11-01")
        finally:
            http_mod.Fetcher = orig
        self.assertEqual(res2["batch_id"], res["batch_id"])
        n = self.conn.execute("SELECT COUNT(*) FROM nav_cross_check WHERE batch_id=?",
                              (res["batch_id"],)).fetchone()[0]
        self.assertEqual(n, 1)


class PairKindTest(Base):
    def test_vendor_decides_pair_kind(self):
        # 2026-12 Stage 6.1 §八：不同 vendor 不再自动算跨源，pair_kind_of 的门槛
        # 抬到 independent_channel。em_* 全属东财 -> same_vendor；dj_nav / tx_nav
        # 与东财同日值逐位一致（Stage 6 §3，48/48）、上游未证实，只能算
        # different_vendor_unverified；unknownsrc_a 的 vendor 无法确认 -> unknown_lineage。
        # 三者落到旧报表口径都是 same_source，所以这里改的是断言，不是行为。
        self.assertEqual(cross.pair_kind_of("em_pzd", "em_lsjz"), "same_source")
        self.assertEqual(cross.pair_kind_of("em_pzd", "em_b1"), "same_source")
        self.assertEqual(cross.pair_kind_of("em_pzd", "dj_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of("em_pzd", "tx_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of(None, "dj_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of("unknownsrc_a", "dj_nav"), "same_source")
        # 五级口径下的真实级别，防止"降级"被悄悄改回去
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav"),
                         "different_vendor_unverified")
        self.assertEqual(cross.independence_of("em_pzd", "tx_nav"),
                         "different_vendor_unverified")
        self.assertEqual(cross.independence_of("unknownsrc_a", "dj_nav"),
                         "unknown_lineage")
        # 只有官方披露渠道（EID/csrc）或人工确认的上游独立才升到 cross_source
        self.assertEqual(cross.pair_kind_of("em_pzd", "csrc_lifecycle"), "cross_source")

    def test_degraded_second_source_is_same_source(self):
        """A3：蛋卷失败降级东财 lsjz，必须落成同源对，不能冒充独立跨源。"""
        self._snapshot()
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        cfg = StubCfg(Path(self.tmp.name), sources=["dj_nav", "em_lsjz"])
        from fundana.fetch import http as http_mod

        lsjz_body = json.dumps({"Data": {"LSJZList": [
            {"FSRQ": "2026-10-30", "DWJZ": "1.1440", "JZZZL": "0.05"}]}})

        class Resp:
            def __init__(self, text, ok=True):
                self.text = text
                self.business_ok = ok

        class FallbackFetcher:
            def __init__(self, *a, **kw):
                pass

            def get(self, sid, key, **kw):
                if sid == "dj_nav":
                    return Resp("", False)      # 蛋卷不可用
                return Resp(lsjz_body, True)     # 降级到东财 lsjz

        orig = http_mod.Fetcher
        http_mod.Fetcher = FallbackFetcher
        try:
            res = cross.check_sample(self.conn, cfg, ["000003"], "run-1",
                                     business_date="2026-11-01")
        finally:
            http_mod.Fetcher = orig
        rows = self.conn.execute(
            "SELECT source_a, source_b, pair_kind, source_vendor_b FROM nav_cross_check"
            " WHERE batch_id=?", (res["batch_id"],)).fetchall()
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["source_b"], "em_lsjz")
            self.assertEqual(r["pair_kind"], "same_source")
            self.assertEqual(r["source_vendor_b"], "eastmoney")
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["cross_source"]["comparable"], 0)


if __name__ == "__main__":
    unittest.main()
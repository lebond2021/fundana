"""证监会 EID 生命周期采集的解析/窗口/PDF 日期契约测试（不联网）。"""
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fundana import db, lifecycle_csrc as lc
from fundana.fetch.http import Fetcher
from fundana.fetch.parsers import ParseError, parse_csrc_lifecycle


SAMPLE = {
    "iTotalRecords": 2,
    "aaData": [
        {"fundCode": "008516", "fundShortName": "浦银盛熙一年定开债券",
         "reportCode": "FB060010", "reportName": "清算报告",
         "reportDesp": "清算报告", "reportSendDate": "2026-11-05",
         "reportYear": "2026", "organName": "浦银", "uploadInfoId": 1617188},
        {"fundCode": "97001", "reportCode": "FB060010", "reportName": "境外",
         "reportSendDate": "2026-11-05", "uploadInfoId": 1},
    ],
}


class TestParseCsrcLifecycle(unittest.TestCase):
    def test_keeps_six_digit_and_date(self):
        out = parse_csrc_lifecycle(json.dumps(SAMPLE, ensure_ascii=False))
        self.assertEqual(out["total"], 2)
        self.assertEqual(len(out["rows"]), 1)
        self.assertEqual(out["rows"][0]["fcode"], "008516")
        self.assertEqual(out["rows"][0]["report_send_date"], "2026-11-05")

    def test_success_false_is_business_failure(self):
        with self.assertRaises(ParseError):
            parse_csrc_lifecycle('{"success":false,"message":"仅支持30天"}')

    def test_missing_aadata_is_business_failure(self):
        with self.assertRaises(ParseError):
            parse_csrc_lifecycle('{"iTotalRecords":0}')


class TestWindows(unittest.TestCase):
    def test_windows_cover_range_and_are_at_most_30_days(self):
        ws = list(lc.windows("2026-01-01", "2026-03-15"))
        self.assertEqual(ws[0][0], "2026-01-01")
        self.assertEqual(ws[-1][1], "2026-03-15")
        for start, end in ws:
            self.assertLessEqual((lc._date(end) - lc._date(start)).days, 29)
        # 连续且不重叠
        for (_, prev_end), (next_start, _) in zip(ws, ws[1:]):
            self.assertEqual((lc._date(next_start) - lc._date(prev_end)).days, 1)


class TestAoData(unittest.TestCase):
    def test_is_datatables_array_with_paging_keys(self):
        ao = json.loads(lc._ao_data("FB060010", "2026-01-01", "2026-01-30", 100))
        self.assertIsInstance(ao, list)
        names = {x["name"]: x["value"] for x in ao}
        self.assertEqual(names["reportType"], "FB060010")
        self.assertEqual(names["iDisplayStart"], 100)
        self.assertEqual(names["iDisplayLength"], 100)
        self.assertIn("sEcho", names)


class TestPdfDates(unittest.TestCase):
    def test_extracts_last_operating_and_liquidation_start(self):
        text = ("本基金最后运作日为 2026 年 9 月 15 日，自 2026 年 9 月 16 日进\n\n"
                "入清算期。")
        out = lc.parse_pdf_dates(text)
        self.assertEqual(out["last_operating_date"], "2026-09-15")
        self.assertEqual(out["liquidation_start"], "2026-09-16")

    def test_does_not_invent_dates(self):
        self.assertEqual(lc.parse_pdf_dates("清算报告无日期"), {})

    def test_invalid_date_is_ignored(self):
        self.assertEqual(lc.parse_pdf_dates("最后运作日为 2026 年 2 月 30 日"), {})


class TestPickCandidate(unittest.TestCase):
    def test_prefers_liquidation_report(self):
        items = [
            {"report_code": "FC030010", "report_send_date": "2026-09-01", "upload_info_id": "1"},
            {"report_code": "FB060010", "report_send_date": "2026-10-01", "upload_info_id": "2"},
        ]
        self.assertEqual(lc._pick_candidate(items)["report_code"], "FB060010")


class TestPdfCacheFallback(unittest.TestCase):
    """PDF 的 ttl 是 3650 天：raw 对象一旦被清理，命中缓存行就永远取不到。

    2026-12-08 隔离回放里 lifecycle 阶段就死在这里
    （KeyError: raw_object 不存在: da126e11…），生产 raw 目录里也确实没有该对象。
    """

    class Cfg:
        def __init__(self, root: Path):
            self.app = {"db": {"busy_timeout_ms": 15000, "wal": False},
                        "fetch": {"user_agent": "t", "retries": 1,
                                  "retry_backoff_s": [0], "timeout_s": 5}}
            self.root = root
            self.report_root = root / "reports"
            self.report_root.mkdir(parents=True, exist_ok=True)
            self.db_path = root / "t.db"
            self.raw_dir = root / "raw"
            self.freeze_dir = root / "freeze"
            self.code_version = "0.1.0"
            self.sources = {"csrc_lifecycle_pdf": SimpleNamespace(
                url="http://example.invalid/pdf?instanceid={code}", encoding="utf-8",
                headers={}, ttl_days=3650, rate_qps=0)}

        def get(self, *keys, default=None):
            return default

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = self.Cfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.fetcher = Fetcher(self.cfg, self.conn, "run1")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_missing_raw_object_is_refetched(self):
        db.update_source_state(self.conn, "csrc_lifecycle_pdf", "1617188", "ok",
                               "deadbeef" * 8, None, True)
        self.conn.commit()
        calls = []

        class _Resp:
            status_code = 200
            content = b"%PDF-1.4 fake-body"
            headers = {}

        def _fake_get(url, **kw):
            calls.append(url)
            return _Resp()

        self.fetcher.session.get = _fake_get  # type: ignore[assignment]
        body, sha, status = lc._fetch_pdf(self.fetcher, "1617188")
        self.assertEqual(status, "ok")
        self.assertTrue(body.startswith(b"%PDF"))
        self.assertEqual(db.get_raw(self.conn, sha), body)
        self.assertEqual(len(calls), 1)
        # 新的 sha 覆盖 source_state，后续命中能真正读到对象
        self.assertEqual(self.fetcher.is_fresh("csrc_lifecycle_pdf", "1617188"), sha)


if __name__ == "__main__":
    unittest.main()

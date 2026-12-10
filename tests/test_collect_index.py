"""指数日线采集：主源东财失败时回落腾讯，并落实际生效的 source_id。"""
import json
import tempfile
import unittest
from pathlib import Path

from fundana import collect, db
from fundana.fetch.http import FetchResult


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.root = root
        self.report_root = root / "reports"
        self.report_root.mkdir(parents=True, exist_ok=True)
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


def tx_body(symbol: str, days=("2026-12-02", "2026-12-03")) -> str:
    bars = [[d, "100.0", str(100.0 + i), "101.0", "99.0", "1000"] for i, d in enumerate(days)]
    return json.dumps({"code": 0, "msg": "", "data": {symbol: {"day": bars}}})


EM_BODY = json.dumps({"data": {"name": "国债指数", "klines": ["2026-12-02,100.00", "2026-12-03,101.00"]}})


class FakeFetcher:
    """只实现 collect_index 用到的三个方法：get / post_form / mark_business_failure。"""

    def __init__(self, conn, responses):
        self.conn = conn
        self.responses = responses
        self.calls = []
        self.failures = []

    def get(self, source_id, key=None, **kwargs):
        self.calls.append((source_id, key))
        return self.responses[source_id](key)

    def post_form(self, source_id, key=None, **kwargs):
        return FetchResult(source_id, key, "u", None, "", None, False, "timeout", "fake")

    def mark_business_failure(self, result, status, message):
        self.failures.append((result.source_id, status, message))
        return result


def ok_res(source_id, key, text):
    return FetchResult(source_id, key, "u", 200, text, "sha-" + str(key), True, "ok")


def down_res(source_id, key):
    return FetchResult(source_id, key, "u", None, "", None, False, "timeout", "RemoteDisconnected")


class IndexFallbackTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _sources(self):
        rows = self.conn.execute(
            "SELECT DISTINCT source_id FROM market_index_daily ORDER BY source_id").fetchall()
        return [r[0] for r in rows]

    def test_falls_back_to_tencent_and_records_source(self):
        fetcher = FakeFetcher(self.conn, {
            "em_index_kline": lambda key: down_res("em_index_kline", key),
            "tx_index_kline": lambda key: ok_res("tx_index_kline", key, tx_body("sh" + str(key))),
        })
        out = collect.collect_index(fetcher)
        self.assertTrue(out["factor_ok"], out["series"])
        self.assertEqual(self._sources(), ["tx_index_kline"])
        for code in collect.INDEX_SERIES:
            self.assertEqual(out["series"][code]["source"], "tx_index_kline")
            self.assertEqual(out["series"][code]["rows"], 2)

    def test_dead_source_is_tried_once(self):
        fetcher = FakeFetcher(self.conn, {
            "em_index_kline": lambda key: down_res("em_index_kline", key),
            "tx_index_kline": lambda key: ok_res("tx_index_kline", key, tx_body("sh" + str(key))),
        })
        collect.collect_index(fetcher)
        em_calls = [c for c in fetcher.calls if c[0] == "em_index_kline"]
        self.assertEqual(len(em_calls), 1, fetcher.calls)

    def test_primary_source_wins_when_healthy(self):
        fetcher = FakeFetcher(self.conn, {
            "em_index_kline": lambda key: ok_res("em_index_kline", key, EM_BODY),
            "tx_index_kline": lambda key: ok_res("tx_index_kline", key, tx_body("sh" + str(key))),
        })
        out = collect.collect_index(fetcher)
        self.assertTrue(out["factor_ok"], out["series"])
        self.assertEqual(self._sources(), ["em_index_kline"])
        self.assertEqual([c for c in fetcher.calls if c[0] == "tx_index_kline"], [])

    def test_all_sources_down_keeps_attempts(self):
        fetcher = FakeFetcher(self.conn, {
            "em_index_kline": lambda key: down_res("em_index_kline", key),
            "tx_index_kline": lambda key: down_res("tx_index_kline", key),
        })
        out = collect.collect_index(fetcher)
        self.assertFalse(out["factor_ok"])
        self.assertEqual(out["rows"], 0)
        self.assertEqual(out["series"]["000012"]["status"], "timeout")
        self.assertEqual(len(out["series"]["000012"]["attempts"]), 2)


if __name__ == "__main__":
    unittest.main()

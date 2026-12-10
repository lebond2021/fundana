"""抓取缓存的新鲜度判定：HTTP 200 但解析失败的响应不能算缓存命中。"""
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from fundana import db
from fundana.fetch.http import Fetcher, FetchResult


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False},
                    "fetch": {"user_agent": "test-agent", "retries": 1,
                              "retry_backoff_s": [0], "timeout_s": 5}}
        self.root = root
        self.report_root = root / "reports"
        self.report_root.mkdir(parents=True, exist_ok=True)
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self.sources = {"s": SimpleNamespace(url="http://example.invalid/{code}",
                                             encoding="utf-8", headers={},
                                             ttl_days=1, rate_qps=0)}

    def get(self, *keys, default=None):
        return default


class FreshnessTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.fetcher = Fetcher(self.cfg, self.conn, "run1")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _seed_ok(self):
        db.update_source_state(self.conn, "s", "k", "ok", "abc", None, True)
        self.conn.commit()

    def test_ok_state_is_fresh(self):
        self._seed_ok()
        self.assertEqual(self.fetcher.is_fresh("s", "k"), "abc")

    def test_parse_failed_state_is_not_fresh(self):
        self._seed_ok()
        self.conn.execute("UPDATE source_state SET last_status='parse_failed'"
                          " WHERE source_id='s' AND key='k'")
        self.conn.commit()
        self.assertIsNone(self.fetcher.is_fresh("s", "k"))

    def test_cache_hit_with_present_raw_object_is_used(self):
        self._seed_ok()  # last_raw_sha256='abc'
        db.put_raw(self.conn, self.cfg, b"cached-body", "http://example.invalid/k", 200,
                   "text/plain", "utf-8")
        self.conn.commit()
        sha = self.conn.execute("SELECT sha256 FROM raw_object").fetchone()[0]
        self.conn.execute("UPDATE source_state SET last_raw_sha256=? WHERE source_id='s'",
                          (sha,))
        self.conn.commit()
        res = self.fetcher.get("s", "k")
        self.assertTrue(res.from_cache)
        self.assertEqual(res.text, "cached-body")

    def test_cache_hit_with_missing_raw_object_refetches(self):
        """raw 目录会被清理，缓存行却还在：读不到对象必须回落到网络，不能 KeyError。

        2026-12-08 隔离回放里 lifecycle 采集就死在这里
        （KeyError: raw_object 不存在: da126e11…），而该 sha 在生产 raw 目录里早没了。
        """
        self._seed_ok()  # 指向一个不存在的 sha 'abc'
        calls = []

        class _Resp:
            status_code = 200
            content = b"fresh-body"
            headers = {"Content-Type": "text/plain"}
            encoding = "utf-8"

        def _fake_get(url, **kw):
            calls.append(url)
            return _Resp()

        self.fetcher.session.get = _fake_get  # type: ignore[assignment]
        res = self.fetcher.get("s", "k")
        self.assertFalse(res.from_cache)
        self.assertEqual(res.text, "fresh-body")
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.fetcher.is_fresh("s", "k"), res.raw_sha256)

    def test_mark_business_failure_clears_freshness(self):
        self._seed_ok()
        res = FetchResult("s", "k", "http://x", 200, "{}", "abc", True, "ok")
        self.fetcher.mark_business_failure(res, "parse_failed", "bad body")
        state = db.get_source_state(self.conn, "s", "k")
        self.assertIsNone(state["last_success_at"])
        self.assertIsNone(state["last_raw_sha256"])
        self.assertEqual(state["last_status"], "parse_failed")
        self.assertIsNone(self.fetcher.is_fresh("s", "k"))


if __name__ == "__main__":
    unittest.main()

class PostFormOriginTest(unittest.TestCase):
    """post_form 必须和 get 一样支持 raw_origin/raw_replaces（F-31）。

    12-09 隔离 daily 里 index 阶段的 chinabond 采集报
    "name 'raw_origin' is not defined"：post_form 内部用了这两个名字，
    但函数签名里没有。异常被 collect_index 兜住，只留下一个 failed 阶段，
    真正的上游错误（HTTP 405）也被掩盖了 —— 债券总回报基准因此长期 0 行。
    """

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.cfg.sources["p"] = SimpleNamespace(url="http://example.invalid/p",
                                                encoding="utf-8", headers={},
                                                ttl_days=1, rate_qps=0)
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        self.fetcher = Fetcher(self.cfg, self.conn, "run1")

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _stub_post(self, status=200, body=b'{"CFZS_00":{"1":99.9}}'):
        resp = SimpleNamespace(status_code=status, content=body,
                               headers={"Content-Type": "application/json"},
                               encoding="utf-8")
        self.fetcher.session.post = lambda *a, **k: resp

    def test_post_form_accepts_raw_origin(self):
        import inspect
        params = inspect.signature(Fetcher.post_form).parameters
        self.assertIn("raw_origin", params)
        self.assertIn("raw_replaces", params)

    def test_post_form_stores_origin_on_success(self):
        self._stub_post()
        res = self.fetcher.post_form("p", key="k", data={"a": "1"}, force=True,
                                     raw_origin="refetch")
        self.assertTrue(res.business_ok)
        row = self.conn.execute("SELECT origin FROM raw_object WHERE sha256=?",
                                (res.raw_sha256,)).fetchone()
        self.assertIsNotNone(row)
        self.assertEqual(row[0], "refetch")

    def test_post_form_error_path_does_not_mask_status(self):
        self._stub_post(status=405, body=b"method not allowed")
        res = self.fetcher.post_form("p", key="k", data={"a": "1"}, force=True)
        self.assertFalse(res.business_ok)
        self.assertEqual(res.status, "http_error")
        self.assertEqual(res.http_status, 405)

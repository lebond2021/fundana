"""Stage 6.5 融合层测试：分页采集、只填空档、证据可回查、撤源失效、幂等。

这些用例只碰临时库，不联网（Fetcher 用 FakeFetcher 替身），
验证的是"写入 canonical 前必须守住的那几条"，不是覆盖率。
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana import navfusion
from fundana.fetch.http import FetchResult, Fetcher

CODE = "213907"


class FakeFetcher:
    """按变量返回预先造好的分页响应；记录每次请求的 (source, key, variables)。"""

    def __init__(self, pages):
        self.pages = pages          # {page: [items...] 或 "ERR"}
        self.calls = []

    def get(self, source_id, key=None, *, variables=None, **kw):
        page = (variables or {}).get("page", 1)
        self.calls.append((source_id, key, dict(variables or {})))
        body = self.pages.get(page)
        if body == "ERR":
            raise RuntimeError("boom")
        items = body or []
        text = json.dumps({"data": {"items": items}})
        sha = "sha-page-%s" % page
        return FetchResult(source_id, key, "fake://%s" % page, 200, text, sha, True, "ok")


def _items(*pairs):
    return [{"date": d, "nav": n, "value": n, "percentage": None} for d, n in pairs]


class ObservationsTest(unittest.TestCase):
    def test_pages_merge_and_per_row_sha(self):
        f = FakeFetcher({1: _items(("2026-12-08", "1.4482"), ("2026-12-07", "1.4481")),
                         2: _items(("2026-12-04", "1.4470")),
                         3: []})
        got = navfusion.observations(f, CODE, as_of="2026-12-08", page_size=1000, max_pages=5)
        self.assertEqual(len(got["observations"]), 3)
        self.assertEqual(got["stop_reason"], "empty")
        self.assertEqual(got["pages"], 3)
        sha_by_date = {o["nav_date"]: o["raw_sha256"] for o in got["observations"]}
        self.assertEqual(sha_by_date["2026-12-08"], "sha-page-1")
        self.assertEqual(sha_by_date["2026-12-04"], "sha-page-2")

    def test_repeated_page_stops(self):
        same = _items(("2026-12-08", "1.4482"))
        f = FakeFetcher({1: same, 2: same, 3: same})
        got = navfusion.observations(f, CODE, page_size=10, max_pages=5)
        self.assertEqual(got["stop_reason"], "repeated")
        self.assertEqual(len(got["observations"]), 1)

    def test_as_of_cuts_future_rows(self):
        f = FakeFetcher({1: _items(("2026-12-09", "1.5000"), ("2026-12-08", "1.4482")), 2: []})
        got = navfusion.observations(f, CODE, as_of="2026-12-08", page_size=10, max_pages=3)
        self.assertEqual([o["nav_date"] for o in got["observations"]], ["2026-12-08"])

    def test_duplicate_date_counts_revision(self):
        # 第二页首行日期必须不同，否则会先命中"重复页"停止，来不及计修订
        f = FakeFetcher({1: _items(("2026-12-08", "1.4482"), ("2026-12-04", "1.4470")),
                         2: _items(("2026-12-07", "1.4481"), ("2026-12-08", "1.4483")),
                         3: []})
        got = navfusion.observations(f, CODE, page_size=10, max_pages=4)
        self.assertEqual(got["revisions"], 1)
        by_date = {o["nav_date"]: o for o in got["observations"]}
        self.assertEqual(by_date["2026-12-08"]["unit_nav"], 1.4483)
        self.assertEqual(by_date["2026-12-08"]["raw_sha256"], "sha-page-2")

    def test_error_is_recorded_not_raised(self):
        f = FakeFetcher({1: "ERR"})
        got = navfusion.observations(f, CODE, page_size=10, max_pages=2)
        self.assertEqual(got["stop_reason"], "error")
        self.assertTrue(got["errors"])


class FuseTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.conn = sqlite3.connect(self.tmp / "t.db")
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE fund (fcode TEXT PRIMARY KEY, identity_status TEXT, fund_status TEXT);
            CREATE TABLE raw_object (sha256 TEXT PRIMARY KEY);
            CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
                growth_pct REAL, nav_source TEXT, raw_sha256 TEXT, revision_no INTEGER,
                date_evidence TEXT, PRIMARY KEY(fcode, nav_date));
            CREATE TABLE fund_nav_retracted (fcode TEXT, nav_date TEXT, unit_nav REAL, acc_nav REAL,
                growth_pct REAL, nav_source TEXT, raw_sha256 TEXT, revision_no INTEGER,
                date_evidence TEXT, retracted_at TEXT, retract_reason TEXT,
                PRIMARY KEY(fcode, nav_date, retracted_at));
            CREATE TABLE fusion_event (fusion_id TEXT PRIMARY KEY, at TEXT, source TEXT,
                as_of TEXT, codes INTEGER, inserted INTEGER, skipped_existing INTEGER,
                skipped_future INTEGER, skipped_invalid INTEGER, conflicts INTEGER,
                retracted INTEGER, dry_run INTEGER, note TEXT);
        """)
        self.conn.execute("INSERT INTO fund VALUES (?,?,?)", (CODE, "ok", "active"))
        for sha in ("sha-page-1", "sha-page-2"):
            self.conn.execute("INSERT INTO raw_object VALUES (?)", (sha,))
        self.conn.commit()
        self.cfg = None
        self._swept = []
        self._orig_sweep = navfusion.metrics_consistency.sweep
        navfusion.metrics_consistency.sweep = self._fake_sweep

    def tearDown(self):
        navfusion.metrics_consistency.sweep = self._orig_sweep
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _fake_sweep(self, conn, cfg, *, as_of, codes=None, sig_limit=0):
        self._swept.append({"as_of": as_of, "codes": list(codes or [])})
        return {"stale": 0, "archived": 0, "recomputed": 0, "codes": len(list(codes or []))}

    def _fetcher(self):
        return FakeFetcher({1: _items(("2026-12-08", "1.4482"), ("2026-12-07", "1.4481")), 2: []})

    def test_fills_gaps_with_provider_date_evidence(self):
        stats = navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        self.assertEqual(stats["inserted"], 2)
        self.assertEqual(stats["raw_missing"], 0)
        rows = self.conn.execute(
            "SELECT nav_date, unit_nav, acc_nav, date_evidence, nav_source FROM fund_nav_daily"
            " ORDER BY nav_date").fetchall()
        self.assertEqual([r["date_evidence"] for r in rows], ["provider_dated"] * 2)
        self.assertEqual(rows[0]["nav_source"], "dj_nav")
        # value == nav 时不编累计净值
        self.assertIsNone(rows[0]["acc_nav"])

    def test_never_overwrites_canonical_but_records_conflict(self):
        self.conn.execute("INSERT INTO fund_nav_daily VALUES (?,?,?,?,?,?,?,?,?)",
                          (CODE, "2026-12-08", 1.5000, None, None, "em_pzd", "sha-em", 0, "change"))
        self.conn.commit()
        stats = navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        self.assertEqual(stats["inserted"], 1)
        self.assertEqual(stats["skipped_existing"], 1)
        self.assertEqual(stats["conflicts"], 1)
        self.assertEqual(stats["conflict_samples"][0]["canonical"], 1.5000)
        kept = self.conn.execute(
            "SELECT unit_nav, nav_source FROM fund_nav_daily WHERE nav_date='2026-12-08'").fetchone()
        self.assertEqual((kept["unit_nav"], kept["nav_source"]), (1.5000, "em_pzd"))

    def test_skips_future_and_invalid_identity(self):
        self.conn.execute("UPDATE fund SET identity_status='conflict' WHERE fcode=?", (CODE,))
        self.conn.commit()
        stats = navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        self.assertEqual(stats["skipped_invalid"], 1)
        self.assertEqual(stats["inserted"], 0)

    def test_future_rows_never_written(self):
        # 未来行在 observations 层就被 as_of 截掉，fuse 的 skipped_future 是第二道保险
        f = FakeFetcher({1: _items(("2026-12-09", "1.5000"), ("2026-12-08", "1.4482")), 2: []})
        stats = navfusion.fuse(self.conn, self.cfg, f, [CODE], as_of="2026-12-08")
        self.assertEqual(stats["inserted"], 1)
        self.assertEqual(stats["skipped_future"], 0)
        dates = [r[0] for r in self.conn.execute(
            "SELECT nav_date FROM fund_nav_daily ORDER BY nav_date")]
        self.assertEqual(dates, ["2026-12-08"])

    def test_missing_raw_is_counted(self):
        self.conn.execute("DELETE FROM raw_object")
        self.conn.commit()
        stats = navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        self.assertEqual(stats["raw_missing"], 1)

    def test_unverified_source_rejected(self):
        with self.assertRaises(ValueError):
            navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], source="em_lsjz")

    def test_dry_run_writes_nothing_but_logs(self):
        stats = navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE],
                              as_of="2026-12-08", dry_run=True)
        self.assertEqual(stats["inserted"], 2)
        n = self.conn.execute("SELECT COUNT(*) FROM fund_nav_daily").fetchone()[0]
        ev = self.conn.execute("SELECT COUNT(*), MAX(dry_run) FROM fusion_event").fetchone()
        self.assertEqual(n, 0)
        self.assertEqual((ev[0], ev[1]), (1, 1))

    def test_idempotent_second_run(self):
        navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        second = navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        self.assertEqual(second["inserted"], 0)
        self.assertEqual(second["skipped_existing"], 2)


class RetractTest(unittest.TestCase):
    setUp = FuseTest.setUp
    tearDown = FuseTest.tearDown
    _fake_sweep = FuseTest._fake_sweep
    _fetcher = FuseTest._fetcher

    def test_retract_archives_and_invalidates(self):
        navfusion.fuse(self.conn, self.cfg, self._fetcher(), [CODE], as_of="2026-12-08")
        out = navfusion.retract_source(self.conn, self.cfg, source="dj_nav",
                                       reason="disabled", as_of="2026-12-08")
        self.assertEqual(out["archived"], 2)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM fund_nav_daily").fetchone()[0], 0)
        arch = self.conn.execute(
            "SELECT COUNT(*), MIN(retract_reason) FROM fund_nav_retracted").fetchone()
        self.assertEqual((arch[0], arch[1]), (2, "disabled"))
        self.assertEqual(self._swept[-1]["as_of"], "2026-12-08")
        self.assertEqual(self._swept[-1]["codes"], [CODE])

    def test_partial_retract_keeps_later_rows(self):
        f = FakeFetcher({1: _items(("2026-12-08", "1.4482"), ("2024-06-03", "1.3000")), 2: []})
        navfusion.fuse(self.conn, self.cfg, f, [CODE], as_of="2026-12-08")
        out = navfusion.retract_source(self.conn, self.cfg, source="dj_nav",
                                       as_of="2024-12-31")
        self.assertEqual(out["archived"], 1)
        left = self.conn.execute(
            "SELECT nav_date FROM fund_nav_daily").fetchall()
        self.assertEqual([r["nav_date"] for r in left], ["2026-12-08"])

    def test_retract_without_rows_is_noop(self):
        out = navfusion.retract_source(self.conn, self.cfg, source="dj_nav")
        self.assertEqual(out["archived"], 0)
        self.assertEqual(self._swept, [])


class TxNavTest(unittest.TestCase):
    """腾讯单只净值：容灾只补当日一行，接口边界用测试钉住。"""

    BODY = ('v_jj213907="213907~宝盈增强收益债券A/B~0.0000~0.0000~~1.4482~1.4482~0.0000~2026-12-08~";\n'
            'v_jj021834="021834~坏行基金~0.0000~0.0000~~~~";')

    def test_parse_and_single_row(self):
        f = FakeFetcher({})
        f.pages = {}
        class TxFetcher:
            def get(self, source_id, key=None, *, variables=None, **kw):
                assert source_id == "tx_nav", source_id
                return FetchResult(source_id, key, "fake://tx", 200,
                                   TxNavTest.BODY, "sha-tx-1", True, "ok")
        got = navfusion.observations(TxFetcher(), "213907", as_of="2026-12-08",
                                     source="tx_nav")
        self.assertEqual(got["stop_reason"], "single_row")
        self.assertEqual(len(got["observations"]), 1)
        row = got["observations"][0]
        self.assertEqual(row["nav_date"], "2026-12-08")
        self.assertAlmostEqual(row["unit_nav"], 1.4482)
        self.assertEqual(row["raw_sha256"], "sha-tx-1")

    def test_future_row_is_not_observed(self):
        class TxFetcher:
            def get(self, source_id, key=None, *, variables=None, **kw):
                return FetchResult(source_id, key, "fake://tx", 200,
                                   TxNavTest.BODY, "sha-tx-1", True, "ok")
        got = navfusion.observations(TxFetcher(), "213907", as_of="2026-12-07",
                                     source="tx_nav")
        self.assertEqual(got["observations"], [])
        self.assertEqual(got["stop_reason"], "future_or_bad_date")

    def test_unknown_code_has_no_row(self):
        class TxFetcher:
            def get(self, source_id, key=None, *, variables=None, **kw):
                return FetchResult(source_id, key, "fake://tx", 200,
                                   'v_jj000003="000003~x~0~0~~0.9160~1.1260~0.88~2026-12-08~";',
                                   "sha-tx-2", True, "ok")
        got = navfusion.observations(TxFetcher(), "213907", as_of="2026-12-08",
                                     source="tx_nav")
        self.assertEqual(got["stop_reason"], "no_row")
        self.assertEqual(got["observations"], [])


class TxFuseTest(unittest.TestCase):
    # tearDown 也必须绑定：只绑 setUp 会把 consistency.sweep 的 monkeypatch 漏到后续测试
    setUp = FuseTest.setUp
    tearDown = FuseTest.tearDown
    _fake_sweep = FuseTest._fake_sweep

    def test_tx_fills_only_missing_and_is_retractable(self):
        class TxFetcher:
            def get(self, source_id, key=None, *, variables=None, **kw):
                return FetchResult(source_id, key, "fake://tx", 200,
                                   'v_jj213907="213907~x~0~0~~1.4482~1.4482~0.0~2026-12-08~";',
                                   "sha-tx-9", True, "ok")
        res = navfusion.fuse(self.conn, self.cfg, TxFetcher(), ["213907"],
                             as_of="2026-12-08", source="tx_nav", dry_run=False)
        self.assertEqual(res["inserted"], 1)
        row = self.conn.execute(
            "SELECT nav_source, date_evidence, unit_nav FROM fund_nav_daily"
            " WHERE fcode='213907' AND nav_date='2026-12-08'").fetchone()
        self.assertEqual(row["nav_source"], "tx_nav")
        self.assertEqual(row["date_evidence"], "provider_dated")
        self.assertAlmostEqual(row["unit_nav"], 1.4482)
        out = navfusion.retract_source(self.conn, self.cfg, source="tx_nav",
                                       reason="failover_test", as_of="2026-12-08")
        self.assertEqual(out["archived"], 1)
        self.assertEqual(self.conn.execute(
            "SELECT COUNT(*) FROM fund_nav_daily WHERE nav_source='tx_nav'").fetchone()[0], 0)


class StateKeyTest(unittest.TestCase):
    def test_variables_and_params_change_cache_key(self):
        self.assertEqual(Fetcher._state_key(CODE, None, None), CODE)
        self.assertEqual(Fetcher._state_key(CODE, {"page": 2, "size": 1000}, None),
                         "213907|page=2&size=1000")
        self.assertEqual(Fetcher._state_key(CODE, {"page": 1}, {"size": 5}),
                         "213907|page=1&size=5")
        self.assertNotEqual(Fetcher._state_key(CODE, {"page": 1}, None),
                            Fetcher._state_key(CODE, {"page": 2}, None))


if __name__ == "__main__":
    unittest.main()

class RawEvidenceTest(unittest.TestCase):
    """§十二 12.1：DB 里有 raw_object 行不等于文件级证据完整。"""

    class Cfg:
        pass

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.conn = sqlite3.connect(self.tmp / "t.db")
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("CREATE TABLE raw_object (sha256 TEXT PRIMARY KEY)")
        self.cfg = self.Cfg()
        self.cfg.raw_dir = self.tmp / "raw"
        self.cfg.raw_dir.mkdir()

    def tearDown(self):
        self.conn.close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    def _put(self, body: bytes) -> str:
        import gzip
        import hashlib
        sha = hashlib.sha256(body).hexdigest()
        self.conn.execute("INSERT INTO raw_object VALUES (?)", (sha,))
        path = self.cfg.raw_dir / sha[:2] / (sha + ".gz")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(gzip.compress(body, compresslevel=6))
        self.conn.commit()
        return sha

    def test_all_levels_pass(self):
        sha = self._put(b'{"data":1}')
        out = navfusion.raw_evidence(self.conn, self.cfg, [sha, sha])
        self.assertTrue(out["ok"])
        self.assertEqual(out["checked"], 1)      # 去重
        self.assertEqual(out["hash_ok"], 1)

    def test_file_missing_is_reported(self):
        sha = self._put(b"abc")
        (self.cfg.raw_dir / sha[:2] / (sha + ".gz")).unlink()
        out = navfusion.raw_evidence(self.conn, self.cfg, [sha])
        self.assertFalse(out["ok"])
        self.assertEqual(out["file_missing"], 1)
        self.assertEqual(out["samples"][0]["state"], "file_missing")

    def test_row_missing_is_reported(self):
        out = navfusion.raw_evidence(self.conn, self.cfg, ["0" * 64])
        self.assertFalse(out["ok"])
        self.assertEqual(out["row_missing"], 1)

    def test_hash_mismatch_is_reported(self):
        sha = self._put(b"payload")
        import gzip
        (self.cfg.raw_dir / sha[:2] / (sha + ".gz")).write_bytes(gzip.compress(b"tampered"))
        out = navfusion.raw_evidence(self.conn, self.cfg, [sha])
        self.assertFalse(out["ok"])
        self.assertEqual(out["hash_mismatch"], 1)

    def test_empty_input_is_not_ok(self):
        self.assertFalse(navfusion.raw_evidence(self.conn, self.cfg, [])["ok"])

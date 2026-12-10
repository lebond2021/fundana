"""D 批：PIT 指标取数（F-08）与 raw 证据巡检（F-10）。"""
from __future__ import annotations

import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana.audit import raw_evidence
from fundana.metrics import pit


def _conn() -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript(
        """
        CREATE TABLE fund_metric_snapshot(fcode TEXT, as_of TEXT, period_days INTEGER,
            formula_contract TEXT, start_date TEXT, end_date TEXT, n_obs INTEGER, years REAL,
            annual_dec REAL, vol_dec REAL, mdd_dec REAL, sharpe REAL, sortino REAL,
            calmar_dec REAL, positive_ratio_pct REAL, non_negative_ratio_pct REAL,
            flat_ratio_pct REAL, coverage_ratio REAL, nav_sig TEXT, computed_at TEXT,
            PRIMARY KEY(fcode, as_of, period_days, formula_contract));
        CREATE TABLE fund_metric_daily(fcode TEXT, as_of TEXT, period_days INTEGER,
            formula_contract TEXT, n_obs INTEGER, years REAL, total_return_pct REAL,
            annual_dec REAL, vol_dec REAL, sharpe REAL, sortino REAL, calmar_dec REAL,
            mdd_dec REAL, non_negative_ratio_pct REAL, fee_pct REAL,
            undefined INTEGER NOT NULL DEFAULT 0, computed_at TEXT,
            PRIMARY KEY(fcode, as_of, period_days, formula_contract));
        CREATE TABLE fund_metric(fcode TEXT, period_days INTEGER, formula_contract TEXT,
            nav_sig TEXT, start_date TEXT, end_date TEXT, n_obs INTEGER, years REAL,
            total_return_pct REAL, annual_dec REAL, vol_dec REAL, positive_ratio_pct REAL,
            flat_ratio_pct REAL, non_negative_ratio_pct REAL, mdd_dec REAL,
            dd_duration_obs INTEGER, sharpe REAL, sharpe_t REAL, sortino REAL,
            calmar_dec REAL, var95_dec REAL, cvar5_dec REAL, raw_sharpe REAL,
            raw_sortino REAL, raw_calmar REAL, sharpe_cap_hit INTEGER, sortino_cap_hit INTEGER,
            calmar_cap_hit INTEGER, undefined_reasons_json TEXT, computed_at TEXT,
            median_gap_days REAL, min_points_used INTEGER, p75_gap_days REAL,
            PRIMARY KEY(fcode, period_days, formula_contract));
        CREATE TABLE fetch_log(id INTEGER PRIMARY KEY AUTOINCREMENT, run_id TEXT,
            source_id TEXT, key TEXT, url TEXT, started_at TEXT, duration_ms INTEGER,
            http_status INTEGER, business_ok INTEGER, status TEXT, error_msg TEXT,
            raw_sha256 TEXT, attempt INTEGER DEFAULT 1);
        CREATE TABLE raw_object(sha256 TEXT PRIMARY KEY, bytes_gz BLOB, raw_size INTEGER,
            content_type TEXT, encoding TEXT, url TEXT, http_status INTEGER, fetched_at TEXT);
        CREATE TABLE raw_evidence_gap(sha256 TEXT PRIMARY KEY, source_id TEXT, key TEXT,
            url TEXT, http_status INTEGER, last_ok_at TEXT, rows_seen INTEGER DEFAULT 0,
            state TEXT DEFAULT 'missing', attempts INTEGER DEFAULT 0, last_attempt_at TEXT,
            refetched_sha TEXT, refetched_at TEXT, note TEXT, created_at TEXT, updated_at TEXT);
        CREATE TABLE raw_refetch_log(id INTEGER PRIMARY KEY AUTOINCREMENT, original_sha TEXT,
            new_sha TEXT, source_id TEXT, key TEXT, url TEXT, status TEXT, detail TEXT, at TEXT);
        """
    )
    return conn


def _snapshot(conn, fcode, as_of, sharpe, period=365, contract="v1"):
    conn.execute(
        "INSERT INTO fund_metric_snapshot(fcode,as_of,period_days,formula_contract,start_date,"
        "end_date,n_obs,years,annual_dec,sharpe,computed_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (fcode, as_of, period, contract, "2024-01-01", as_of, 250, 1.0, 4.0, sharpe, "2026-12-08T15:00:00+08:00"))


def _daily(conn, fcode, as_of, sharpe, period=365, contract="v1", undefined=0):
    conn.execute(
        "INSERT INTO fund_metric_daily(fcode,as_of,period_days,formula_contract,n_obs,years,"
        "annual_dec,sharpe,undefined,computed_at) VALUES(?,?,?,?,?,?,?,?,?,?)",
        (fcode, as_of, period, contract, 250, 1.0, 4.0, sharpe, undefined,
         "2026-12-08T15:00:00+08:00"))


def _latest(conn, fcode, end_date, sharpe, period=365, contract="v1"):
    conn.execute(
        "INSERT INTO fund_metric(fcode,period_days,formula_contract,end_date,n_obs,years,"
        "annual_dec,sharpe,computed_at) VALUES(?,?,?,?,?,?,?,?,?)",
        (fcode, period, contract, end_date, 250, 1.0, 4.0, sharpe, "2026-12-08T15:00:00+08:00"))


class PitResolveTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()

    def test_snapshot_wins_over_daily_and_latest(self):
        _snapshot(self.conn, "A", "2026-12-07", 9.0)
        _daily(self.conn, "A", "2026-12-07", 5.0)
        _latest(self.conn, "A", "2026-12-07", 1.0)
        metrics, meta = pit.resolve(self.conn, "2026-12-07", "v1")
        self.assertEqual(meta["source"], pit.SOURCE_SNAPSHOT)
        self.assertFalse(meta["degraded"])
        self.assertEqual(metrics["A"][365]["sharpe"], 9.0)

    def test_daily_used_when_no_snapshot(self):
        _daily(self.conn, "A", "2026-12-07", 5.0)
        _latest(self.conn, "A", "2026-12-07", 1.0)
        metrics, meta = pit.resolve(self.conn, "2026-12-07", "v1")
        self.assertEqual(meta["source"], pit.SOURCE_DAILY)
        self.assertEqual(metrics["A"][365]["sharpe"], 5.0)

    def test_undefined_daily_rows_are_skipped(self):
        _daily(self.conn, "A", "2026-12-07", 5.0, undefined=1)
        metrics, meta = pit.resolve(self.conn, "2026-12-07", "v1")
        self.assertEqual(meta["source"], pit.SOURCE_NONE)
        self.assertNotIn("A", metrics)

    def test_lookahead_rows_excluded_and_counted(self):
        _latest(self.conn, "A", "2026-12-04", 3.0)
        _latest(self.conn, "B", "2026-12-09", 7.0)
        metrics, meta = pit.resolve(self.conn, "2026-12-07", "v1")
        self.assertEqual(meta["source"], pit.SOURCE_RECOMPUTED)
        self.assertTrue(meta["degraded"])
        self.assertEqual(meta["lookahead_rows"], 1)
        self.assertEqual(meta["lookahead_codes"], 1)
        self.assertIn("A", metrics)
        self.assertNotIn("B", metrics)

    def test_snapshot_mode_refuses_recompute(self):
        _latest(self.conn, "A", "2026-12-04", 3.0)
        metrics, meta = pit.resolve(self.conn, "2026-12-07", "v1", mode="snapshot")
        self.assertEqual(metrics, {})
        self.assertEqual(meta["reason"], "no_snapshot")
        self.assertTrue(meta["degraded"])

    def test_invalid_mode_rejected(self):
        with self.assertRaises(ValueError):
            pit.resolve(self.conn, "2026-12-07", "v1", mode="whatever")

    def test_other_contract_ignored(self):
        _snapshot(self.conn, "A", "2026-12-07", 9.0, contract="v2")
        metrics, meta = pit.resolve(self.conn, "2026-12-07", "v1")
        self.assertEqual(metrics, {})
        self.assertEqual(meta["source"], pit.SOURCE_NONE)


class RawEvidenceTest(unittest.TestCase):
    def setUp(self):
        self.conn = _conn()
        self.tmp = Path(tempfile.mkdtemp())
        self.cfg = type("Cfg", (), {"raw_dir": self.tmp})()

    def _log(self, sha, business_ok=1, source_id="em_nav", key="A", at="2026-12-07T10:00:00+08:00"):
        self.conn.execute(
            "INSERT INTO fetch_log(run_id,source_id,key,url,started_at,duration_ms,http_status,"
            "business_ok,status,raw_sha256) VALUES('r',?,?,?,?,10,200,?,?,?)",
            (source_id, key, "http://x/" + key, at, business_ok,
             "ok" if business_ok else "provider_null", sha))
        self.conn.commit()

    def test_missing_blob_detected_and_recorded(self):
        self._log("a" * 64)
        out = raw_evidence.scan(self.conn, self.cfg)
        self.assertEqual(out["counts"][raw_evidence.STATE_MISSING], 1)
        rows = raw_evidence.gaps(self.conn)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["state"], "missing")
        self.assertEqual(rows[0]["source_id"], "em_nav")

    def test_external_file_counts_as_recoverable(self):
        sha = "b" * 64
        p = self.tmp / sha[:2] / (sha + ".gz")
        p.parent.mkdir(parents=True)
        p.write_bytes(b"gz")
        self._log(sha)
        out = raw_evidence.scan(self.conn, self.cfg)
        self.assertEqual(out["counts"][raw_evidence.STATE_EXTERNAL], 1)
        self.assertEqual(out["counts"][raw_evidence.STATE_MISSING], 0)

    def test_blob_present_is_not_a_gap(self):
        sha = "c" * 64
        self.conn.execute("INSERT INTO raw_object(sha256,bytes_gz,raw_size,url,fetched_at)"
                          " VALUES(?,?,?,?,?)", (sha, b"", 0, "http://x", "2026-12-07T10:00:00+08:00"))
        self._log(sha)
        out = raw_evidence.scan(self.conn, self.cfg)
        self.assertEqual(out["scanned"], 0)

    def test_business_failure_not_scanned(self):
        self._log("d" * 64, business_ok=0)
        out = raw_evidence.scan(self.conn, self.cfg)
        self.assertEqual(out["scanned"], 0)

    def test_refetch_creates_new_identity_and_keeps_old_marker(self):
        old = "e" * 64
        self._log(old)
        raw_evidence.scan(self.conn, self.cfg)

        class FakeFetcher:
            def __init__(self, cfg, conn, run_id):
                self.conn = conn

            def get(self, source_id, key=None, **kw):
                new_sha = "f" * 64
                self.conn.execute(
                    "INSERT INTO raw_object(sha256,bytes_gz,raw_size,url,fetched_at)"
                    " VALUES(?,?,?,?,?)", (new_sha, b"", 0, "http://x", "2026-12-08T15:00:00+08:00"))
                return type("R", (), {"business_ok": True, "raw_sha256": new_sha,
                                      "error": None, "status": "ok"})()

        import fundana.fetch.http as http_mod
        original = http_mod.Fetcher
        http_mod.Fetcher = FakeFetcher
        try:
            out = raw_evidence.refetch_missing(self.conn, self.cfg, "run-x")
        finally:
            http_mod.Fetcher = original
        self.assertEqual((out["attempted"], out["ok"], out["failed"]), (1, 1, 0))
        row = raw_evidence.gaps(self.conn)[0]
        self.assertEqual(row["sha256"], old)              # 旧身份不改写
        self.assertEqual(row["state"], "recovered")
        self.assertEqual(row["refetched_sha"], "f" * 64)  # 新身份单独记录
        log = self.conn.execute("SELECT * FROM raw_refetch_log").fetchall()
        self.assertEqual(len(log), 1)
        self.assertEqual(log[0]["original_sha"], old)
        self.assertEqual(log[0]["new_sha"], "f" * 64)

    def test_rescan_does_not_reset_recovered_state(self):
        old = "1" * 64
        self._log(old)
        raw_evidence.scan(self.conn, self.cfg)
        self.conn.execute("UPDATE raw_evidence_gap SET state='recovered' WHERE sha256=?", (old,))
        self.conn.commit()
        raw_evidence.scan(self.conn, self.cfg)
        row = raw_evidence.gaps(self.conn)[0]
        self.assertEqual(row["state"], "recovered")

    def test_stats(self):
        self._log("2" * 64)
        raw_evidence.scan(self.conn, self.cfg)
        st = raw_evidence.stats(self.conn)
        self.assertEqual(st["total"], 1)
        self.assertEqual(st["by_state"]["missing"], 1)


if __name__ == "__main__":
    unittest.main()

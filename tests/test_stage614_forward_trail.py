"""Stage 6.14 §8：前瞻观察 append-only 修订留痕（F-86）。

问题形态（生产已核实）：forward_observation 201,192 行 / 2,875 只，30d matured 22,903、
not_ready 27,395；行被原地 UPDATE，computed_at 每轮覆盖 —— 事后无法回答
「这条 matured 是什么时候、基于哪一版输入算出来的、有没有被重算过」。

本文件锁定 5 条规则：
1. 首次落库写一条 is_initial=1 的修订（prev_* 为 NULL），第一版结论同样可追溯；
2. 只有 status / total_return_pct / annual_dec / mdd_dec 真的变化才写修订，
   同值重算（含浮点末位噪声）不写；
3. 同一 observation 当天多次变更，same_day_revision_of 指向当天上一条；
4. revision_no 自增，且恒等于台账里该 observation 的条数；
5. 迁移可重复执行（版本表驱动），旧行（revision_no 0 / NULL、甚至没有该列）读取不炸。

测试只用内存 sqlite + 手工最小 schema，不依赖生产库；台账 DDL 直接从 0065 迁移文件里
抽 CREATE 语句执行，保证与真实迁移同构。
"""
from __future__ import annotations

import re
import sqlite3
import unittest
from datetime import date, timedelta
from pathlib import Path

from fundana import db, forward

MIGRATION = (Path(__file__).resolve().parents[1]
             / "fundana" / "migrations" / "0065_forward_revision.sql")

_CREATE_RE = re.compile(r"\bCREATE\s+(TABLE|INDEX)\b", re.IGNORECASE)


def _migration_statements(*, create_only: bool) -> list[str]:
    stmts = db.split_statements(MIGRATION.read_text(encoding="utf-8"))
    if create_only:
        return [s for s in stmts if _CREATE_RE.search(s)]
    return stmts


def _trail_ddl(conn) -> None:
    """只执行 0065 里的 CREATE 语句（表 + 索引），与真实迁移同构。"""
    for stmt in _migration_statements(create_only=True):
        conn.execute(stmt)


def _conn(*, with_revision_cols: bool = True, with_trail: bool = True) -> sqlite3.Connection:
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    extra = ("revision_no INTEGER DEFAULT 0, last_computed_at TEXT,") if with_revision_cols else ""
    conn.executescript(
        """
        CREATE TABLE forward_cohort(
            cohort_id TEXT PRIMARY KEY, run_id TEXT, publication_id TEXT,
            business_date TEXT, source TEXT, strategy_version TEXT, formula_contract TEXT,
            universe_count INTEGER, investable_count INTEGER, freeze_json TEXT,
            created_at TEXT NOT NULL, is_revision INTEGER NOT NULL DEFAULT 0, revision_of TEXT);
        CREATE TABLE forward_member(
            cohort_id TEXT NOT NULL, fcode TEXT NOT NULL, role TEXT NOT NULL,
            matched_to TEXT NOT NULL DEFAULT '', style_code TEXT, formal_score REAL,
            PRIMARY KEY (cohort_id, fcode, role, matched_to));
        CREATE TABLE fund_nav_daily(
            fcode TEXT, nav_date TEXT, unit_nav REAL, growth_pct REAL);
        CREATE TABLE forward_observation(
            cohort_id TEXT NOT NULL, fcode TEXT NOT NULL, horizon_days INTEGER NOT NULL,
            status TEXT NOT NULL, start_date TEXT, end_date TEXT, n_obs INTEGER,
            max_gap_days INTEGER, start_lag_days INTEGER, total_return_pct REAL,
            annual_dec REAL, mdd_dec REAL, reason_code TEXT, computed_at TEXT NOT NULL,
            """ + extra + """
            PRIMARY KEY (cohort_id, fcode, horizon_days));
        """
    )
    if with_trail:
        _trail_ddl(conn)
    conn.commit()
    return conn


def _not_ready(**over):
    payload = {"status": "not_ready", "start_date": "2026-11-11", "end_date": "2026-11-30",
               "n_obs": 20, "max_gap_days": 2, "start_lag_days": 1,
               "total_return_pct": None, "annual_dec": None, "mdd_dec": None,
               "reason_code": "insufficient_points_20<24"}
    payload.update(over)
    return payload


def _matured(total: float = 1.234, **over):
    payload = {"status": "matured", "start_date": "2026-11-11", "end_date": "2026-12-11",
               "n_obs": 30, "max_gap_days": 1, "start_lag_days": 1,
               "total_return_pct": total, "annual_dec": total / 100.0 * 12, "mdd_dec": 0.004,
               "reason_code": None}
    payload.update(over)
    return payload


OID = "c1|000001|30"


def _record(conn, new, *, prev=None, stamp="2026-12-11T07:50:00+08:00",
            reason="due_only_refresh", version="pub-1", publication_id="pub-1"):
    return forward.record_revision(conn, OID, prev=prev, new=new, inputs_version=version,
                                   reason=reason, publication_id=publication_id,
                                   computed_at=stamp)


def _revisions(conn):
    return [dict(r) for r in conn.execute(
        "SELECT * FROM forward_observation_revision ORDER BY revision_no")]


class InitialWriteTest(unittest.TestCase):
    def test_first_write_is_recorded_as_initial_revision(self):
        conn = _conn()
        res = _record(conn, _matured(), stamp="2026-12-11T07:50:00+08:00")
        conn.commit()
        self.assertTrue(res["recorded"])
        self.assertTrue(res["initial"])
        self.assertEqual(res["revision_no"], 1)

        row = conn.execute("SELECT * FROM forward_observation").fetchone()
        self.assertEqual(row["status"], "matured")
        self.assertEqual(row["revision_no"], 1)
        self.assertEqual(row["computed_at"], "2026-12-11T07:50:00+08:00")
        self.assertEqual(row["last_computed_at"], "2026-12-11T07:50:00+08:00")

        revs = _revisions(conn)
        self.assertEqual(len(revs), 1)
        rev = revs[0]
        self.assertEqual(rev["is_initial"], 1)
        self.assertIsNone(rev["prev_status"])
        self.assertEqual(rev["new_status"], "matured")
        self.assertIsNone(rev["prev_value"])
        self.assertIn('"total_return_pct"', rev["new_value"])
        self.assertAlmostEqual(rev["new_return_pct"], 1.234)
        self.assertIsNone(rev["prev_return_pct"])
        self.assertEqual(rev["inputs_version"], "pub-1")
        self.assertEqual(rev["publication_id"], "pub-1")
        self.assertEqual(rev["reason"], "due_only_refresh")
        self.assertEqual(rev["observation_id"], OID)
        self.assertEqual((rev["cohort_id"], rev["fcode"], rev["horizon_days"]),
                         ("c1", "000001", 30))
        self.assertIsNone(rev["same_day_revision_of"])


class StatusFlipTest(unittest.TestCase):
    def test_not_ready_to_matured_records_one_complete_revision(self):
        conn = _conn()
        _record(conn, _not_ready(), stamp="2026-12-10T07:50:00+08:00", reason="cohort_freeze")
        conn.commit()
        res = _record(conn, _matured(2.5), stamp="2026-12-11T07:50:00+08:00",
                      reason="due_only_refresh", version="pub-2", publication_id="pub-2")
        conn.commit()
        self.assertTrue(res["recorded"])
        self.assertFalse(res["initial"])
        self.assertEqual(res["revision_no"], 2)

        revs = _revisions(conn)
        self.assertEqual(len(revs), 2)
        flip = revs[1]
        self.assertEqual(flip["prev_status"], "not_ready")
        self.assertEqual(flip["new_status"], "matured")
        self.assertEqual(flip["is_initial"], 0)
        self.assertIsNone(flip["prev_return_pct"])
        self.assertAlmostEqual(flip["new_return_pct"], 2.5)
        self.assertEqual(flip["inputs_version"], "pub-2")
        self.assertEqual(flip["publication_id"], "pub-2")
        self.assertEqual(flip["reason"], "due_only_refresh")
        self.assertIn('"insufficient_points_20<24"', flip["prev_value"])
        self.assertIn('"matured"', flip["new_value"])

        row = conn.execute("SELECT * FROM forward_observation").fetchone()
        self.assertEqual(row["status"], "matured")
        self.assertEqual(row["revision_no"], 2)
        self.assertEqual(row["computed_at"], "2026-12-11T07:50:00+08:00")


class NoChangeTest(unittest.TestCase):
    def test_same_values_do_not_record_revision(self):
        conn = _conn()
        _record(conn, _matured(), stamp="2026-12-11T07:50:00+08:00")
        conn.commit()
        # 同值重算：数值完全一致，只是被重新算了一次（浮点末位噪声也必须视为同值）
        res = _record(conn, _matured(total=1.2340000000000002),
                      stamp="2026-12-11T21:30:00+08:00")
        conn.commit()
        self.assertFalse(res["recorded"])
        self.assertFalse(res["changed"])
        self.assertEqual(res["revision_no"], 1)
        self.assertEqual(len(_revisions(conn)), 1)

        row = conn.execute("SELECT * FROM forward_observation").fetchone()
        self.assertEqual(row["revision_no"], 1)
        # 值没变：computed_at（值产生的时刻）保持不动，last_computed_at 前进
        self.assertEqual(row["computed_at"], "2026-12-11T07:50:00+08:00")
        self.assertEqual(row["last_computed_at"], "2026-12-11T21:30:00+08:00")

    def test_evidence_drift_alone_is_not_a_revision(self):
        # 依据字段（n_obs / end_date / reason_code）会随净值到账每天变，结论没变就不算修订；
        # 否则 not_ready 行每天刷一条，留痕被噪声淹没。
        conn = _conn()
        _record(conn, _not_ready(), stamp="2026-12-10T07:50:00+08:00")
        conn.commit()
        res = _record(conn, _not_ready(n_obs=21, end_date="2026-12-01",
                                       reason_code="insufficient_points_21<24"),
                      stamp="2026-12-11T07:50:00+08:00")
        conn.commit()
        self.assertFalse(res["recorded"])
        self.assertEqual(len(_revisions(conn)), 1)
        row = conn.execute("SELECT * FROM forward_observation").fetchone()
        self.assertEqual(row["n_obs"], 21)          # 证据仍然更新
        self.assertEqual(row["revision_no"], 1)


class SameDayChainTest(unittest.TestCase):
    def test_same_day_changes_chain_and_next_day_resets(self):
        conn = _conn()
        _record(conn, _not_ready(), stamp="2026-12-11T07:50:00+08:00")
        _record(conn, _matured(1.0), stamp="2026-12-11T09:10:00+08:00")
        _record(conn, _matured(1.8), stamp="2026-12-11T21:30:00+08:00",
                reason="nav_backfill", version="pub-2")
        _record(conn, _matured(1.9), stamp="2026-12-12T07:50:00+08:00")
        conn.commit()
        revs = _revisions(conn)
        self.assertEqual(len(revs), 4)
        self.assertIsNone(revs[0]["same_day_revision_of"])
        self.assertEqual(revs[1]["same_day_revision_of"], revs[0]["revision_id"])
        self.assertEqual(revs[2]["same_day_revision_of"], revs[1]["revision_id"])
        self.assertIsNone(revs[3]["same_day_revision_of"], "跨天不是同日修订")
        self.assertEqual([r["revision_no"] for r in revs], [1, 2, 3, 4])
        self.assertEqual(revs[2]["reason"], "nav_backfill")
        self.assertEqual(revs[2]["inputs_version"], "pub-2")


class RevisionNoTest(unittest.TestCase):
    def test_revision_no_increments_and_equals_trail_count(self):
        conn = _conn()
        for i, total in enumerate((0.5, 1.0, 1.5, 2.0), start=1):
            res = _record(conn, _matured(total), stamp="2026-12-11T0%d:00:00+08:00" % i)
            conn.commit()
            self.assertEqual(res["revision_no"], i)
            row = conn.execute("SELECT revision_no FROM forward_observation").fetchone()
            self.assertEqual(row["revision_no"], i)
            n = conn.execute("SELECT COUNT(*) FROM forward_observation_revision"
                             " WHERE observation_id=?", (OID,)).fetchone()[0]
            self.assertEqual(n, i)


class LegacyRowTest(unittest.TestCase):
    def test_legacy_row_without_revision_columns_is_readable(self):
        # 迁移前的库：forward_observation 没有 revision_no / last_computed_at
        conn = _conn(with_revision_cols=False)
        conn.execute(
            "INSERT INTO forward_observation(cohort_id, fcode, horizon_days, status, n_obs,"
            " total_return_pct, computed_at) VALUES(?,?,?,?,?,?,?)",
            ("c1", "000001", 30, "not_ready", 20, None, "2026-12-01T07:50:00+08:00"))
        conn.commit()
        self.assertEqual(conn.execute(
            "SELECT status FROM forward_observation").fetchone()["status"], "not_ready")

        res = _record(conn, _matured(3.0), stamp="2026-12-11T07:50:00+08:00")
        conn.commit()
        self.assertTrue(res["recorded"])
        self.assertFalse(res["initial"], "旧行已存在，这次是变更而不是首写")
        row = conn.execute("SELECT * FROM forward_observation").fetchone()
        self.assertEqual(row["status"], "matured")
        self.assertNotIn("revision_no", row.keys())      # 没有该列就不写，不炸
        revs = _revisions(conn)
        self.assertEqual(len(revs), 1)
        self.assertEqual(revs[0]["prev_status"], "not_ready")
        self.assertEqual(revs[0]["new_status"], "matured")

    def test_null_or_zero_revision_no_is_treated_as_zero(self):
        conn = _conn()
        conn.execute(
            "INSERT INTO forward_observation(cohort_id, fcode, horizon_days, status, n_obs,"
            " total_return_pct, computed_at, revision_no, last_computed_at)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            ("c1", "000001", 30, "not_ready", 20, None, "2026-12-01T07:50:00+08:00", None, None))
        conn.commit()
        res = _record(conn, _matured(1.1), stamp="2026-12-11T07:50:00+08:00")
        conn.commit()
        self.assertEqual(res["revision_no"], 1)
        self.assertEqual(conn.execute(
            "SELECT revision_no FROM forward_observation").fetchone()[0], 1)


class MigrationTest(unittest.TestCase):
    def test_migration_is_applied_and_rerun_is_noop(self):
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        applied = db.migrate(conn)
        self.assertIn("0065_forward_revision.sql", applied)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(forward_observation)")}
        self.assertTrue({"revision_no", "last_computed_at"} <= cols)
        tables = {r[0] for r in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'")}
        self.assertIn("forward_observation_revision", tables)

        self.assertEqual(db.migrate(conn), [], "已应用的迁移不重跑")
        cols_again = {r[1] for r in conn.execute("PRAGMA table_info(forward_observation)")}
        self.assertEqual(cols, cols_again)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM forward_observation_revision").fetchone()[0], 0)
        conn.close()

    def test_create_statements_are_idempotent(self):
        # SQLite 没有 ADD COLUMN IF NOT EXISTS，列由版本表守着；表/索引本身可重复建。
        conn = sqlite3.connect(":memory:")
        conn.row_factory = sqlite3.Row
        db.migrate(conn)
        for _ in range(2):
            for stmt in _migration_statements(create_only=True):
                conn.execute(stmt)
        self.assertEqual(conn.execute(
            "SELECT COUNT(*) FROM forward_observation_revision").fetchone()[0], 0)
        conn.close()


class EvaluateTrailTest(unittest.TestCase):
    """端到端：evaluate(due_only=True) 也必须留痕，并带上真实 inputs_version / reason。"""

    def _seed(self, conn, today):
        biz = (date.fromisoformat(today) - timedelta(days=40)).isoformat()
        conn.execute(
            "INSERT INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
            " source, created_at) VALUES(?,?,?,?,?,?)",
            ("c1", "r1", "pub-9", biz, "live", "2026-11-01T07:40:00+08:00"))
        conn.execute("INSERT INTO forward_member(cohort_id, fcode, role) VALUES(?,?,?)",
                     ("c1", "000001", "formal"))
        b = date.fromisoformat(biz)
        conn.executemany(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, growth_pct)"
            " VALUES(?,?,?,?)",
            [("000001", (b + timedelta(days=i)).isoformat(), 1.0 + i * 0.001, 0.1)
             for i in range(1, 41)])
        conn.commit()

    def test_due_refresh_writes_trail_with_reason_and_version(self):
        today = db.today_cn()
        conn = _conn()
        self._seed(conn, today)
        out = forward.evaluate(conn, None, due_only=True, today=today,
                               inputs_version="pub-9", reason="due_only_refresh")
        self.assertEqual(out["matured"], 1)
        self.assertEqual(out["revisions"], 1)
        self.assertEqual(out["trail_missing"], 0)

        rev = _revisions(conn)[0]
        self.assertEqual(rev["reason"], "due_only_refresh")
        self.assertEqual(rev["inputs_version"], "pub-9")
        self.assertEqual(rev["publication_id"], "pub-9")
        self.assertEqual(rev["new_status"], "matured")
        self.assertEqual(rev["observation_id"], forward.observation_id("c1", "000001", 30))

        # 再跑一次：已 matured 的行被 due_only 跳过，不产生新修订
        again = forward.evaluate(conn, None, due_only=True, today=today,
                                 inputs_version="pub-9", reason="due_only_refresh")
        self.assertEqual(again["matured"], 0)
        self.assertEqual(again["revisions"], 0)
        self.assertEqual(len(_revisions(conn)), 1)


if __name__ == "__main__":
    unittest.main()

class SummaryRevisionExposureTest(unittest.TestCase):
    """§8：汇总必须暴露留痕规模与最近重算时间，否则前端把 matured 当定论。"""

    def _seed(self, conn, revision_no=2):
        conn.execute("INSERT INTO forward_cohort(cohort_id, run_id, publication_id, business_date,"
                     " source, strategy_version, formula_contract, universe_count, investable_count,"
                     " freeze_json, created_at, is_revision, revision_of)"
                     " VALUES ('c1','r1','pub-1','2026-10-30','live','v1','f1',10,5,NULL,"
                     " '2026-10-30T14:00:00+08:00',0,NULL)")
        conn.execute("INSERT INTO forward_member(cohort_id, fcode, role) VALUES ('c1','000001','formal')")
        conn.execute("INSERT INTO forward_observation(cohort_id, fcode, horizon_days, status,"
                     " start_date, end_date, n_obs, max_gap_days, start_lag_days, total_return_pct,"
                     " annual_dec, mdd_dec, reason_code, computed_at, revision_no, last_computed_at)"
                     " VALUES ('c1','000001',30,'matured','2026-11-01','2026-11-30',30,1,1,"
                     " 1.234,0.5,0.004,NULL,'2026-12-11T07:50:00+08:00',?,'2026-12-11T07:50:00+08:00')",
                     (revision_no,))
        conn.commit()

    def test_summary_exposes_revision_block(self):
        conn = _conn()
        self._seed(conn)
        _record(conn, _matured(), stamp="2026-12-11T07:50:00+08:00")
        conn.commit()
        out = forward.summary(conn)
        self.assertTrue(out["revisions"]["trail_available"])
        self.assertEqual(out["revisions"]["revision_rows"], 1)
        self.assertEqual(out["revisions"]["revised_observations"], 1)
        self.assertEqual(out["revisions"]["last_computed_at"], "2026-12-11T07:50:00+08:00")
        self.assertEqual(out["rows"][0]["revised_observations"], 1)

    def test_summary_without_trail_table_still_works(self):
        conn = _conn(with_trail=False)
        self._seed(conn, revision_no=0)
        out = forward.summary(conn)
        self.assertFalse(out["revisions"]["trail_available"])
        self.assertEqual(out["rows"][0]["revised_observations"], 0)

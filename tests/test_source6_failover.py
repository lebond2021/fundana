"""Stage 6 故障切换与证据语义测试（离线假源，不发真实请求）。

覆盖 m07338 §三.7 的七类故障，以及"不得把旧值/估值/同源当独立跨源"的硬规则。
"""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from fundana.source6 import parsers6
from fundana.source6.chain import (ControlledSkip, FailoverChain, RateLimited, Source,
                                   SourceDown, StaleData)
from fundana.source6.contracts import NavObservation
from fundana.source6.store import ShadowStore

AS_OF = "2026-12-08"
SHA = "a" * 64


def obs(code, date=AS_OF, nav=1.0, vendor="v", source_id="s", quality="ok",
        evidence="upstream_business_date", official=False):
    return NavObservation(vendor=vendor, source_id=source_id, code=code, nav_date=date,
                          observed_at="2026-12-09T08:00:00+08:00", raw_sha256=SHA,
                          nav_kind="unit_nav", unit_nav=nav, date_evidence=evidence,
                          is_official=official, quality=quality)


def src(name, behaviour, vendor=None, official=False, arbiter=False):
    def fetch(codes):
        if isinstance(behaviour, Exception):
            raise behaviour
        return behaviour(codes)
    return Source(source_id=name, vendor=vendor or name, fetch_many=fetch,
                  is_official=official, is_arbiter=arbiter)


class FailoverTest(unittest.TestCase):
    def test_primary_timeout_falls_back(self):
        chain = FailoverChain([src("em", SourceDown("timeout")),
                               src("tx", lambda cs: [obs(c, vendor="tencent") for c in cs])])
        res = chain.latest(["000001"], expected_date=AS_OF)
        self.assertEqual(res.used["000001"], "tx")
        self.assertEqual(res.errors[0]["kind"], "down")
        self.assertTrue(res.degraded)

    def test_primary_stale_date_not_used_as_latest(self):
        chain = FailoverChain([src("em", lambda cs: [obs(c, date="2026-12-04") for c in cs])])
        res = chain.latest(["000001"], expected_date=AS_OF)
        self.assertFalse(res.accepted)
        self.assertIn("000001", res.stale)
        self.assertEqual(res.skip_reason, "no_source_produced_fresh_nav")
        with self.assertRaises(ControlledSkip):
            chain.latest_strict(["000001"], expected_date=AS_OF)

    def test_primary_missing_codes_filled_by_backup(self):
        chain = FailoverChain([
            src("em", lambda cs: [obs(c) for c in cs if c != "000002"]),
            src("tx", lambda cs: [obs(c, nav=2.0, vendor="tencent") for c in cs]),
        ])
        res = chain.latest(["000001", "000002"], expected_date=AS_OF)
        self.assertEqual(res.used, {"000001": "em", "000002": "tx"})
        self.assertEqual(res.missing, [])
        self.assertTrue(res.degraded)   # 主源缺只 → 降级但可用

    def test_rate_limited_source_switches(self):
        chain = FailoverChain([src("em", RateLimited("429")),
                               src("dj", lambda cs: [obs(c, vendor="danjuan") for c in cs])])
        res = chain.latest(["000001"], expected_date=AS_OF)
        self.assertEqual(res.used["000001"], "dj")
        self.assertEqual(res.errors[0]["kind"], "rate_limited")

    def test_partial_success_recorded_as_missing(self):
        chain = FailoverChain([src("em", lambda cs: [obs(cs[0])])])
        res = chain.latest(["000001", "000002"], expected_date=AS_OF)
        self.assertEqual(res.missing, ["000002"])
        self.assertTrue(res.degraded)

    def test_all_sources_down_is_controlled_skip(self):
        chain = FailoverChain([src("em", SourceDown("x")), src("tx", RateLimited("429"))])
        res = chain.latest(["000001"], expected_date=AS_OF)
        self.assertFalse(res.ok)
        self.assertEqual(res.skip_reason, "no_source_produced_fresh_nav")
        with self.assertRaises(ControlledSkip):
            chain.latest_strict(["000001"], expected_date=AS_OF)

    def test_unexpected_error_does_not_break_chain(self):
        chain = FailoverChain([src("em", ValueError("boom")),
                               src("tx", lambda cs: [obs(c, vendor="tencent") for c in cs])])
        res = chain.latest(["000001"], expected_date=AS_OF)
        self.assertEqual(res.errors[0]["kind"], "unexpected")
        self.assertTrue(res.ok)

    def test_not_comparable_observation_rejected(self):
        chain = FailoverChain([src("em", lambda cs: [
            obs(c, quality="not_comparable", evidence="none") for c in cs])])
        res = chain.latest(["000001"], expected_date=AS_OF)
        self.assertFalse(res.accepted)
        self.assertEqual(res.errors[0]["kind"], "not_comparable")

    def test_conflict_without_arbiter_unresolved(self):
        chain = FailoverChain([
            src("em", lambda cs: [obs(c, nav=1.0) for c in cs]),
            src("tx", lambda cs: [obs(c, nav=1.5, vendor="tencent") for c in cs]),
        ])
        res = chain.latest(["000001"], expected_date=AS_OF, cross_check=["000001"])
        self.assertEqual(len(res.conflicts), 1)
        self.assertEqual(res.conflicts[0]["verdict"], "unresolved")

    def test_conflict_arbitrated_by_official_source(self):
        chain = FailoverChain(
            [src("em", lambda cs: [obs(c, nav=1.0, vendor="em") for c in cs]),
             src("tx", lambda cs: [obs(c, nav=1.5, vendor="tencent") for c in cs])],
            arbiter=src("eid", lambda cs: [obs(c, nav=1.0, vendor="eid", official=True,
                                               evidence="official_business_date") for c in cs],
                        official=True, arbiter=True))
        res = chain.latest(["000001"], expected_date=AS_OF, cross_check=["000001"])
        self.assertEqual(res.conflicts[0]["verdict"], "arbiter_confirms_em")

    def test_arbiter_disagreeing_with_both(self):
        chain = FailoverChain(
            [src("em", lambda cs: [obs(c, nav=1.0) for c in cs]),
             src("tx", lambda cs: [obs(c, nav=1.5, vendor="tencent") for c in cs])],
            arbiter=src("eid", lambda cs: [obs(c, nav=9.9, vendor="eid", official=True)
                                           for c in cs],
                        official=True, arbiter=True))
        res = chain.latest(["000001"], expected_date=AS_OF, cross_check=["000001"])
        self.assertEqual(res.conflicts[0]["verdict"], "arbiter_differs_from_both")


class CompareSemanticsTest(unittest.TestCase):
    """不同日期同值不得算同日一致；同源不得冒充独立跨源。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = ShadowStore(str(Path(self.tmp.name) / "s.db"))

    def tearDown(self):
        self.store.close()
        self.tmp.cleanup()

    def test_same_value_different_date_is_date_mismatch(self):
        verdict = self.store.put_compare(
            "b1", "000001",
            {"nav_date": "2026-12-08", "unit_nav": 1.0},
            {"nav_date": "2026-12-04", "unit_nav": 1.0, "vendor": "tencent"})
        self.assertEqual(verdict, "date_mismatch")

    def test_same_day_equal_value_matches(self):
        verdict = self.store.put_compare(
            "b1", "000001",
            {"nav_date": AS_OF, "unit_nav": 1.0},
            {"nav_date": AS_OF, "unit_nav": 1.0, "vendor": "tencent"})
        self.assertEqual(verdict, "same_day_match")

    def test_same_day_diff_over_tolerance_is_mismatch(self):
        verdict = self.store.put_compare(
            "b1", "000001",
            {"nav_date": AS_OF, "unit_nav": 1.0},
            {"nav_date": AS_OF, "unit_nav": 1.01, "vendor": "tencent"})
        self.assertEqual(verdict, "same_day_mismatch")

    def test_shadow_only_when_canonical_missing(self):
        verdict = self.store.put_compare("b1", "000001", None,
                                         {"nav_date": AS_OF, "unit_nav": 1.0, "vendor": "danjuan"})
        self.assertEqual(verdict, "shadow_only")

    def test_observation_upsert_is_atomic_per_response(self):
        """同一响应里的日期/数值/证据必须整体写入，不能只更新一半（F-24）。"""
        self.store.put_obs(obs("000001", date="2026-12-08", nav=1.0))
        self.store.put_obs(obs("000001", date="2026-12-04", nav=0.9))
        rows = self.store.conn.execute(
            "SELECT nav_date, unit_nav, raw_sha256 FROM nav_obs WHERE code='000001'").fetchall()
        self.assertEqual(len(rows), 2)   # 不同日期是两行，不是覆盖
        self.store.put_obs(obs("000001", date="2026-12-08", nav=1.0, quality="suspect_date"))
        row = self.store.conn.execute(
            "SELECT quality, nav_date, unit_nav FROM nav_obs WHERE code='000001' AND nav_date=?",
            (AS_OF,)).fetchone()
        self.assertEqual(row[0], "suspect_date")
        self.assertEqual(row[2], 1.0)


if __name__ == "__main__":
    unittest.main()

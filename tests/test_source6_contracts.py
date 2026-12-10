"""Stage 6.1 契约/影子层测试：观测不可变身份、估值隔离、抽样预算、DJ 分页。"""
from __future__ import annotations

import os
import tempfile
import unittest

from fundana.source6.chain import FailoverChain, Source, approved_tolerance
from fundana.source6.contracts import ContractError, NavObservation, sha256_hex
from fundana.source6.dj import fetch_paged, merge_dj_items
from fundana.source6.obslog import ObsLog, obs_identity
from fundana.source6.sampling import (EidBudget, arbiter_batch_id, plan_sampling,
                                      rotation_slice, sample_batch_id, stratified_sample)
from fundana.source6.store import ShadowStore


def _obs(**kw):
    base = dict(vendor="tencent", source_id="tx_jj", code="000003",
                nav_date="2026-12-08", observed_at="2026-12-09T09:00:00+08:00",
                raw_sha256=sha256_hex(b"body"), unit_nav=0.916, acc_nav=1.126)
    base.update(kw)
    return NavObservation(**base)


class ValueKindTest(unittest.TestCase):
    def test_intraday_estimate_allowed_but_flagged(self):
        obs = _obs(value_kind="intraday_estimate", is_official=True)
        self.assertEqual(obs.value_kind, "intraday_estimate")

    def test_unknown_value_kind_rejected(self):
        with self.assertRaises(ContractError):
            _obs(value_kind="estimate")

    def test_nan_and_infinity_rejected(self):
        for bad in (float("nan"), float("inf")):
            with self.assertRaises(ContractError):
                _obs(unit_nav=bad)

    def test_chain_refuses_intraday_estimate(self):
        def fetch(codes):
            return [_obs(value_kind="intraday_estimate")]
        chain = FailoverChain([Source("eid_fund", "csrc", fetch, is_official=True)])
        res = chain.latest(["000003"], expected_date="2026-12-08")
        self.assertFalse(res.ok)
        self.assertTrue(any(e["kind"] == "not_official_nav" for e in res.errors))

    def test_chain_accepts_official_nav(self):
        chain = FailoverChain([Source("tx_jj", "tencent", lambda c: [_obs()])])
        res = chain.latest(["000003"], expected_date="2026-12-08")
        self.assertTrue(res.ok)
        self.assertEqual(res.accepted["000003"].nav_date, "2026-12-08")


class ApprovedToleranceTest(unittest.TestCase):
    def test_reuses_production_strict_tolerance(self):
        from fundana.validate.cross import DEFAULT_NAV_ABS_STRICT
        self.assertAlmostEqual(approved_tolerance(), DEFAULT_NAV_ABS_STRICT)

    def test_config_override(self):
        cfg = {"field_policy": {"tolerances": {"nav_abs_strict": 0.002}}}
        self.assertAlmostEqual(approved_tolerance(cfg), 0.002)


class ObsLogTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="obslog-")
        self.path = os.path.join(self.tmp, "shadow.db")
        self.store = ShadowStore(self.path)
        self.log = ObsLog(self.store.conn)

    def tearDown(self):
        self.store.close()

    def test_same_content_same_identity(self):
        a = self.log.append(_obs())
        b = self.log.append(_obs())
        self.assertEqual(a["obs_id"], b["obs_id"])
        self.assertTrue(a["inserted"])
        self.assertFalse(b["inserted"])
        self.assertEqual(self.log.versions("tx_jj", "000003", "2026-12-08"), 1)

    def test_revision_is_new_row_not_overwrite(self):
        first = self.log.append(_obs())
        second = self.log.append(_obs(unit_nav=0.917, raw_sha256=sha256_hex(b"body2")))
        self.assertNotEqual(first["obs_id"], second["obs_id"])
        self.assertEqual(second["revision_of"], first["obs_id"])
        self.assertEqual(self.log.versions("tx_jj", "000003", "2026-12-08"), 2)
        self.assertEqual(self.log.latest("tx_jj", "000003")["unit_nav"], "0.917")

    def test_different_source_same_vendor_kept_apart(self):
        self.log.append(_obs(source_id="tx_jj"))
        self.log.append(_obs(source_id="tx_year_all", unit_nav=0.916, raw_sha256=sha256_hex(b"y")))
        rows = self.log.latest_by_vendor("tencent", "000003")
        self.assertEqual(sorted(r["source_id"] for r in rows), ["tx_jj", "tx_year_all"])

    def test_fetch_events_are_independent_of_raw_dedup(self):
        body = b"same-bytes"
        sha = sha256_hex(body)
        self.store.put_raw(sha, source_id="tx_jj", vendor="tencent", code="000003",
                           url="u", body=body, fetched_at="2026-12-09T09:00:00+08:00",
                           path="/tmp/x")
        self.store.put_raw(sha, source_id="tx_jj", vendor="tencent", code="000003",
                           url="u", body=body, fetched_at="2026-12-09T09:01:00+08:00",
                           path="/tmp/x")
        self.log.record_fetch(source_id="tx_jj", code="000003", url="u", raw_sha256=sha)
        self.log.record_fetch(source_id="tx_jj", code="000003", url="u", raw_sha256=sha)
        n_raw = self.store.conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0]
        n_ev = self.store.conn.execute("SELECT COUNT(*) FROM fetch_event").fetchone()[0]
        self.assertEqual(n_raw, 1)
        self.assertEqual(n_ev, 2)

    def test_decimal_compare(self):
        self.log.append(_obs(unit_nav=0.916))
        self.assertEqual(self.log.compare_dec("tx_jj", "000003", "2026-12-08", 0.916),
                         "same_day_match")
        self.assertEqual(self.log.compare_dec("tx_jj", "000003", "2026-12-08", 0.92),
                         "same_day_mismatch")
        self.assertEqual(self.log.compare_dec("tx_jj", "000003", "2026-12-07", 0.916),
                         "no_obs")
        self.assertEqual(self.log.compare_dec("tx_jj", "000003", "2026-12-08", "nan"),
                         "invalid")

    def test_identity_is_stable_across_instances(self):
        obs = _obs()
        self.assertEqual(obs_identity(obs), obs_identity(_obs()))


class SamplingTest(unittest.TestCase):
    def _items(self, spec):
        out = []
        for stratum, n in spec.items():
            for i in range(n):
                out.append(type("It", (), {"code": "%s%03d" % (stratum[0], i),
                                           "stratum": stratum})())
        return out

    def test_first_pass_covers_every_stratum(self):
        items = self._items({"daily": 10, "weekly": 3, "never": 2})
        picked = stratified_sample(items, 3, key=lambda it: it.stratum, seed="s")
        self.assertEqual(sorted(p.stratum for p in picked), ["daily", "never", "weekly"])

    def test_deterministic_and_order_independent(self):
        items = self._items({"a": 5, "b": 5})
        one = [p.code for p in stratified_sample(items, 6, key=lambda it: it.stratum, seed="z")]
        two = [p.code for p in stratified_sample(list(reversed(items)), 6,
                                                 key=lambda it: it.stratum, seed="z")]
        self.assertEqual(one, two)

    def test_rotation_covers_all_codes(self):
        codes = ["%06d" % i for i in range(200)]
        seen = set()
        rounds = 0
        for r in range(10):
            got = rotation_slice(codes, 20, round_index=r, seed="eid")
            rounds += 1
            seen.update(got)
            if len(seen) == 200:
                break
        self.assertEqual(len(seen), 200)
        self.assertEqual(rounds, 10)

    def test_budget_enforces_interval_and_cap(self):
        now = [100.0]
        slept = []

        def clock():
            return now[0]

        def sleeper(sec):
            slept.append(sec)
            now[0] += sec

        b = EidBudget(min_interval_s=6.0, per_round=2, clock=clock, sleeper=sleeper)
        self.assertEqual(b.spend(), 0.0)
        self.assertAlmostEqual(b.spend(), 6.0)
        self.assertEqual(slept, [6.0])
        with self.assertRaises(RuntimeError):
            b.spend()
        b.reset_round()
        self.assertEqual(b.spend(), 6.0)

    def test_plan_sampling_reports_rounds(self):
        items = self._items({"daily": 180, "weekly": 30})
        plan = plan_sampling(items, target=200, per_round=20, seed="x", round_index=1)
        self.assertEqual(plan["universe_size"], 200)
        self.assertEqual(len(plan["picked"]), 20)
        self.assertEqual(plan["rounds_needed"], 10)
        self.assertEqual(plan["est_seconds"], 120.0)

    def test_batch_identities_differ(self):
        self.assertNotEqual(arbiter_batch_id("r1"), sample_batch_id("r1"))


class DjPagingTest(unittest.TestCase):
    def test_merge_dedupes_and_counts_revisions(self):
        pages = [[{"date": "2026-12-07", "nav": 0.9}, {"date": "2026-12-08", "nav": 0.91}],
                 [{"date": "2026-12-08", "nav": 0.92}, {"date": "2026-12-06", "nav": 0.88}]]
        items, rev = merge_dj_items(pages)
        self.assertEqual([i["date"] for i in items],
                         ["2026-12-06", "2026-12-07", "2026-12-08"])
        self.assertEqual(items[-1]["nav"], 0.92)
        self.assertEqual(rev, 1)

    def test_stops_on_repeated_page(self):
        page = [{"date": "2026-12-08", "nav": 0.91}]
        calls = []

        def fetch(code, page_no, size):
            calls.append(page_no)
            return {"items": page, "total_items": 100}

        items, meta = fetch_paged(fetch, "000003", page_size=1)
        self.assertEqual(meta.stop_reason, "repeated_page")
        self.assertEqual(meta.repeated_pages, 1)
        self.assertEqual(len(items), 1)
        self.assertEqual(calls, [1, 2])

    def test_stops_on_empty_and_total(self):
        def empty(code, p, s):
            return {"items": [], "total_items": 0}
        items, meta = fetch_paged(empty, "000003")
        self.assertEqual(meta.stop_reason, "empty_page")
        self.assertEqual(items, [])

        def full(code, p, s):
            return {"items": [{"date": "2026-12-%02d" % p, "nav": 1.0}], "total_items": 1}
        items, meta = fetch_paged(full, "000003")
        self.assertEqual(meta.stop_reason, "reached_total")
        self.assertEqual(meta.rows, 1)

    def test_max_pages_budget(self):
        counter = [0]

        def fetch(code, p, s):
            counter[0] += 1
            return {"items": [{"date": "2026-11-%02d" % (p + 10), "nav": 1.0}],
                    "total_items": 999}

        items, meta = fetch_paged(fetch, "000003", max_pages=3)
        self.assertEqual(meta.stop_reason, "max_pages")
        self.assertEqual(meta.pages, 3)

    def test_error_page_recorded(self):
        def boom(code, p, s):
            raise RuntimeError("timeout")

        items, meta = fetch_paged(boom, "000003")
        self.assertEqual(meta.stop_reason, "error")
        self.assertEqual(len(meta.errors), 1)


if __name__ == "__main__":
    unittest.main()

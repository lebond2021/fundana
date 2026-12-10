"""Stage 6 隔离层测试：契约、解析、影子库、故障切换、与生产隔离。"""
from __future__ import annotations

import io
import json
import os
import pathlib
import tempfile
import unittest

from fundana.source6 import chain as chain_mod
from fundana.source6 import parsers6
from fundana.source6.chain import (ControlledSkip, FailoverChain, RateLimited, Source,
                                   SourceDown)
from fundana.source6.contracts import (ContractError, NavObservation, norm_date,
                                       sha256_hex)
from fundana.source6.store import ShadowStore

ROOT = pathlib.Path(__file__).resolve().parents[1]
AT = "2026-12-09T09:00:00+08:00"


def obs(code="000003", vendor="tencent", nav_date="2026-12-08", unit=0.916, **kw):
    body = ("%s|%s|%s" % (code, nav_date, unit)).encode()
    return NavObservation(vendor=vendor, source_id=kw.pop("source_id", vendor),
                          code=code, nav_date=nav_date, observed_at=kw.pop("observed_at", AT),
                          raw_sha256=kw.pop("raw_sha256", sha256_hex(body)),
                          unit_nav=unit, upstream_date=kw.pop("upstream_date", nav_date),
                          **kw)


class ContractTest(unittest.TestCase):
    def test_norm_date_variants(self):
        for raw in ("20261208", "2026-12-08", "2026/12/08", "2026.12.08"):
            self.assertEqual(norm_date(raw), "2026-12-08")
        self.assertIsNone(norm_date("20261332"))
        self.assertIsNone(norm_date(""))

    def test_bad_code_rejected(self):
        with self.assertRaises(ContractError):
            obs(code="12345")
        with self.assertRaises(ContractError):
            obs(code="abcdef")

    def test_bad_nav_date_rejected(self):
        with self.assertRaises(ContractError):
            obs(nav_date="2026-13-01")

    def test_unit_nav_must_be_positive(self):
        with self.assertRaises(ContractError):
            obs(unit=0.0)
        with self.assertRaises(ContractError):
            obs(unit=None)

    def test_money_market_needs_gain_per(self):
        body = b"mm"
        with self.assertRaises(ContractError):
            NavObservation(vendor="csrc", source_id="eid_fund", code="000198",
                           nav_date="2026-12-08", observed_at=AT,
                           raw_sha256=sha256_hex(body), nav_kind="money_market")
        o = NavObservation(vendor="csrc", source_id="eid_fund", code="000198",
                           nav_date="2026-12-08", observed_at=AT,
                           raw_sha256=sha256_hex(body), nav_kind="money_market",
                           gain_per=0.4321)
        self.assertAlmostEqual(o.value, 0.4321)

    def test_upstream_date_mismatch_needs_quality_tag(self):
        with self.assertRaises(ContractError):
            obs(upstream_date="2026-12-07")
        o = obs(upstream_date="2026-12-07", quality="suspect_date")
        self.assertEqual(o.upstream_date, "2026-12-07")

    def test_sha_required(self):
        with self.assertRaises(ContractError):
            NavObservation(vendor="x", source_id="x", code="000003",
                           nav_date="2026-12-08", observed_at=AT, raw_sha256="abc",
                           unit_nav=1.0)


class ParserTest(unittest.TestCase):
    def test_tx_jj_gbk_body(self):
        line = 'v_jj000003="000003~中海可转债债券A~0.0000~0.0000~~0.9160~1.1260~0.8811~2026-12-08~";'
        got = parsers6.parse_tx_jj(line.encode("gb18030"))
        self.assertEqual(len(got), 1)
        o = got[0]
        self.assertEqual((o.code, o.nav_date, o.unit_nav, o.acc_nav, o.growth_pct),
                         ("000003", "2026-12-08", 0.916, 1.126, 0.8811))
        self.assertEqual(o.vendor, "tencent")
        self.assertEqual(o.date_evidence, "upstream_business_date")

    def test_tx_jj_batch_and_filter(self):
        body = ("v_jj000003=\"000003~A~0~0~~0.9160~1.1260~0.88~2026-12-08~\";\n"
                "v_jj000005=\"000005~B~0~0~~1.0284~1.5683~0.04~2026-12-08~\";").encode("gb18030")
        self.assertEqual(len(parsers6.parse_tx_jj(body)), 2)
        only = parsers6.parse_tx_jj(body, code="000005")
        self.assertEqual([o.code for o in only], ["000005"])

    def test_tx_jj_garbage_raises(self):
        with self.assertRaises(parsers6.ParseError):
            parsers6.parse_tx_jj(b"v_pv_none_match=1;")

    def test_tx_year_all(self):
        payload = {"code": "jj000003",
                   "data": [["20261207", "0.9080", "1.1180"], ["20261208", "0.9160", "1.1260"]],
                   "name": "中海可转债债券A"}
        body = ("fundNavAllYearData=" + json.dumps(payload, ensure_ascii=False) + ";").encode()
        got = parsers6.parse_tx_year_all(body, code="000003")
        self.assertEqual([o.nav_date for o in got], ["2026-12-07", "2026-12-08"])
        self.assertEqual(got[-1].unit_nav, 0.916)

    def test_tx_year_all_empty(self):
        with self.assertRaises(parsers6.ParseError):
            parsers6.parse_tx_year_all(b'fundNavAllYearData={"code":"jj000003","data":[]};',
                                       code="000003")

    def test_dj_history(self):
        payload = {"data": {"items": [
            {"date": "2026-12-08", "nav": "0.9160", "percentage": "0.88", "value": "0.9160"},
            {"date": "2026-12-07", "nav": "0.9080", "percentage": "-0.11", "value": "0.9080"},
        ]}}
        got = parsers6.parse_dj_history(json.dumps(payload).encode(), code="000003")
        self.assertEqual([o.nav_date for o in got], ["2026-12-07", "2026-12-08"])
        self.assertEqual(got[-1].date_evidence, "third_party_business_date")

    def test_eid_pairs_skip_blank_rows(self):
        payload = {"aaData": [
            {"code": "000003", "valuationDate": "2026-12-08", "shortName": "中海可转债债券"},
            {"code": "000003", "valuationDate": "2026-12-08", "shortName": "中海可转债债券A",
             "shareNetValue": "0.916", "totalNetValue": "1.126"},
            {"code": "000003", "valuationDate": "2026-12-07", "shortName": "中海可转债债券A",
             "shareNetValue": "0.908", "totalNetValue": "1.118"},
        ]}
        got = parsers6.parse_eid_page(json.dumps(payload).encode(), code="000003")
        self.assertEqual([o.nav_date for o in got], ["2026-12-07", "2026-12-08"])
        self.assertTrue(all(o.is_official for o in got))
        self.assertEqual(got[-1].date_evidence, "official_business_date")

    def test_eid_money_market(self):
        payload = {"aaData": [{"code": "000198", "valuationDate": "2026-12-08",
                               "gainPer": "0.4321"}]}
        got = parsers6.parse_eid_page(json.dumps(payload).encode(), code="000198")
        self.assertEqual(got[0].nav_kind, "money_market")
        self.assertAlmostEqual(got[0].gain_per, 0.4321)

    def test_eid_empty_window(self):
        with self.assertRaises(parsers6.ParseError):
            parsers6.parse_eid_page(b'{"aaData": []}', code="999999")


class StoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = ShadowStore(os.path.join(self.tmp, "shadow.db"))
        self.store.begin_run("r1", "test")

    def tearDown(self):
        self.store.close()

    def test_put_obs_replaces_whole_row(self):
        self.store.put_obs(obs(nav_date="2026-12-08", unit=0.916))
        self.store.put_obs(obs(nav_date="2026-12-08", unit=0.917,
                               raw_sha256=sha256_hex(b"second")))
        rows = self.store.obs_for("tencent", "000003")
        self.assertEqual(len(rows), 1)
        self.assertAlmostEqual(rows[0]["unit_nav"], 0.917)
        self.assertEqual(rows[0]["raw_sha256"], sha256_hex(b"second"))
        self.assertEqual(rows[0]["nav_date"], "2026-12-08")

    def test_put_obs_new_date_creates_new_row(self):
        self.store.put_obs(obs(nav_date="2026-12-07", unit=0.908))
        self.store.put_obs(obs(nav_date="2026-12-08", unit=0.916))
        self.assertEqual(len(self.store.obs_for("tencent", "000003")), 2)

    def test_compare_verdicts(self):
        canon = {"nav_date": "2026-12-08", "unit_nav": 0.916}
        self.assertEqual(self.store.put_compare("b", "000003", canon,
                                                {"vendor": "tencent", **canon}),
                         "same_day_match")
        self.assertEqual(self.store.put_compare("b", "000004", canon,
                                                {"vendor": "tencent", "nav_date": "2026-12-08",
                                                 "unit_nav": 0.917}),
                         "same_day_mismatch")
        self.assertEqual(self.store.put_compare("b", "000005", canon,
                                                {"vendor": "tencent", "nav_date": "2026-12-07",
                                                 "unit_nav": 0.916}),
                         "date_mismatch")
        self.assertEqual(self.store.put_compare("b", "000006", None,
                                                {"vendor": "tencent", **canon}), "shadow_only")
        self.assertEqual(self.store.put_compare("b", "000007", canon, None), "shadow_missing")
        self.assertEqual(self.store.put_compare("b", "000008", None, None), "missing_both")

    def test_conflict_row(self):
        a = {"vendor": "tencent", "value": 0.916, "raw_sha256": "a" * 64}
        b = {"vendor": "danjuan", "value": 0.917, "raw_sha256": "b" * 64}
        self.store.put_conflict("b", "000003", "2026-12-08", a, b, None, "unresolved")
        rows = [dict(r) for r in self.store.conn.execute("SELECT * FROM conflict")]
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["verdict"], "unresolved")


class ChainTest(unittest.TestCase):
    def _src(self, sid, vendor, mapping, **kw):
        def fetch(codes):
            out = []
            for c in codes:
                v = mapping.get(c)
                if v is None:
                    continue
                if isinstance(v, Exception):
                    raise v
                out.append(obs(code=c, vendor=vendor, source_id=sid, nav_date=v[0], unit=v[1]))
            if isinstance(mapping.get("__raise__"), Exception):
                raise mapping["__raise__"]
            return out
        return Source(source_id=sid, vendor=vendor, fetch_many=fetch, **kw)

    def test_cross_check_codes_hit_every_source(self):
        calls = []
        def mk(sid, vendor, value):
            def fetch(codes):
                calls.append((sid, list(codes)))
                return [obs(code="000003", vendor=vendor, source_id=sid,
                            nav_date="2026-12-08", unit=value)] if "000003" in codes else []
            return Source(source_id=sid, vendor=vendor, fetch_many=fetch)
        res = FailoverChain([mk("tx_jj", "tencent", 0.916),
                             mk("dj_nav", "danjuan", 0.916)]).latest(
            ["000003"], expected_date="2026-12-08", cross_check=["000003"])
        self.assertEqual([c[0] for c in calls], ["tx_jj", "dj_nav"])
        self.assertEqual(res.conflicts, [])

    def test_primary_success(self):
        primary = self._src("tx_jj", "tencent", {"000003": ("2026-12-08", 0.916)})
        res = FailoverChain([primary]).latest(["000003"], expected_date="2026-12-08")
        self.assertTrue(res.ok)
        self.assertEqual(res.used["000003"], "tx_jj")
        self.assertFalse(res.degraded)

    def test_primary_down_falls_back(self):
        bad = self._src("tx_jj", "tencent", {"__raise__": SourceDown("conn reset")})
        good = self._src("dj_nav", "danjuan", {"000003": ("2026-12-08", 0.916)})
        res = FailoverChain([bad, good]).latest(["000003"], expected_date="2026-12-08")
        self.assertTrue(res.ok)
        self.assertEqual(res.used["000003"], "dj_nav")
        self.assertTrue(res.degraded)
        self.assertEqual(res.errors[0]["kind"], "down")

    def test_stale_primary_is_not_used_as_latest(self):
        stale = self._src("tx_jj", "tencent", {"000003": ("2026-12-05", 0.90)})
        good = self._src("dj_nav", "danjuan", {"000003": ("2026-12-08", 0.916)})
        res = FailoverChain([stale, good]).latest(["000003"], expected_date="2026-12-08")
        self.assertEqual(res.used["000003"], "dj_nav")
        self.assertIn("000003", res.stale)
        self.assertEqual(res.stale["000003"].nav_date, "2026-12-05")

    def test_all_stale_means_skip(self):
        stale = self._src("tx_jj", "tencent", {"000003": ("2026-12-05", 0.90)})
        res = FailoverChain([stale]).latest(["000003"], expected_date="2026-12-08")
        self.assertFalse(res.ok)
        self.assertEqual(res.skip_reason, "no_source_produced_fresh_nav")
        with self.assertRaises(ControlledSkip):
            FailoverChain([stale]).latest_strict(["000003"], expected_date="2026-12-08")

    def test_rate_limited_moves_on(self):
        limited = self._src("tx_jj", "tencent", {"__raise__": RateLimited("429")})
        good = self._src("dj_nav", "danjuan", {"000003": ("2026-12-08", 0.916)})
        res = FailoverChain([limited, good]).latest(["000003"], expected_date="2026-12-08")
        self.assertTrue(res.ok)
        self.assertEqual(res.errors[0]["kind"], "rate_limited")

    def test_partial_success_records_missing(self):
        primary = self._src("tx_jj", "tencent", {"000003": ("2026-12-08", 0.916)})
        res = FailoverChain([primary]).latest(["000003", "000005"], expected_date="2026-12-08")
        self.assertTrue(res.ok)
        self.assertEqual(res.missing, ["000005"])
        self.assertTrue(res.degraded)

    def test_conflict_escalates_to_arbiter(self):
        a = self._src("tx_jj", "tencent", {"000003": ("2026-12-08", 0.916)})
        b = self._src("dj_nav", "danjuan", {"000003": ("2026-12-08", 0.917)})
        arb = self._src("eid_fund", "csrc", {"000003": ("2026-12-08", 0.916)}, is_official=True,
                        is_arbiter=True)
        res = FailoverChain([a, b], arbiter=arb).latest(
            ["000003"], expected_date="2026-12-08", cross_check=["000003"])
        self.assertEqual(len(res.conflicts), 1)
        self.assertEqual(res.conflicts[0]["verdict"], "arbiter_confirms_tencent")
        self.assertEqual(res.conflicts[0]["arbiter"]["vendor"], "csrc")

    def test_conflict_without_arbiter_is_unresolved(self):
        a = self._src("tx_jj", "tencent", {"000003": ("2026-12-08", 0.916)})
        b = self._src("dj_nav", "danjuan", {"000003": ("2026-12-08", 0.917)})
        res = FailoverChain([a, b]).latest(["000003"], expected_date="2026-12-08",
                                            cross_check=["000003"])
        self.assertEqual(res.conflicts[0]["verdict"], "unresolved")

    def test_unexpected_exception_degrades(self):
        bad = self._src("tx_jj", "tencent", {"__raise__": ValueError("boom")})
        good = self._src("dj_nav", "danjuan", {"000003": ("2026-12-08", 0.916)})
        res = FailoverChain([bad, good]).latest(["000003"], expected_date="2026-12-08")
        self.assertTrue(res.ok)
        self.assertEqual(res.errors[0]["kind"], "unexpected")


class IsolationTest(unittest.TestCase):
    def test_production_code_does_not_import_source6(self):
        hits = []
        for path in (ROOT / "fundana").rglob("*.py"):
            if "source6" in path.parts:
                continue
            text = path.read_text(encoding="utf-8", errors="ignore")
            if "source6" in text:
                hits.append(str(path.relative_to(ROOT)))
        self.assertEqual(hits, [], "生产代码引用了 Stage 6 包：%s" % hits)

    def test_registry_has_no_stage6_sources(self):
        text = (ROOT / "config" / "source_registry.yaml").read_text(encoding="utf-8")
        for sid in ("tx_jj", "tx_year_all", "eid_fund", "dj_nav_stage6"):
            self.assertNotIn(sid + ":", text, "生产注册表被写入了 %s" % sid)
class EidEvidenceTest(unittest.TestCase):
    """§七.2：EID 官方证据只追加、永不覆盖（不得再出现 INSERT OR REPLACE 抹证据）。"""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.store = ShadowStore(os.path.join(self.tmp, "shadow.db"))

    def tearDown(self):
        self.store.close()

    def _put(self, observed_at="2026-12-09T10:00:00+08:00", **kw):
        args = dict(code="000003", window_start="2026-11-28", window_end="2026-12-09",
                    observed_at=observed_at, raw_sha256=sha256_hex(b"eid"),
                    rows=[{"valuationDate": "2026-12-08", "shareNetValue": "0.9160"}],
                    channel="value", has_value=True)
        args.update(kw)
        return self.store.put_eid(**args)

    def test_evidence_is_append_only(self):
        self.assertTrue(self._put())
        self.assertFalse(self._put())                       # 同一证据重复请求 → 忽略
        self.assertEqual(len(self.store.eid_for("000003")), 1)
        # 不同采集时刻是另一条证据（原始响应身份不同）
        self.assertTrue(self._put(observed_at="2026-12-10T10:00:00+08:00"))
        self.assertEqual(len(self.store.eid_for("000003")), 2)

    def test_channel_and_value_flag(self):
        self._put(channel="date_only", has_value=False, rows=[])
        row = self.store.eid_for("000003")[0]
        self.assertEqual(row["channel"], "date_only")
        self.assertEqual(row["has_value"], 0)
        self.assertEqual(row["rows"], 0)
        self.assertEqual(row["source_id"], "eid_fund")
        stats = {r["channel"]: r for r in self.store.stats()["eid"]}
        self.assertEqual(stats["date_only"]["n"], 1)
        self.assertEqual(stats["date_only"]["with_value"], 0)

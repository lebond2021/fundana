"""Stage 6.1 §八：跨源独立性五级分类。

旧实现把"不同 vendor"直接当 cross_source。不同商业供应商只能证明获取路径不同，
不能证明上游独立——Stage 6 §3 实测腾讯 TX-01/TX-03、蛋卷 DJ-03 与东财同日值
逐位一致（48/48），上游关系未证实。这里锁定五级口径与降级顺序：

  same_vendor < different_vendor_unverified < independent_channel
  < verified_independent_upstream，外加 unknown_lineage（vendor 无法确认）。

证据只来自 source_registry 的 SourceSpec.note（约定 upstream=<name>、
independence=verified|channel）与官方披露渠道约定（csrc / EID 单列），
全部是本地解析，不产生任何网络请求。
"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.validate import cross


class StubCfg:
    """最小 Config 替身；sources 用 dict，贴近 registry 的 {sid: SourceSpec}。"""

    def __init__(self, root: Path, sources=None):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False},
                    "validation": {"nav_abs": 0.001, "nav_rel": 0.01,
                                   "nav_strict_enabled": True}}
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.report_root = root / "reports"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"
        self.sources = dict(sources or {})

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

    def _nav(self, code, d, v, growth=0.05, src="em_b1"):
        self.conn.execute(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct, nav_source)"
            " VALUES(?,?,?,?,?,?)", (code, d, v, v, growth, src))


class TaxonomyConstantsTest(unittest.TestCase):
    """常量命名与顺序照抄 Stage 6.1 §八，改顺序会破坏 pair_kind 的门槛语义。"""

    def test_level_names_and_order(self):
        self.assertEqual(cross.INDEPENDENCE_LEVELS, (
            "same_vendor",
            "different_vendor_unverified",
            "independent_channel",
            "verified_independent_upstream",
            "unknown_lineage",
        ))
        self.assertEqual(cross.SAME_VENDOR, "same_vendor")
        self.assertEqual(cross.DIFFERENT_VENDOR_UNVERIFIED, "different_vendor_unverified")
        self.assertEqual(cross.INDEPENDENT_CHANNEL, "independent_channel")
        self.assertEqual(cross.VERIFIED_INDEPENDENT_UPSTREAM, "verified_independent_upstream")
        self.assertEqual(cross.UNKNOWN_LINEAGE, "unknown_lineage")

    def test_cross_source_threshold_is_independent_channel(self):
        self.assertEqual(cross.CROSS_SOURCE_MIN_RANK,
                         cross.INDEPENDENCE_RANK["independent_channel"])
        self.assertLess(cross.INDEPENDENCE_RANK["different_vendor_unverified"],
                        cross.INDEPENDENCE_RANK["independent_channel"])
        self.assertLess(cross.INDEPENDENCE_RANK["independent_channel"],
                        cross.INDEPENDENCE_RANK["verified_independent_upstream"])
        self.assertLess(cross.INDEPENDENCE_RANK["unknown_lineage"],
                        cross.INDEPENDENCE_RANK["same_vendor"])


class ParseIndependenceNoteTest(unittest.TestCase):
    def test_parse_upstream_and_independence(self):
        tok = cross.parse_independence_note("人工核对：upstream=fundco_a；independence=verified")
        self.assertEqual(tok["upstream"], "fundco_a")
        self.assertEqual(tok["independence"], "verified")

    def test_parse_channel_flag(self):
        tok = cross.parse_independence_note("官方披露渠道 EID 单列 independence=channel")
        self.assertEqual(tok["independence"], "channel")
        self.assertNotIn("upstream", tok)

    def test_parse_without_convention_returns_empty(self):
        self.assertEqual(cross.parse_independence_note("东财季报口径，未核对上游"), {})
        self.assertEqual(cross.parse_independence_note(None), {})
        self.assertEqual(cross.parse_independence_note(""), {})

    def test_placeholder_upstream_is_not_evidence(self):
        ev = cross.independence_evidence(
            "em_pzd", {"em_pzd": {"note": "upstream=unknown"}})
        self.assertEqual(ev.upstream, "")
        self.assertFalse(ev.verified)


class IndependenceOfTest(unittest.TestCase):
    """五级判定：不同 vendor 只是"未验证"，不是独立。"""

    def test_same_vendor(self):
        self.assertEqual(cross.independence_of("em_pzd", "em_lsjz"), "same_vendor")
        self.assertEqual(cross.independence_of("em_pzd", "em_b1"), "same_vendor")
        self.assertEqual(cross.independence_of("tx_nav", "tx_index_kline"), "same_vendor")

    def test_same_source(self):
        self.assertEqual(cross.independence_of("em_pzd", "em_pzd"), "same_vendor")

    def test_different_vendor_without_evidence_is_unverified(self):
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav"),
                         "different_vendor_unverified")
        self.assertEqual(cross.independence_of("em_pzd", "tx_nav"),
                         "different_vendor_unverified")
        self.assertEqual(cross.independence_of("dj_nav", "tx_nav"),
                         "different_vendor_unverified")

    def test_official_eid_channel_is_independent_channel(self):
        self.assertEqual(cross.independence_of("em_pzd", "csrc_lifecycle"),
                         "independent_channel")
        self.assertEqual(cross.independence_of("em_pzd", "eid_nav"),
                         "independent_channel")
        # 官方 vs 官方仍是不同 vendor，但两侧同为官方渠道，没有单侧独立证据
        self.assertEqual(cross.independence_of("csrc_lifecycle", "eid_nav"),
                         "different_vendor_unverified")

    def test_note_upstream_differs_is_verified(self):
        sources = {"em_pzd": {"note": "upstream=fundco_a"},
                   "dj_nav": {"note": "人工确认 upstream=fundco_b"}}
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", sources),
                         "verified_independent_upstream")

    def test_note_upstream_same_downgrades(self):
        sources = {"em_pzd": {"note": "upstream=fundco_a"},
                   "dj_nav": {"note": "upstream=fundco_a"}}
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", sources),
                         "different_vendor_unverified")

    def test_note_upstream_one_side_only_downgrades(self):
        sources = {"em_pzd": {"note": "upstream=fundco_a"}}
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", sources),
                         "different_vendor_unverified")

    def test_note_channel_flag_is_independent_channel(self):
        sources = {"dj_nav": {"note": "不同运营商独立取数 independence=channel"}}
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", sources),
                         "independent_channel")

    def test_both_verified_notes_is_verified(self):
        sources = {"em_pzd": {"note": "independence=verified"},
                   "dj_nav": {"note": "independence=verified"}}
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", sources),
                         "verified_independent_upstream")

    def test_verified_beats_channel(self):
        sources = {"em_pzd": {"note": "independence=verified"},
                   "dj_nav": {"note": "independence=channel"}}
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", sources),
                         "verified_independent_upstream")

    def test_empty_vendor_is_unknown_lineage(self):
        self.assertEqual(cross.independence_of(None, "dj_nav"), "unknown_lineage")
        self.assertEqual(cross.independence_of("em_pzd", ""), "unknown_lineage")
        self.assertEqual(cross.independence_of("", ""), "unknown_lineage")
        self.assertEqual(cross.independence_of("unknownsrc_a", "dj_nav"),
                         "unknown_lineage")

    def test_registered_unknown_prefix_gets_level(self):
        # registry 登记过就不再是 unknown_lineage，但仍只是"未验证"
        sources = {"unknownsrc_a": {"note": ""}}
        self.assertEqual(cross.independence_of("unknownsrc_a", "dj_nav", sources),
                         "different_vendor_unverified")

    def test_spec_object_note_and_config_sources(self):
        class Spec:
            def __init__(self, note):
                self.note = note

        cfg = StubCfg(Path("."), sources={"em_pzd": Spec("upstream=fundco_a"),
                                          "dj_nav": Spec("upstream=fundco_b")})
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", cfg),
                         "verified_independent_upstream")
        # 传 list（旧测试的 StubCfg 口径）不能炸，按无证据处理
        self.assertEqual(cross.independence_of("em_pzd", "dj_nav", ["em_pzd"]),
                         "different_vendor_unverified")


class PairKindCompatTest(unittest.TestCase):
    """pair_kind_of 保持两值口径，但门槛抬到 independent_channel。"""

    def test_five_level_mapping(self):
        cases = {
            "same_vendor": "same_source",
            "different_vendor_unverified": "same_source",
            "independent_channel": "cross_source",
            "verified_independent_upstream": "cross_source",
            "unknown_lineage": "same_source",
        }
        for level, expected in cases.items():
            self.assertEqual(cross.pair_kind_from_independence(level), expected, level)

    def test_unknown_level_falls_back_to_same_source(self):
        self.assertEqual(cross.pair_kind_from_independence("bogus"), "same_source")

    def test_pair_kind_of_legacy_values(self):
        self.assertEqual(cross.pair_kind_of("em_pzd", "em_lsjz"), "same_source")
        self.assertEqual(cross.pair_kind_of("em_pzd", "dj_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of("em_pzd", "tx_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of(None, "dj_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of("unknownsrc_a", "dj_nav"), "same_source")
        self.assertEqual(cross.pair_kind_of("em_pzd", "csrc_lifecycle"), "cross_source")

    def test_pair_kind_of_with_verified_note(self):
        sources = {"em_pzd": {"note": "upstream=fundco_a"},
                   "dj_nav": {"note": "upstream=fundco_b"}}
        self.assertEqual(cross.pair_kind_of("em_pzd", "dj_nav", sources), "cross_source")


class CheckSampleIndependenceTest(Base):
    """check_sample 落库的 pair_kind 必须跟着五级判定走，不是看 vendor 是否相同。"""

    DJ_BODY = json.dumps({"result_code": 0, "data": {"items": [
        {"date": "2026-10-30", "unit_nav": 1.1440, "daily_growth": 0.05}]}})

    def _run(self, sources):
        cfg = StubCfg(Path(self.tmp.name), sources=sources)
        self._nav("000003", "2026-10-30", 1.1440)
        self.conn.commit()
        from fundana.fetch import http as http_mod

        body = self.DJ_BODY

        class Resp:
            def __init__(self, text, ok=True):
                self.text = text
                self.business_ok = ok

        class FakeFetcher:
            def __init__(self, *a, **kw):
                pass

            def get(self, sid, key, **kw):
                return Resp(body, True)

        orig = http_mod.Fetcher
        http_mod.Fetcher = FakeFetcher
        try:
            return cross.check_sample(self.conn, cfg, ["000003"], "run-1",
                                      business_date="2026-11-01")
        finally:
            http_mod.Fetcher = orig

    def test_unverified_vendor_row_is_same_source(self):
        res = self._run({"dj_nav": {"note": ""}})
        rows = self.conn.execute(
            "SELECT source_b, pair_kind FROM nav_cross_check WHERE batch_id=?",
            (res["batch_id"],)).fetchall()
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["source_b"], "dj_nav")
            self.assertEqual(r["pair_kind"], "same_source")
        self.assertEqual(res["independence"].get("different_vendor_unverified", 0), 1)
        s = cross.summarize(self.conn, batch_id=res["batch_id"])
        self.assertEqual(s["cross_source"]["comparable"], 0)

    def test_channel_note_row_is_cross_source(self):
        res = self._run({"dj_nav": {"note": "不同运营商独立取数 independence=channel"}})
        rows = self.conn.execute(
            "SELECT pair_kind FROM nav_cross_check WHERE batch_id=?",
            (res["batch_id"],)).fetchall()
        self.assertTrue(rows)
        for r in rows:
            self.assertEqual(r["pair_kind"], "cross_source")
        self.assertEqual(res["independence"].get("independent_channel", 0), 1)


if __name__ == "__main__":
    unittest.main()

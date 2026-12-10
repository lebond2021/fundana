"""P1-2：排序键权重可配（rank.momentum_weight）+ 换手抑制（turnover penalty）。"""
import unittest

import yaml

from fundana import config as config_mod
from fundana.screen import thresholds as T
from fundana.screen.engine import _rank, score_candidate

from tests.test_screen import make_cand


def _pcts(value=80.0):
    keys = (set(T.SHORT_CORE_WEIGHTS) | set(T.SHORT_FORMAL_WEIGHTS)
            | set(T.LONG_CORE_WEIGHTS) | set(T.LONG_FORMAL_WEIGHTS) | set(T.RANK_WEIGHTS))
    return {k: value for k in keys}


class RankWeightsTest(unittest.TestCase):
    def test_default_weights_unchanged(self):
        cand = make_cand(metrics={1095: {"years": 3.0, "annual_dec": 0.03},
                                  1825: {"years": 5.0, "annual_dec": 0.03}})
        pcts = _pcts(80.0)
        pcts["return_6m"] = 40.0
        got = score_candidate(cand, pcts)
        expect = round(T.RANK_WEIGHTS["composite"] * got["composite"]
                       + T.RANK_WEIGHTS["return_6m"] * 40.0, 4)
        self.assertAlmostEqual(got["rank_score"], expect, places=4)

    def test_pure_quality_weight_ignores_momentum(self):
        cand = make_cand(metrics={1095: {"years": 3.0, "annual_dec": 0.03},
                                  1825: {"years": 5.0, "annual_dec": 0.03}})
        pcts = _pcts(80.0)
        pcts["return_6m"] = 0.0
        pure = score_candidate(cand, pcts, {"composite": 1.0, "return_6m": 0.0})
        self.assertAlmostEqual(pure["rank_score"], pure["composite"], places=4)
        mixed = score_candidate(cand, pcts, {"composite": 0.5, "return_6m": 0.5})
        self.assertLess(mixed["rank_score"], pure["rank_score"])

    def test_rank_section_is_hashed(self):
        cfg = config_mod.load_config()
        self.assertIn("rank", cfg.raw)
        self.assertEqual(cfg.raw["rank"]["momentum_weight"], T.RANK_MOMENTUM_DEFAULT)


class TurnoverTest(unittest.TestCase):
    def _decisions(self, codes, score=70.0):
        cands, decisions, scores = [], {}, {}
        for code in codes:
            cands.append(make_cand(fcode=code))
            sc = {"formal_score": score, "composite": score, "rank_score": score}
            scores[code] = sc
            decisions[code] = {"passed": 1, "board": T.BOARD_STABLE, "scores": sc,
                               "confidence": 8.0, "style_code": "bond_pure",
                               "confidence_detail": {"tier": "high"}, "reasons": [],
                               "layer_reached": "L9"}
        return cands, decisions, scores

    def test_no_prev_picks_means_no_penalty(self):
        cands, decisions, scores = self._decisions(["100001", "100002"])
        boards = _rank(decisions, scores, cands)
        self.assertEqual(boards["_turnover"], {})
        self.assertEqual(decisions["100001"]["scores"]["rank_score"], 70.0)

    def test_full_overlap_means_no_penalty(self):
        codes = ["100001", "100002", "100003", "100004"]
        cands, decisions, scores = self._decisions(codes)
        prev = {T.BOARD_STABLE: list(codes)}
        boards = _rank(decisions, scores, cands, prev_picks=prev)
        self.assertEqual(boards["_turnover"]["overlap"], 1.0)
        self.assertEqual(boards["_turnover"]["penalty"], 0.0)
        self.assertNotIn("turnover_penalty", decisions["100001"]["scores"])

    def test_low_overlap_penalises_non_incumbents(self):
        codes = ["100001", "100002", "100003", "100004"]
        cands, decisions, scores = self._decisions(codes)
        prev = {T.BOARD_STABLE: ["100001", "200001", "200002", "200003"]}
        boards = _rank(decisions, scores, cands, prev_picks=prev)
        meta = boards["_turnover"]
        # 留存 1/4 = 0.25，缺口 0.5，lambda 2.0 → 理论 100 分，被 cap 5 分截断
        self.assertEqual(meta["overlap"], 0.25)
        self.assertEqual(meta["penalty"], T.TURNOVER_PENALTY_CAP)
        self.assertEqual(decisions["100001"]["scores"]["rank_score"], 70.0)
        self.assertEqual(decisions["100002"]["scores"]["rank_score"], 65.0)
        self.assertEqual(decisions["100002"]["scores"]["rank_score_raw"], 70.0)

    def test_penalty_can_be_disabled(self):
        codes = ["100001", "100002"]
        cands, decisions, scores = self._decisions(codes)
        prev = {T.BOARD_STABLE: ["200001", "200002"]}
        boards = _rank(decisions, scores, cands, prev_picks=prev,
                       turnover={"enabled": False})
        self.assertEqual(boards["_turnover"], {})
        self.assertEqual(decisions["100001"]["scores"]["rank_score"], 70.0)


class YamlSanityTest(unittest.TestCase):
    def test_app_yaml_has_no_duplicate_keys(self):
        """重复的顶层键会被 YAML 后者覆盖，配置静默失效（ops 段曾因此丢键）。"""
        path = config_mod.ROOT / "config" / "app.yaml"
        dups = []

        class DupLoader(yaml.SafeLoader):
            pass

        def _mapping(loader, node, deep=False):
            seen = {}
            for key_node, value_node in node.value:
                key = loader.construct_object(key_node, deep=deep)
                if key in seen:
                    dups.append((key, key_node.start_mark.line + 1))
                seen[key] = loader.construct_object(value_node, deep=deep)
            return seen

        DupLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _mapping)
        text = path.read_text(encoding="utf-8")
        yaml.load(text, Loader=DupLoader)
        self.assertEqual(dups, [])


if __name__ == "__main__":
    unittest.main()

"""P1-6：榜单口径统一（合并候选表、配额、核心榜留痕、跨榜 info）。"""
import unittest
from pathlib import Path

from fundana.publish import builder
from fundana.screen import thresholds as T
from fundana.screen.engine import _rank, _select_concentrated


def make_cand(**kw):
    c = {"fcode": "000001", "name": "测试债A", "company_name": "测试基金",
         "family_id": "000001", "style_code": "bond_pure", "share_scale_billion": 5.0,
         "manager_tenure_min_days": 1200, "metrics": {}}
    c.update(kw)
    return c


def series(seed: int, n: int = 60):
    """确定性伪随机日收益序列；同 seed 完全相关，不同 seed 近似不相关。"""
    out = []
    x = seed
    for i in range(n):
        x = (1103515245 * x + 12345) % 2147483648
        v = (x / 2147483648.0 - 0.5) * 0.002
        day = "2026-01-%02d" % (i + 1) if i < 28 else "2026-02-%02d" % (i - 27)
        out.append((day, round(v, 6)))
    return out


class MergedCandidatesTest(unittest.TestCase):
    def test_overlapping_codes_are_merged_with_boards(self):
        boards = {
            "bond_stable": [{"fcode": "A", "name": "a"}, {"fcode": "B", "name": "b"}],
            "bond_enhanced": [{"fcode": "C", "name": "c"}],
            "bond_core": [{"fcode": "A", "name": "a"}],
            "bond_core10": [{"fcode": "A", "name": "a"}],
            "bond_long": [{"fcode": "B", "name": "b"}],
            "bond_watch": [{"fcode": "Z", "name": "z"}],
        }
        rows = builder._merged_candidates(boards)
        by_code = {r["fcode"]: r for r in rows}
        self.assertEqual(sorted(by_code), ["A", "B", "C"])
        self.assertEqual(by_code["A"]["boards"], "bond_stable;bond_core;bond_core10")
        self.assertEqual(by_code["B"]["boards"], "bond_stable;bond_long")
        self.assertEqual(by_code["C"]["boards"], "bond_enhanced")

    def test_watch_rows_are_not_in_candidate_file(self):
        rows = builder._merged_candidates({"bond_watch": [{"fcode": "Z"}]})
        self.assertEqual(rows, [])

    def test_csv_columns_include_gates_skipped(self):
        self.assertIn("gates_skipped", builder.CSV_COLUMNS)

    def test_build_writes_merged_candidates_with_boards_column(self):
        src = Path(builder.__file__).read_text(encoding="utf-8")
        self.assertIn("_merged_candidates(boards)", src)
        self.assertIn("CSV_COLUMNS + [", src)


class WatchLockedQuotaTest(unittest.TestCase):
    def _decisions(self, board, n):
        cands, decisions, scores = [], {}, {}
        for i in range(n):
            code = "%06d" % (100000 + i)
            cands.append(make_cand(fcode=code, family_id=code))
            sc = {"rank_score": 90.0 - i * 0.1}
            scores[code] = sc
            decisions[code] = {"passed": 0, "board": board, "scores": sc,
                               "confidence": 80.0, "style_code": "bond_pure",
                               "reasons": [], "layer_reached": "L2"}
        return cands, decisions, scores

    def test_watch_board_is_capped(self):
        cands, decisions, scores = self._decisions(T.BOARD_WATCH, T.WATCH_QUOTA + 40)
        boards = _rank(decisions, scores, cands)
        self.assertEqual(len(boards[T.BOARD_WATCH]), T.WATCH_QUOTA)
        dropped = [d for d in boards["_dropped"] if d["reason"] == "watch_quota"]
        self.assertEqual(len(dropped), 40)

    def test_locked_board_is_capped(self):
        cands, decisions, scores = self._decisions(T.BOARD_LOCKED, T.LOCKED_QUOTA + 25)
        boards = _rank(decisions, scores, cands)
        self.assertEqual(len(boards[T.BOARD_LOCKED]), T.LOCKED_QUOTA)
        dropped = [d for d in boards["_dropped"] if d["reason"] == "locked_quota"]
        self.assertEqual(len(dropped), 25)


class Core10CorrDropTest(unittest.TestCase):
    def _setup(self):
        codes = ["000001", "000002", "000003"]
        by_code = {c: make_cand(fcode=c, family_id=c, company_name="公司" + c)
                   for c in codes}
        passed = []
        for i, c in enumerate(codes):
            d = {"passed": 1, "board": T.BOARD_CORE10, "style_code": "bond_pure",
                 "scores": {"rank_score": 90.0 - i,
                            "coverage": {"is_full_3y": True, "coverage_ratio_5y": 1.0,
                                         "has_5y_annual": True}}}
            passed.append((c, d))
        series_by_code = {"000001": series(7), "000002": series(7),
                          "000003": series(99)}
        return passed, by_code, series_by_code

    def _select(self, passed, by_code, series_by_code, dropped):
        return _select_concentrated(passed, by_code, dropped, board=T.BOARD_CORE10,
                                    quota=10, enh_cap=T.CORE10_ENHANCED_CAP,
                                    conv_cap=T.CORE10_CONVERTIBLE_CAP,
                                    series_by_code=series_by_code)

    def test_high_corr_rejection_is_recorded(self):
        passed, by_code, series_by_code = self._setup()
        dropped = []
        kept = self._select(passed, by_code, series_by_code, dropped)
        codes = [k["fcode"] for k in kept]
        self.assertEqual(codes, ["000001", "000003"])
        corr = [d for d in dropped if d["reason"] == "high_corr"]
        self.assertEqual([d["fcode"] for d in corr], ["000002"])
        self.assertGreater(corr[0]["max_corr"], T.CORE10_MAX_PAIR_CORR)

    def test_reasons_are_not_duplicated_across_rounds(self):
        passed, by_code, series_by_code = self._setup()
        passed = passed + [("000002", dict(passed[1][1]))]
        dropped = []
        self._select(passed, by_code, series_by_code, dropped)
        keys = [(d["fcode"], d["reason"]) for d in dropped]
        self.assertEqual(len(keys), len(set(keys)))


class ReportMergedCardsTest(unittest.TestCase):
    def test_one_row_per_code(self):
        from fundana.publish import report_v2
        boards = {"bond_stable": [{"fcode": "A", "name": "a", "rank": 3}],
                  "bond_core": [{"fcode": "A", "name": "a", "rank": 1}],
                  "bond_core10": [{"fcode": "B", "name": "b", "rank": 2}]}
        rows, total = report_v2._merged_board_rows(boards)
        self.assertEqual(total, 2)
        by = {r["fcode"]: r for r in rows}
        self.assertEqual(by["A"]["boards"], ["bond_stable", "bond_core"])
        self.assertEqual(by["A"]["best_rank"], 1)
        self.assertEqual([r["fcode"] for r in rows], ["A", "B"])

    def test_cross_board_carries_merged_list(self):
        from fundana.publish import report_v2
        cross = report_v2._cross_board({"bond_stable": [{"fcode": "A", "rank": 1}],
                                        "bond_long": [{"fcode": "A", "rank": 4}]})
        self.assertEqual(cross["merged_total"], 1)
        self.assertEqual(cross["merged"][0]["boards"], ["bond_stable", "bond_long"])


class CrossBoardFamilyLevelTest(unittest.TestCase):
    def test_check_is_informational(self):
        from fundana.publish import gate
        src = Path(gate.__file__).read_text(encoding="utf-8")
        self.assertIn('_check("cross_board_family", "info", "pass"', src)
        self.assertNotIn('_check("cross_board_family", "warn"', src)


if __name__ == "__main__":
    unittest.main()

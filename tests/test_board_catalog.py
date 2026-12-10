"""F-49：榜单契约必须存在且自洽（父子关系、排序键、证据等级）。"""
import unittest

from fundana import board_catalog as bc
from fundana.screen import thresholds as T


class BoardCatalogTest(unittest.TestCase):
    def test_every_board_has_contract(self):
        rows = bc.catalog()
        self.assertEqual(len(rows), len(T.ALL_BOARDS))
        self.assertEqual({r["board"] for r in rows}, set(T.ALL_BOARDS))
        for row in rows:
            for key in ("objective", "risk_position", "pool", "sort",
                        "evidence_level", "label"):
                self.assertTrue(row.get(key), "%s 缺 %s" % (row["board"], key))

    def test_parents_are_real_boards(self):
        rows = {r["board"]: r for r in bc.catalog()}
        for row in rows.values():
            parent = row.get("parent")
            if parent:
                self.assertIn(parent, rows)
                self.assertNotEqual(parent, row["board"])

    def test_no_board_claims_validated_strategy(self):
        # 没有通过 IC 置信区间与 DSR 验收线，任何榜都只能标研究性质
        for row in bc.catalog():
            self.assertNotEqual(row["evidence_level"], "LEVEL_3_VALIDATED")

    def test_unknown_board_returns_empty(self):
        self.assertEqual(bc.catalog("nope"), {})


if __name__ == "__main__":
    unittest.main()

"""Stage 6.14 / F-91：榜单列的单一来源不变量。

这一组测试不跑浏览器，只锁住「表头与单元格必须由同一份 column schema 派生」这个
结构事实——P0 错位的根因正是两处各写一份核心列标记（表头 core=true、单元格 core=false），
折叠模式隐藏了单元格却保留表头，整行左移一列。任何把单元格重新手写回去的改动都会
在这里失败。
"""
from __future__ import annotations

import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
APP = (ROOT / "web" / "app.js").read_text(encoding="utf-8")
INDEX = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
CSV = (ROOT / "fundana" / "api" / "csv_export.py").read_text(encoding="utf-8")


def _schema_block() -> str:
    start = APP.index("var RANK_COLUMN_SPECS = [")
    end = APP.index("\n];", start)
    return APP[start:end]


def _ranking_columns() -> str:
    start = CSV.index("RANKING_COLUMNS = [")
    end = CSV.index("\n]\n", start)
    return CSV[start:end]


def _spec_keys():
    return re.findall(r'\{ key: "([a-z0-9_]+)"', _schema_block())


def _core_keys():
    m = re.search(r"var RANK_CORE_KEYS = \[(.*?)\];", APP, re.S)
    assert m, "RANK_CORE_KEYS 未定义"
    return re.findall(r'"([a-z0-9_]+)"', m.group(1))


def _core_flags():
    # 每个 spec 可能跨多行（label/title 是函数时），按 '{ key: "' 切段后再找 core: true。
    out = {}
    for part in _schema_block().split('{ key: "')[1:]:
        key = part.split('"', 1)[0]
        out[key] = "core: true" in part
    return out


def _rank_table_body() -> str:
    body = APP[APP.index("function rankTable("):]
    return body[:body.index("\n}\n")]


class RankColumnSchemaTest(unittest.TestCase):
    def test_specs_unique_and_ordered(self):
        keys = _spec_keys()
        self.assertGreaterEqual(len(keys), 30, keys)
        self.assertEqual(len(keys), len(set(keys)), "column key 重复")

    def test_core_keys_exist_in_specs(self):
        keys, core = _spec_keys(), _core_keys()
        self.assertGreaterEqual(len(core), 12, core)
        flagged = {k for k, v in _core_flags().items() if v}
        self.assertEqual(flagged, set(core), "core:true 的列集合必须等于 RANK_CORE_KEYS")
        for k in core:
            self.assertIn(k, keys, "核心列 %s 不在 schema 里" % k)

    def test_core_flag_matches_core_keys(self):
        for k, v in _core_flags().items():
            self.assertEqual(v, k in _core_keys(), "列 %s 的 core 标记与 RANK_CORE_KEYS 不一致" % k)

    def test_rank_table_has_no_hand_built_cells(self):
        body = _rank_table_body()
        self.assertNotIn('td("', body)
        self.assertIn("cols.map(headCell)", body)
        self.assertIn("cols.map(function (c) { return bodyCell(c, r, i); })", body)
        self.assertEqual(body.count('c.core ? "" : " col-extra"'), 1)
        self.assertEqual(body.count("if (!c.core) cls"), 1)

    def test_column_count_is_derived(self):
        body = _rank_table_body()
        self.assertIn("counts.visible", body)
        self.assertNotIn("12 个核心列", APP, "列数不得写死在文案里")

    def test_caption_states_period_mode(self):
        self.assertIn("收益口径", APP)
        self.assertIn("区间累计，未年化", APP)

    def test_csv_units_labelled(self):
        self.assertIn("RANKING_COLUMNS", CSV)
        block = _ranking_columns()
        headers = re.findall(r'\("([a-z0-9_]+)", "([^"]+)"', block)
        self.assertTrue(headers)
        names = [h[1] for h in headers]
        dup = sorted({n for n in names if names.count(n) > 1})
        self.assertEqual(dup, [], "CSV 表头重复")
        for field, header in headers:
            if field in ("annual_1y", "mdd_1y", "mdd_3y", "annual_3y", "vol_3y", "annual_5y"):
                self.assertIn("(%)", header, header)

    def test_index_has_no_hardcoded_core_count(self):
        self.assertNotIn("12 个核心列", INDEX)


if __name__ == "__main__":
    unittest.main()

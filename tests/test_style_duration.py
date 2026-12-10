"""P1-4：久期（beta_duration）校验与分档。"""
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.fuse import identity, style


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.root = root
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.freeze_dir = root / "freeze"
        self.report_root = root / "reports"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


BD = "2026-10-31"


class DurationCheckUnitTest(unittest.TestCase):
    def test_buckets(self):
        self.assertEqual(style.duration_bucket(None), None)
        self.assertEqual(style.duration_bucket(0.10), "0-0.3")
        self.assertEqual(style.duration_bucket(0.30), "0.3-0.6")
        self.assertEqual(style.duration_bucket(0.59), "0.3-0.6")
        self.assertEqual(style.duration_bucket(0.60), "0.6-1.0")
        self.assertEqual(style.duration_bucket(1.0), ">1.0")

    def test_short_label_with_high_beta_is_downgraded(self):
        res = {"style_code": "bond_short", "confidence": "text_heuristic", "evidence": {}}
        got = style.apply_duration_check(res, 1.2, "测试短债A")
        self.assertEqual(got["style_code"], "bond_pure")
        self.assertEqual(got["confidence"], "style_conflict")
        self.assertEqual(got["evidence"]["rule"], "duration_conflict_short")
        self.assertEqual(got["evidence"]["duration_bucket"], ">1.0")

    def test_pure_label_with_low_beta_and_short_name_is_promoted(self):
        res = {"style_code": "bond_pure", "confidence": "multi_field_consistent",
               "evidence": {}}
        got = style.apply_duration_check(res, 0.15, "测试短融纯债C")
        self.assertEqual(got["style_code"], "bond_short")
        self.assertEqual(got["confidence"], "duration_confirmed")
        self.assertEqual(got["evidence"]["rule"], "duration_promote_short")

    def test_no_name_hint_keeps_pure(self):
        res = {"style_code": "bond_pure", "confidence": "text_heuristic", "evidence": {}}
        got = style.apply_duration_check(res, 0.15, "测试纯债债券D")
        self.assertEqual(got["style_code"], "bond_pure")
        self.assertEqual(got["evidence"]["duration_bucket"], "0-0.3")

    def test_missing_beta_is_not_a_conflict(self):
        res = {"style_code": "bond_short", "confidence": "text_heuristic", "evidence": {}}
        got = style.apply_duration_check(res, None, "测试短债A")
        self.assertEqual(got["style_code"], "bond_short")
        self.assertIsNone(got["evidence"]["duration_bucket"])
        self.assertNotIn("duration_conflict", got["evidence"])


class RunStyleDurationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)
        rows = [
            ("000001", "测试短债债券A", "债券型-短债"),
            ("000002", "测试短融纯债C", "债券型-长债"),
            ("000003", "测试纯债债券D", "债券型-长债"),
        ]
        self.conn.executemany(
            "INSERT INTO src_directory(business_date, observed_at, code, name, pinyin_abbr,"
            " type_text, pinyin_full, raw_sha256) VALUES(?,?,?,?,?,?,?,?)",
            [(BD, "t", code, name, "CS", type_text, "x", "sha" + code)
             for code, name, type_text in rows])
        self.conn.commit()
        identity.run_identity(self.conn, "run1", BD, {"bond"})

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _expose(self, code, beta, as_of=BD):
        self.conn.execute(
            "INSERT INTO fund_factor_exposure(as_of, fcode, beta_duration, n_obs, method,"
            " computed_at) VALUES(?,?,?,?,?,?)", (as_of, code, beta, 300, "ols", "t"))
        self.conn.commit()

    def test_style_is_corrected_by_duration(self):
        self._expose("000001", 1.20)   # 名字说短债，久期跟长端走
        self._expose("000002", 0.15)   # 名字只说纯债，久期确实是短债
        self._expose("000003", 0.55)   # 纯债、久期中性 → 不动
        out = style.run_style(self.conn, BD, holdings_min_coverage=0.8)
        got = {r["fcode"]: (r["style_code"], r["confidence"])
               for r in self.conn.execute("SELECT * FROM fund_style")}
        self.assertEqual(got["000001"], ("bond_pure", "style_conflict"))
        self.assertEqual(got["000002"], ("bond_short", "duration_confirmed"))
        # 类型是“债券型-长债”且无冲突证据 → 保持 classify 的多字段一致置信
        self.assertEqual(got["000003"], ("bond_pure", "multi_field_consistent"))
        self.assertEqual(out["duration_conflicts"], 2)
        self.assertEqual(out["duration_covered"], 3)
        self.assertEqual(out["duration_dist"], {"0-0.3": 1, "0.3-0.6": 1, ">1.0": 1})

    def test_future_exposure_is_ignored(self):
        self._expose("000001", 1.20, as_of="2026-12-31")
        out = style.run_style(self.conn, BD, holdings_min_coverage=0.8)
        self.assertEqual(out["duration_covered"], 0)
        self.assertEqual(out["duration_conflicts"], 0)
        row = self.conn.execute("SELECT style_code FROM fund_style WHERE fcode=? "
                                "AND style_code IS NOT NULL", ("000001",)).fetchone()
        self.assertIsNotNone(row)


if __name__ == "__main__":
    unittest.main()

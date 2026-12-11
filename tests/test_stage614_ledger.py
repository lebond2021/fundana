"""Stage 6.14 / D-91：恢复台账必须能被磁盘 manifest 对账。

真实形态（2026-12-11 生产）：recovery_point 两行的 schema_version / generation
全是 NULL，而磁盘上的 manifest.json 明明写着 0063 / gen100。根因是写入路径把
"调用方手里的内存字典"当成了事实来源。这里锁死三件事：
1. record 优先读磁盘 manifest；
2. reconcile 默认 dry-run，--apply 只补能从 manifest 证明的字段；
3. 找不到包/manifest 缺字段时不动原值，重复 apply 幂等。
"""
from __future__ import annotations

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from fundana import guards


def _pkg(root: Path, name: str, *, schema="0063_fund_lifecycle.sql", gen=100,
         raw=True, protected=False, valid=True, total=9139521162,
         created="2026-12-11T14:09:25+08:00", with_manifest=True):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    if with_manifest:
        m = {"created_at": created, "valid": valid, "total_bytes": total,
             "db": {"schema_version": schema, "generation": gen},
             "artifacts": ([{"name": "raw.tar.gz"}] if raw else []) + [
                 {"name": "fundana.db"}, {"name": "reports.tar.gz"}]}
        if protected:
            m["protected"] = True
        (d / "manifest.json").write_text(json.dumps(m), encoding="utf-8")
    return d


class LedgerReconcileTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.backups = self.root / "backups"
        self.backups.mkdir()
        self.conn = sqlite3.connect(":memory:")
        self.conn.row_factory = sqlite3.Row
        self.assertTrue(guards.ensure_schema(self.conn))

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def _legacy_row(self, path, **cols):
        """复现历史错账：字段 NULL，notes 里没有来源信息。"""
        row = {"point_id": "p" + str(abs(hash(path)) % 100000),
               "created_at": "2026-12-11T14:09:25+08:00", "kind": "daily",
               "path": str(path), "total_bytes": 9139521162,
               "schema_version": None, "generation": None, "verified": 1,
               "verified_at": "2026-12-11T14:09:25+08:00", "protected": 0,
               "includes_raw": 1, "notes": json.dumps({"sha_ok": True, "manifest": ""})}
        row.update(cols)
        self.conn.execute(
            "INSERT INTO recovery_point(point_id, created_at, kind, path, total_bytes,"
            " schema_version, generation, verified, verified_at, protected, includes_raw,"
            " notes) VALUES(:point_id,:created_at,:kind,:path,:total_bytes,"
            ":schema_version,:generation,:verified,:verified_at,:protected,:includes_raw,"
            ":notes)", row)
        self.conn.commit()
        return row

    def test_record_prefers_disk_manifest_over_memory(self):
        # 内存字典是"刚打完包"的摘要（没有 db 子对象），磁盘才是落盘事实。
        p = _pkg(self.backups, "a")
        res = guards.record(self.conn, str(p), {"created_at": "x", "valid": True})
        self.assertTrue(res["recorded"])
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertEqual(row["schema_version"], "0063_fund_lifecycle.sql")
        self.assertEqual(row["generation"], 100)
        self.assertEqual(row["includes_raw"], 1)
        notes = json.loads(row["notes"])
        self.assertEqual(notes["source"], "disk")
        self.assertEqual(notes["status"], "reconciled")

    def test_record_without_manifest_marks_memory_only(self):
        p = self.backups / "no-manifest"
        p.mkdir()
        guards.record(self.conn, str(p), {"created_at": "2026-12-11T10:00:00+08:00",
                                          "valid": True, "total_bytes": 10})
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        notes = json.loads(row["notes"])
        self.assertEqual(notes["source"], "memory")
        self.assertEqual(notes["status"], "memory_only")
        self.assertIsNone(row["schema_version"])   # 没有证据就不编

    def test_dry_run_reports_diff_but_writes_nothing(self):
        p = _pkg(self.backups, "20261211T134800-pre-1.0.19")
        self._legacy_row(p)
        res = guards.reconcile_ledger(self.conn, self.backups, apply=False)
        self.assertTrue(res["ok"])
        self.assertEqual(res["changed"], 1)
        self.assertEqual(res["applied"], 0)
        diff = res["changes"][0]["diff"]
        self.assertEqual(diff["schema_version"]["after"], "0063_fund_lifecycle.sql")
        self.assertEqual(diff["generation"]["after"], 100)
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertIsNone(row["schema_version"])   # dry-run 不写

    def test_apply_fills_from_manifest_and_is_idempotent(self):
        p = _pkg(self.backups, "pkg-a")
        self._legacy_row(p)
        first = guards.reconcile_ledger(self.conn, self.backups, apply=True)
        self.assertEqual(first["applied"], 1)
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertEqual(row["schema_version"], "0063_fund_lifecycle.sql")
        self.assertEqual(row["generation"], 100)
        notes = json.loads(row["notes"])
        self.assertEqual(notes["status"], "reconciled")
        self.assertIn("previous", notes)
        second = guards.reconcile_ledger(self.conn, self.backups, apply=True)
        self.assertEqual(second["changed"], 0)
        self.assertEqual(second["applied"], 0)
        self.assertEqual(second["unchanged"], 1)

    def test_missing_package_is_reported_not_guessed(self):
        self._legacy_row(self.root / "gone" / "pkg-x")
        res = guards.reconcile_ledger(self.conn, self.backups, apply=True)
        self.assertEqual(res["changed"], 0)
        self.assertEqual(res["missing"][0]["status"], "manifest_missing")
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertIsNone(row["schema_version"])

    def test_manifest_without_facts_keeps_original_values(self):
        d = self.backups / "thin"
        d.mkdir()
        (d / "manifest.json").write_text(json.dumps({"created_at": "2026-12-11T10:00:00+08:00",
                                                    "valid": True}), encoding="utf-8")
        self._legacy_row(d, generation=99)
        res = guards.reconcile_ledger(self.conn, self.backups, apply=True)
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertEqual(row["generation"], 99)     # manifest 没有该事实，不覆盖
        self.assertIsNone(row["schema_version"])
        self.assertTrue(res["unprovable"])
        self.assertEqual(res["unprovable"][0]["fields"]["schema_version"],
                         "manifest_lacks_fact")

    def test_invalid_manifest_downgrades_verified(self):
        p = _pkg(self.backups, "bad", valid=False)
        self._legacy_row(p, verified=1)
        guards.reconcile_ledger(self.conn, self.backups, apply=True)
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertEqual(row["verified"], 0)
        self.assertEqual(row["schema_version"], "0063_fund_lifecycle.sql")

    def test_protected_flag_follows_disk_marker(self):
        # 生产实际：drill 包目录里有 PROTECTED 标记，台账却写 protected=0。
        p = _pkg(self.backups, "drill", schema="0064_coverage_evidence_and_guard.sql")
        (p / "PROTECTED").write_text("protected\n", encoding="utf-8")
        self._legacy_row(p, protected=0)
        res = guards.reconcile_ledger(self.conn, self.backups, apply=True)
        self.assertEqual(res["changes"][0]["diff"]["protected"]["after"], 1)
        row = self.conn.execute("SELECT * FROM recovery_point").fetchone()
        self.assertEqual(row["protected"], 1)


if __name__ == "__main__":
    unittest.main()

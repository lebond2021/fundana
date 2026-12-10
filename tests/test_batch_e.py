"""E 批（F-09/F-13/F-14）：卷外备份、联合校验、向前重发。

用例针对第四阶段的三条实测结论：
  F-09 唯一一份库备份躺在 /app/var/db/，卷一丢库和备份一起丢 → 备份必须出卷、可校验、可恢复
  F-13 verify 只校验文件，指针错位仍 ok=true → 必须五方联合比对
  F-14 改指针/改 state 的"回滚"不成立 → 只认向前重发，且必须能识别伪造
"""
import os
import json
import sqlite3
import tarfile
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from fundana import backup as backup_mod
from fundana.publish.verify import verify_db

CN = timezone(timedelta(hours=8))


class _Cfg:
    def __init__(self, root, *, db_path, report_root, raw_dir=None, config_hash="cfg1234567890ab"):
        self.root = Path(root)
        self.db_path = Path(db_path)
        self.report_root = Path(report_root)
        self.raw_dir = Path(raw_dir or (self.root / "raw"))
        self.freeze_dir = self.root / "var" / "freeze"
        self.config_hash = config_hash
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


def _make_db(path: Path, *, generation=7, nav="2026-12-07", schema="0049"):
    conn = sqlite3.connect(str(path))
    conn.executescript("""
        CREATE TABLE schema_migration (version TEXT PRIMARY KEY, applied_at TEXT, sha256 TEXT);
        CREATE TABLE publication (publication_id TEXT PRIMARY KEY, run_id TEXT, generation INTEGER,
                                  created_at TEXT, revision_path TEXT, manifest_sha256 TEXT,
                                  status TEXT, screen_contract TEXT, formula_contract TEXT,
                                  nav_as_of TEXT, metric_as_of TEXT);
        CREATE TABLE fund (fcode TEXT PRIMARY KEY, name TEXT);
        CREATE TABLE fund_nav_daily (fcode TEXT, nav_date TEXT, unit_nav REAL);
        CREATE TABLE run (run_id TEXT PRIMARY KEY, status TEXT, started_at TEXT);
    """)
    conn.execute("INSERT INTO schema_migration VALUES (?,?,?)", (schema, "2026-12-08T00:00:00+08:00", "x"))
    conn.execute("INSERT INTO publication VALUES ('pub-7','run-7',?,?,?,?,?,?,?,?,?)",
                 (generation, "2026-12-08T13:28:09+08:00",
                  "runs/20261208T132728-screen/revisions/rev7", "sha7", "committed",
                  "v10", "v1", nav, nav))
    conn.execute("INSERT INTO fund VALUES ('000001','x')")
    conn.execute("INSERT INTO fund_nav_daily VALUES ('000001',?,1.01)", (nav,))
    conn.execute("INSERT INTO run VALUES ('run-7','success','2026-12-08T13:24:58+08:00')")
    conn.commit()
    conn.close()


def _make_reports(root: Path, *, publication_id="pub-7", generation=7, revision="rev7"):
    rev = root / "runs" / "20261208T132728-screen" / "revisions" / revision
    rev.mkdir(parents=True, exist_ok=True)
    (rev / "validated.json").write_text(json.dumps(
        {"publication_id": publication_id, "run_id": "run-7", "generation": generation,
         "counts": {"bond_stable": 1}}),
        encoding="utf-8")
    (rev / "index.html").write_text("<html></html>", encoding="utf-8")
    (root / "publication_state.json").write_text(json.dumps(
        {"generation": generation, "publication_id": publication_id,
         "revision_path": "runs/20261208T132728-screen/revisions/" + revision}),
        encoding="utf-8")
    return rev


class BackupTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bk-"))
        self.root = self.tmp / "app"
        self.root.mkdir()
        (self.root / "config").mkdir()
        for fn in backup_mod.CONFIG_FILES:
            (self.root / "config" / fn).write_text("app: {}\n", encoding="utf-8")
        self.db = self.root / "var" / "db" / "fundana.db"
        self.db.parent.mkdir(parents=True)
        _make_db(self.db)
        self.reports = self.root / "reports"
        _make_reports(self.reports)
        self.cfg = _Cfg(self.root, db_path=self.db, report_root=self.reports)
        self.out = self.tmp / "backups"

    def tearDown(self):
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_create_records_sha_and_facts(self):
        m = backup_mod.create(self.cfg, self.out, prune=False)
        target = Path(m["paths"]["out"])
        self.assertTrue((target / backup_mod.MANIFEST).is_file())
        self.assertEqual(m["db"]["generation"], 7)
        self.assertEqual(m["db"]["nav_as_of"], "2026-12-07")
        self.assertEqual(m["db"]["schema_version"], "0049")
        self.assertEqual(m["db"]["quick_check"], "ok")
        names = {a["name"] for a in m["artifacts"]}
        self.assertIn(backup_mod.DB_NAME, names)
        self.assertIn(backup_mod.REPORTS_TAR, names)
        self.assertIn("config/app.yaml", names)
        self.assertFalse(m["paths"]["out_inside_production_volume"])

    def test_manifest_records_image_identity_from_env(self):
        """m08764 §二.3：manifest 必须能记录这份状态包出自哪个镜像。"""
        old = {k: os.environ.get(k) for k in ("FUNDANA_IMAGE", "FUNDANA_IMAGE_ID")}
        os.environ["FUNDANA_IMAGE"] = "fundana:1.0.2.1"
        os.environ["FUNDANA_IMAGE_ID"] = "sha256:7b1e894cb4c8960aa19b1ab75fa979abc1607d16ff0a02c6ebcfc628b5c5624c"
        try:
            m = backup_mod.create(self.cfg, self.out, prune=False)
        finally:
            for k, v in old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        self.assertEqual(m["app"]["image"], "fundana:1.0.2.1")
        self.assertTrue(m["app"]["image_id"].startswith("sha256:7b1e894c"))

    def test_backup_inside_production_volume_is_flagged(self):
        inside = self.root / "var" / "backup"
        m = backup_mod.create(self.cfg, inside, prune=False)
        res = backup_mod.verify(m["paths"]["out"])
        self.assertTrue(m["paths"]["out_inside_production_volume"])
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("backup_inside_production_volume") for p in res["problems"]))

    def test_verify_detects_tampered_artifact(self):
        m = backup_mod.create(self.cfg, self.out, prune=False)
        target = Path(m["paths"]["out"])
        (target / backup_mod.DB_NAME).write_bytes(b"corrupt")
        res = backup_mod.verify(target)
        self.assertFalse(res["ok"])
        self.assertTrue(any("size_mismatch" in p or "sha256_mismatch" in p or "db_unreadable" in p
                            for p in res["problems"]), res["problems"])

    def test_restore_into_isolated_dir(self):
        m = backup_mod.create(self.cfg, self.out, prune=False)
        dest = self.tmp / "restore"
        res = backup_mod.restore(m["paths"]["out"], dest)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["recovery_point"]["generation"], 7)
        self.assertEqual(res["recovery_point"]["nav_as_of"], "2026-12-07")
        self.assertTrue((dest / "var" / "db" / backup_mod.DB_NAME).is_file())
        self.assertTrue((dest / "reports" / "publication_state.json").is_file())
        self.assertGreaterEqual(res["report_files"], 2)

    def test_restore_refuses_existing_target(self):
        m = backup_mod.create(self.cfg, self.out, prune=False)
        dest = self.tmp / "restore2"
        self.assertTrue(backup_mod.restore(m["paths"]["out"], dest)["ok"])
        again = backup_mod.restore(m["paths"]["out"], dest)
        self.assertFalse(again["ok"])
        self.assertEqual(again["stage"], "target_exists")

    def _point(self, rel: str = "runs/20261208T132728-screen/revisions/rev7"):
        (self.reports / ".publication_current").write_text(rel + "\n", encoding="utf-8")

    def test_reports_generation_matches_db(self):
        # 库与产物同一时点：manifest 记下两边代号且判为一致，verify/restore 都放行
        self._point()
        m = backup_mod.create(self.cfg, self.out, prune=False)
        self.assertEqual(m["reports"]["generation"], 7)
        self.assertTrue(m["reports"]["consistent_with_db"])
        res = backup_mod.verify(m["paths"]["out"])
        self.assertTrue(res["ok"], res["problems"])
        r = backup_mod.restore(m["paths"]["out"], self.tmp / "rs-ok")
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["recovery_point"]["reports_generation"], 7)
        self.assertTrue(r["recovery_point"]["reports_consistent"])

    def test_state_tar_carries_freeze_and_state(self):
        """§五：状态包必须含 freeze/ 与 state/，恢复后能解释阈值线与调度位置。"""
        (self.root / "var" / "freeze").mkdir(parents=True)
        (self.root / "var" / "freeze" / "batch.json").write_text('{"n": 1}', encoding="utf-8")
        (self.root / "var" / "state").mkdir(parents=True)
        (self.root / "var" / "state" / "scheduler-heartbeat.json").write_text(
            '{"last_exit": 0}', encoding="utf-8")
        m = backup_mod.create(self.cfg, self.out, prune=False)
        names = {a["name"] for a in m["artifacts"]}
        self.assertIn(backup_mod.STATE_TAR, names)
        r = backup_mod.restore(m["paths"]["out"], self.tmp / "rs-state")
        self.assertTrue(r["ok"], r["problems"])
        self.assertIn("state_extract_s", r)
        self.assertTrue((self.tmp / "rs-state" / "var" / "freeze" / "batch.json").is_file())
        self.assertTrue((self.tmp / "rs-state" / "var" / "state"
                         / "scheduler-heartbeat.json").is_file())

    def test_restore_extracts_raw_tar(self):
        """§八.4：含 raw 的备份必须把 raw 一起解出来，否则恢复库指向不存在的证据。"""
        raw = self.cfg.raw_dir
        (raw / "ab").mkdir(parents=True, exist_ok=True)
        (raw / "ab" / ("ab" + "0" * 62 + ".gz")).write_bytes(b"x" * 32)
        m = backup_mod.create(self.cfg, self.out, prune=False, include_raw=True)
        self.assertIn(backup_mod.RAW_TAR, {a["name"] for a in m["artifacts"]})
        r = backup_mod.restore(m["paths"]["out"], self.tmp / "rs-raw")
        self.assertTrue(r["ok"], r["problems"])
        self.assertEqual(r["raw_files"], 1)
        self.assertGreater(r["raw_bytes"], 0)
        self.assertTrue((self.tmp / "rs-raw" / "var" / "raw" / "ab"
                         / ("ab" + "0" * 62 + ".gz")).is_file())

    def test_empty_raw_tar_after_restore_is_flagged(self):
        """备份声明含 raw 但解出 0 个文件 → 不算可用恢复点。"""
        self.cfg.raw_dir.mkdir(parents=True, exist_ok=True)
        m = backup_mod.create(self.cfg, self.out, prune=False, include_raw=True)
        self.assertIn(backup_mod.RAW_TAR, {a["name"] for a in m["artifacts"]})
        r = backup_mod.restore(m["paths"]["out"], self.tmp / "rs-raw0")
        self.assertFalse(r["ok"])
        self.assertTrue(any(p.startswith("raw_tar_empty_after_restore") for p in r["problems"]),
                        r["problems"])

    def test_no_state_flag_skips_tar(self):
        (self.root / "var" / "freeze").mkdir(parents=True)
        m = backup_mod.create(self.cfg, self.out, prune=False, include_state=False)
        self.assertNotIn(backup_mod.STATE_TAR, {a["name"] for a in m["artifacts"]})

    def test_protected_backup_survives_prune(self):
        """迁移前备份不能被日常保留策略删掉（§五）。"""
        from fundana import backup as B
        roots = []
        for i in range(9):
            d = self.root / ("202612%02dT000000-daily" % (i + 1))
            d.mkdir()
            (d / B.MANIFEST).write_text("{}", encoding="utf-8")
            roots.append(d)
        B.protect(roots[0])
        removed = B.prune_old(self.root, keep_daily=3, keep_weekly=1)
        self.assertNotIn(roots[0].name, removed)
        self.assertTrue(B.is_protected(roots[0]))
        self.assertEqual(len(removed), 5)

    def test_prefixed_label_is_protected_automatically(self):
        from fundana import backup as B
        # 只有 pre-/milestone 前缀自动保护，普通 daily 不保护
        self.assertTrue(B.PRE_PROTECT_PREFIXES)
        self.assertIn("pre-", B.PRE_PROTECT_PREFIXES)

    def test_reports_db_generation_divergence_is_flagged(self):
        # 真实事故形态：库停在 13:19（gen 93），reports 已被 13:28（gen 94）覆盖 →
        # 备份出来是"库旧产物新"，恢复后指针指向 DB 里不存在的发布
        _make_reports(self.reports, publication_id="pub-9", generation=9, revision="rev9")
        self._point("runs/20261208T132728-screen/revisions/rev9")
        m = backup_mod.create(self.cfg, self.out, prune=False)
        self.assertEqual(m["reports"]["generation"], 9)
        self.assertFalse(m["reports"]["consistent_with_db"])
        res = backup_mod.verify(m["paths"]["out"])
        self.assertFalse(res["ok"])
        self.assertTrue(any("reports_db_generation_mismatch" in p or "reports_inconsistent_at_backup" in p
                            for p in res["problems"]), res["problems"])
        r = backup_mod.restore(m["paths"]["out"], self.tmp / "rs-bad")
        self.assertFalse(r["ok"])

    def test_empty_reports_archive_is_invalid(self):
        # reports 目录为空时 tar 里 0 个文件，恢复出来只剩库 → 不能被当恢复点
        import shutil as _sh
        _sh.rmtree(self.reports)
        self.reports.mkdir()
        m = backup_mod.create(self.cfg, self.out, prune=False)
        self.assertFalse(m["valid"], m.get("reports"))
        self.assertEqual(m["reports"]["file_count"], 0)
        res = backup_mod.verify(m["paths"]["out"])
        self.assertFalse(res["ok"])
        self.assertIn("reports_archive_empty: file_count=0", res["problems"])
        self.assertFalse(backup_mod.is_valid(m["paths"]["out"]))

    def test_symlinked_reports_root_is_dereferenced(self):
        # tarfile 不跟随根符号链接：旧实现会把链接本身打进包（243B）并标 valid，
        # 恢复时抛 AbsoluteLinkError。这里要求解引用后按真实文件数记账。
        import shutil as _sh
        real = self.tmp / "reports-real"
        _sh.move(str(self.reports), str(real))
        try:
            os.symlink(str(real), str(self.reports), target_is_directory=True)
        except (OSError, NotImplementedError) as exc:
            self.skipTest("当前环境不允许创建符号链接: %s" % exc)
        m = backup_mod.create(self.cfg, self.out, prune=False)
        self.assertTrue(m["valid"], m.get("reports"))
        self.assertGreaterEqual(m["reports"]["file_count"], 3)
        tar = Path(m["paths"]["out"]) / backup_mod.REPORTS_TAR
        # 不能用 tar 体积当"是否解引用"的代理指标：三个小文件压完也就几百字节。
        # 直接看成员：必须全是普通文件（旧实现会塞进一个指向绝对路径的链接成员）。
        with tarfile.open(tar, "r:gz") as tf:
            members = tf.getmembers()
        self.assertGreaterEqual(len(members), 3, [x.name for x in members])
        links = [x.name for x in members if x.issym() or x.islnk()]
        self.assertEqual(links, [], "tar 里出现链接成员（链接被当成内容）")
        self.assertGreaterEqual(len([x for x in members if x.isfile()]), 3,
                                [x.name for x in members])
        self.assertTrue(all(x.name.split("/")[0] == "reports" for x in members),
                        [x.name for x in members])
        r = backup_mod.restore(m["paths"]["out"], self.tmp / "rs-link")
        self.assertTrue(r["ok"], r.get("problems"))
        self.assertGreaterEqual(r["report_files"], 3)

    def test_prune_keeps_daily_and_weekly(self):
        # 8 份，间隔 7 天 → 8 个 ISO 周。保留 2 份日备份 + 4 个周代表 = 4 份。
        for i in range(8):
            stamp = datetime(2026, 9, 24, 3, 0, tzinfo=CN) + timedelta(days=7 * i)
            backup_mod.create(self.cfg, self.out, prune=False, now=stamp)
        removed = backup_mod.prune_old(self.out, keep_daily=2, keep_weekly=4)
        left = sorted(p.name for p in self.out.iterdir() if p.is_dir())
        self.assertEqual(len(left), 4, (left, removed))
        self.assertIn("20261112T030000", left)      # 最新一份必留
        self.assertIn("20261105T030000", left)      # 次新
        self.assertIn("20261029T030000", left)      # 第 3 个周代表
        self.assertIn("20261022T030000", left)      # 第 4 个周代表
        self.assertNotIn("20261015T030000", left)   # 超出保留窗口

    def test_same_day_backups_all_kept_within_window(self):
        day = datetime(2026, 12, 8, 3, 0, tzinfo=CN)
        names = []
        for label in ("premigrate", "predeploy", None):
            m = backup_mod.create(self.cfg, self.out, prune=False, now=day, label=label)
            names.append(Path(m["paths"]["out"]).name)
        backup_mod.prune_old(self.out, keep_daily=3, keep_weekly=0)
        left = sorted(p.name for p in self.out.iterdir() if p.is_dir())
        self.assertEqual(left, sorted(names))


class VerifyDbTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="vd-"))
        self.root = self.tmp / "app"
        self.root.mkdir()
        self.reports = self.root / "reports"
        self.rev = _make_reports(self.reports)
        self.db = self.root / "var" / "db" / "fundana.db"
        self.db.parent.mkdir(parents=True)
        _make_db(self.db)
        # 指针指向当前 revision
        cur = self.reports / ".publication_current"
        cur.write_text("runs/20261208T132728-screen/revisions/rev7\n", encoding="utf-8")
        self.cfg = _Cfg(self.root, db_path=self.db, report_root=self.reports)
        self.conn = sqlite3.connect(str(self.db))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""CREATE TABLE screen_board_member (run_id TEXT, board TEXT, fcode TEXT)""")
        self.conn.execute("INSERT INTO screen_board_member VALUES ('run-7','bond_stable','000001')")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_clean_state_passes(self):
        res = verify_db(self.cfg, self.conn)
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["generation"], 7)

    def test_pointer_moved_to_other_revision_is_caught(self):
        other = self.reports / "runs" / "20261208T132728-screen" / "revisions" / "rev6"
        other.mkdir(parents=True)
        (other / "validated.json").write_text(json.dumps(
            {"publication_id": "pub-6", "run_id": "run-6", "counts": {}}), encoding="utf-8")
        (self.reports / ".publication_current").write_text(
            "runs/20261208T132728-screen/revisions/rev6\n", encoding="utf-8")
        res = verify_db(self.cfg, self.conn)
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("pointer_vs_state") for p in res["problems"]), res["problems"])
        self.assertTrue(any(p.startswith("db_vs_pointer") for p in res["problems"]), res["problems"])

    def test_generation_mismatch_between_state_and_db(self):
        (self.reports / "publication_state.json").write_text(json.dumps(
            {"generation": 6, "publication_id": "pub-7",
             "revision_path": "runs/20261208T132728-screen/revisions/rev7"}), encoding="utf-8")
        res = verify_db(self.cfg, self.conn)
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("generation_mismatch") for p in res["problems"]),
                        res["problems"])

    def test_board_count_mismatch(self):
        (self.rev / "validated.json").write_text(json.dumps(
            {"publication_id": "pub-7", "run_id": "run-7", "counts": {"bond_stable": 45}}),
            encoding="utf-8")  # DB 里只有 1 只 → count_mismatch
        res = verify_db(self.cfg, self.conn)
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("count_mismatch[bond_stable]") for p in res["problems"]),
                        res["problems"])

class RecoveryTest(unittest.TestCase):
    """F-14：向前重发是唯一被承认的恢复动作，且必须自证历史没被动过。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="rc-"))
        self.db = self.tmp / "fundana.db"
        _make_db(self.db)
        self.conn = sqlite3.connect(str(self.db))
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("""CREATE TABLE screen_run (run_id TEXT PRIMARY KEY, nav_as_of TEXT,
                             metric_as_of TEXT, business_date TEXT)""")
        self.conn.execute("INSERT INTO screen_run VALUES ('run-7','2026-12-07','2026-12-07','2026-12-08')")
        self.conn.execute("CREATE TABLE screen_board_member (run_id TEXT, board TEXT, fcode TEXT)")
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_fingerprint_detects_deleted_row(self):
        from fundana.publish import recovery as R
        before = R.history_fingerprint(self.conn)
        self.conn.execute("DELETE FROM publication WHERE publication_id='pub-7'")
        self.conn.commit()
        after = R.history_fingerprint(self.conn)
        problems = R._diff_history(before, after)
        self.assertTrue(any("history_rows_removed_or_modified" in p for p in problems), problems)

    def test_fingerprint_detects_rewritten_generation(self):
        from fundana.publish import recovery as R
        before = R.history_fingerprint(self.conn)
        self.conn.execute("UPDATE publication SET generation=3 WHERE publication_id='pub-7'")
        self.conn.commit()
        after = R.history_fingerprint(self.conn)
        problems = R._diff_history(before, after)
        self.assertTrue(any("history_rows_removed_or_modified" in p for p in problems), problems)

    def test_forward_append_is_accepted(self):
        from fundana.publish import recovery as R
        before = R.history_fingerprint(self.conn)
        self.conn.execute("INSERT INTO publication (publication_id, run_id, generation,"
                          " created_at, revision_path, manifest_sha256, status)"
                          " VALUES ('pub-8','run-7',8,'2026-12-08T15:00:00+08:00','rev8','sha8','committed')")
        self.conn.commit()
        after = R.history_fingerprint(self.conn)
        self.assertEqual(R._diff_history(before, after), [])

    def test_reused_generation_is_rejected(self):
        from fundana.publish import recovery as R
        before = R.history_fingerprint(self.conn)
        # 删除旧行再插入同号 = 典型的"改 generation 伪造回滚"
        self.conn.execute("DELETE FROM publication WHERE publication_id='pub-7'")
        self.conn.execute("INSERT INTO publication (publication_id, run_id, generation,"
                          " created_at, revision_path, manifest_sha256, status)"
                          " VALUES ('pub-x','run-7',7,'2026-12-08T15:00:00+08:00','revx','shax','committed')")
        self.conn.commit()
        after = R.history_fingerprint(self.conn)
        problems = R._diff_history(before, after)
        self.assertTrue(any("history_rows_removed_or_modified" in p for p in problems), problems)

    def test_compare_reports_drift(self):
        from fundana.publish import recovery as R
        exp = {"nav_as_of": "2026-12-07", "counts": {"bond_stable": 33}, "universe": 8089}
        act = {"nav_as_of": "2026-12-04", "counts": {"bond_stable": 30}, "universe": 8089}
        res = R.compare(exp, act)
        self.assertEqual(res["status"], "drifted")
        self.assertTrue(any("nav_as_of" in d for d in res["diff"]))
        self.assertTrue(any("count[bond_stable]" in d for d in res["diff"]))
        same = R.compare(exp, dict(exp))
        self.assertEqual(same["status"], "matched")
        self.assertEqual(same["diff"], [])

    def test_expected_from_run_reads_db_facts(self):
        from fundana.publish import recovery as R
        self.conn.execute("INSERT INTO screen_board_member VALUES ('run-7','bond_stable','000001')")
        self.conn.commit()
        exp = R.expected_from_run(self.conn, "run-7")
        self.assertEqual(exp["nav_as_of"], "2026-12-07")
        self.assertEqual(exp["source"], "db")

    def test_expected_from_backup_reads_manifest(self):
        from fundana.publish import recovery as R
        bdir = self.tmp / "bk1"
        bdir.mkdir()
        (bdir / "manifest.json").write_text(json.dumps(
            {"db": {"generation": 93, "publication_id": "pub-93",
                    "nav_as_of": "2026-12-04", "schema_version": "0043"}}), encoding="utf-8")
        exp = R.expected_from_backup(bdir)
        self.assertEqual(exp["generation"], 93)
        self.assertEqual(exp["nav_as_of"], "2026-12-04")
        self.assertEqual(exp["source"], "backup")


class LockTest(unittest.TestCase):
    """A5/F-11：互斥要覆盖 scheduler、CLI、一次性容器与残留锁。"""

    def setUp(self):
        from fundana import lock as lock_mod
        self.L = lock_mod
        self.tmp = Path(tempfile.mkdtemp(prefix="lk-"))
        self.conn = sqlite3.connect(str(self.tmp / "l.db"))
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript("""
            CREATE TABLE daily_lock (lock_name TEXT PRIMARY KEY, owner TEXT, run_id TEXT,
                host TEXT, pid INTEGER, acquired_at TEXT, heartbeat_at TEXT,
                ttl_seconds INTEGER, released_at TEXT, fence INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE daily_lock_event (id INTEGER PRIMARY KEY AUTOINCREMENT, lock_name TEXT,
                action TEXT, owner TEXT, run_id TEXT, detail TEXT, at TEXT);
        """)
        self.conn.commit()

    def tearDown(self):
        self.conn.close()
        import shutil
        shutil.rmtree(self.tmp, ignore_errors=True)

    def test_second_holder_is_rejected(self):
        self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=600)
        with self.assertRaises(self.L.LockHeld) as ctx:
            self.L.acquire(self.conn, "daily", run_id="r2", owner="b", ttl=600)
        self.assertEqual(ctx.exception.holder["owner"], "a")

    def test_graceful_release_allows_takeover(self):
        o = self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=600)
        self.assertTrue(self.L.release(self.conn, "daily", o))
        o2 = self.L.acquire(self.conn, "daily", run_id="r2", owner="b", ttl=600)
        self.assertEqual(o2, "b")

    def test_crashed_process_lock_expires_and_is_stolen(self):
        self.L.acquire(self.conn, "daily", run_id="r1", owner="dead", ttl=60)
        # 模拟进程被 kill：不再续期，心跳停在 10 分钟前
        self.conn.execute("UPDATE daily_lock SET heartbeat_at=datetime('now','-600 seconds')")
        self.conn.commit()
        self.assertTrue(self.L.status(self.conn, "daily")["expired"])
        o = self.L.acquire(self.conn, "daily", run_id="r2", owner="alive", ttl=60)
        self.assertEqual(o, "alive")
        actions = [e["action"] for e in self.L.history(self.conn, "daily")]
        self.assertIn("stolen", actions)

    def test_live_long_task_is_not_reaped(self):
        # 长任务持续续期：即使 run 行很老，锁也不能被"僵尸回收"抢走
        o = self.L.acquire(self.conn, "daily", run_id="r1", owner="long", ttl=60)
        self.conn.execute("UPDATE daily_lock SET acquired_at=datetime('now','-6 hours')")
        self.conn.commit()
        self.assertTrue(self.L.heartbeat(self.conn, "daily", o))
        with self.assertRaises(self.L.LockHeld):
            self.L.acquire(self.conn, "daily", run_id="r2", owner="other", ttl=60)

    def test_lost_lock_is_reported_to_heartbeat(self):
        o = self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=60)
        self.conn.execute("UPDATE daily_lock SET owner='b' WHERE lock_name='daily'")
        self.conn.commit()
        self.assertFalse(self.L.heartbeat(self.conn, "daily", o))

    def test_status_exposes_holder_and_run(self):
        self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=600)
        self.L.set_run_id(self.conn, "daily", "run-xyz")
        st = self.L.status(self.conn, "daily")
        self.assertTrue(st["held"])
        self.assertEqual(st["holder"]["run_id"], "run-xyz")
        self.assertFalse(st["expired"])

    def test_force_release_for_manual_recovery(self):
        self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=600)
        self.assertTrue(self.L.force_release(self.conn, "daily", note="ops"))
        self.assertFalse(self.L.is_held(self.conn, "daily"))

    # —— §七.1 fencing：接管之后旧持有者必须失效 ——
    def test_fence_increments_on_takeover(self):
        self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=60)
        self.assertEqual(self.L.status(self.conn, "daily")["holder"]["fence"], 1)
        self.conn.execute("UPDATE daily_lock SET heartbeat_at=datetime('now','-600 seconds')")
        self.conn.commit()
        self.L.acquire(self.conn, "daily", run_id="r2", owner="b", ttl=60)
        self.assertEqual(self.L.status(self.conn, "daily")["holder"]["fence"], 2)

    def test_lease_check_fails_after_takeover(self):
        lease = self.L.Lease(self.conn, "daily", ttl=60, interval=0.2,
                             db_path=str(self.tmp / "l.db"))
        lease.__enter__()
        try:
            self.assertTrue(lease.check())
            self.assertEqual(lease.fence, 1)
            # 另一个进程接管（不同 owner + 更高 fence）
            self.conn.execute("UPDATE daily_lock SET owner='b', fence=2"
                              " WHERE lock_name='daily'")
            self.conn.commit()
            self.assertFalse(lease.check())
            with self.assertRaises(self.L.LockLost):
                lease.require()
        finally:
            lease.__exit__(None, None, None)
        # 旧持有者退出不得释放新持有者
        self.assertEqual(self.L.holder(self.conn, "daily")["owner"], "b")

    def test_lease_beat_advances_without_background_thread(self):
        # L3 回归 + 2026-12-08 隔离演练教训：续期必须走主连接、由调用方显式 beat()。
        # 旧实现用第二条连接做后台心跳，WAL 下会让主连接读快照失效，
        # 主连接下一次写立刻 SQLITE_BUSY（表现为 cross_check / metrics 整段失败）。
        before_threads = threading.active_count()
        lease = self.L.Lease(self.conn, "daily", ttl=60, interval=0.2,
                             db_path=str(self.tmp / "l.db"))
        lease.__enter__()
        try:
            self.assertEqual(threading.active_count(), before_threads)
            self.assertFalse(hasattr(lease, "_thread"))
            first = self.L.holder(self.conn, "daily")["heartbeat_at"]
            time.sleep(1.1)
            self.assertTrue(lease.beat())
            again = self.L.holder(self.conn, "daily")["heartbeat_at"]
            self.assertGreater(again, first)
            self.assertFalse(lease.lost)
            self.assertEqual(lease.beats, 1)
            self.assertEqual(lease.last_beat_at, again)
            self.assertTrue(lease.check())
        finally:
            lease.__exit__(None, None, None)

    def test_lease_beat_rejected_after_takeover(self):
        lease = self.L.Lease(self.conn, "daily", ttl=60, db_path=str(self.tmp / "l.db"))
        lease.__enter__()
        try:
            self.conn.execute("UPDATE daily_lock SET owner='b', fence=2"
                              " WHERE lock_name='daily'")
            self.conn.commit()
            self.assertFalse(lease.beat())
            self.assertTrue(lease.lost)
            self.assertEqual(lease.lost_reason, "heartbeat_rejected")
        finally:
            lease.__exit__(None, None, None)

    def test_set_run_id_with_owner_does_not_touch_new_holder(self):
        self.L.acquire(self.conn, "daily", run_id="r1", owner="a", ttl=60)
        self.conn.execute("UPDATE daily_lock SET owner='b', fence=2, run_id='r2'"
                          " WHERE lock_name='daily'")
        self.conn.commit()
        self.assertFalse(self.L.set_run_id(self.conn, "daily", "r-stale", owner="a"))
        self.assertEqual(self.L.holder(self.conn, "daily")["run_id"], "r2")

class SchedulerBackupTest(unittest.TestCase):
    """F-09 接线：备份没配置要显式记录，配置了但断了要让容器不健康。"""

    def setUp(self):
        import importlib.util
        script = Path(__file__).resolve().parents[1] / "deploy" / "docker" / "scheduler.py"
        spec = importlib.util.spec_from_file_location("sched_bk", script)
        self.mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.mod)
        self.tmp = tempfile.TemporaryDirectory()
        self.mod.HEARTBEAT = Path(self.tmp.name) / "heartbeat.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_daily_argv_marks_auto_trigger(self):
        """§七.6：自动调度必须自报 source=auto，人工补跑默认 manual。"""
        argv = self.mod.daily_argv()
        self.assertIn("--source", argv)
        self.assertEqual(argv[argv.index("--source") + 1], "auto")
        self.assertIn("daily", argv)

    def test_unconfigured_backup_is_skipped_not_faked(self):
        self.mod.BACKUP_DIR = ""
        code, elapsed = self.mod.run_backup("daily")
        self.assertEqual(code, -1)
        self.assertEqual(elapsed, 0.0)

    def test_health_fails_when_backup_never_ran(self):
        self.mod.BACKUP_DIR = str(Path(self.tmp.name) / "bk")
        self.mod.write_heartbeat(slots=["07:30"], next_run=datetime.now().isoformat(),
                                 last_run_at=time.time(), last_exit=0)
        self.assertEqual(self.mod.check_health(), 1)

    def test_health_ok_during_startup_grace(self):
        # §七.5：刚起来、首次备份还没跑完（真规模 20 分钟以上）不能判不健康，
        # 否则 depends_on: service_healthy 会卡死启动。
        self.mod.BACKUP_DIR = str(Path(self.tmp.name) / "bk")
        self.mod.write_heartbeat(slots=["07:30"], next_run=datetime.now().isoformat(),
                                 last_run_at=time.time(), last_exit=0,
                                 started_at=time.time())
        self.assertEqual(self.mod.check_health(), 0)

    def test_health_fails_after_startup_grace_without_backup(self):
        self.mod.BACKUP_DIR = str(Path(self.tmp.name) / "bk")
        self.mod.write_heartbeat(slots=["07:30"], next_run=datetime.now().isoformat(),
                                 last_run_at=time.time(), last_exit=0,
                                 started_at=time.time() - 3 * 3600)
        self.assertEqual(self.mod.check_health(), 1)

    def test_backup_due_is_independent_of_daily_result(self):
        self.mod.BACKUP_DIR = str(Path(self.tmp.name) / "bk")
        self.assertTrue(self.mod.backup_due(None))
        self.assertFalse(self.mod.backup_due(time.time()))
        self.assertTrue(self.mod.backup_due(time.time() - 25 * 3600))
        self.mod.BACKUP_DIR = ""
        self.assertFalse(self.mod.backup_due(None))

    def test_health_fails_when_backup_stale(self):
        self.mod.BACKUP_DIR = str(Path(self.tmp.name) / "bk")
        self.mod.write_heartbeat(slots=["07:30"], next_run=datetime.now().isoformat(),
                                 last_run_at=time.time(), last_exit=0,
                                 last_backup_at=time.time() - 3 * 86400,
                                 last_backup_exit=0)
        self.assertEqual(self.mod.check_health(), 1)

    def test_health_ok_with_fresh_backup(self):
        self.mod.BACKUP_DIR = str(Path(self.tmp.name) / "bk")
        self.mod.write_heartbeat(slots=["07:30"], next_run=datetime.now().isoformat(),
                                 last_run_at=time.time(), last_exit=0,
                                 last_backup_at=time.time(), last_backup_exit=0)
        self.assertEqual(self.mod.check_health(), 0)


class BackupConsistencyBoundaryTest(unittest.TestCase):
    """F-40：备份必须是一个可验证的恢复点，不是一个"打包了两次读取"的目录。

    raw63 的现场：库快照 94、reports 95（备份期间跑了发布），旧实现照样写出
    manifest、照样被 latest() 选中。现在必须在生成时判定、标记、拒绝使用。
    """

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="bk40-"))
        self.root = self.tmp / "app"
        self.root.mkdir()
        (self.root / "config").mkdir()
        for fn in backup_mod.CONFIG_FILES:
            (self.root / "config" / fn).write_text("app: {}\n", encoding="utf-8")
        self.db = self.root / "var" / "db" / "fundana.db"
        self.db.parent.mkdir(parents=True)
        _make_db(self.db)
        self.reports = self.root / "reports"
        _make_reports(self.reports)
        self.cfg = _Cfg(self.root, db_path=self.db, report_root=self.reports)
        self.out = self.tmp / "backups"

    def test_clean_backup_is_valid(self):
        m = backup_mod.create(self.cfg, self.out, prune=False)
        self.assertTrue(m["valid"])
        self.assertEqual(m["consistency"], {"publication_during_backup": False,
                                            "reports_vs_db": True,
                                            "reports_empty": False})
        self.assertTrue(backup_mod.is_valid(Path(m["paths"]["out"])))
        self.assertFalse((Path(m["paths"]["out"]) / backup_mod.FAILED_MARKER).exists())

    def test_publication_during_backup_is_marked_invalid(self):
        orig = backup_mod._copy_db

        def _copy_then_publish(src, dst):
            check = orig(src, dst)
            # 模拟备份期间跑完一轮发布：reports 侧前进到 gen 8
            _make_reports(self.reports, generation=8, publication_id="pub-8", revision="rev8")
            return check

        backup_mod._copy_db = _copy_then_publish
        try:
            m = backup_mod.create(self.cfg, self.out, prune=False)
        finally:
            backup_mod._copy_db = orig
        path = Path(m["paths"]["out"])
        self.assertFalse(m["valid"])
        self.assertTrue(m["consistency"]["publication_during_backup"])
        self.assertTrue((path / backup_mod.FAILED_MARKER).exists())
        self.assertFalse(backup_mod.is_valid(path))
        self.assertIsNone(backup_mod.latest(self.out))
        v = backup_mod.verify(path)
        self.assertFalse(v["ok"])
        self.assertTrue(any(p.startswith("backup_marked_invalid") for p in v["problems"]))
        r = backup_mod.restore(path, self.tmp / "restored")
        self.assertFalse(r["ok"])
        self.assertEqual(r["stage"], "verify")

    def test_invalid_backup_is_never_pruned(self):
        orig = backup_mod._copy_db

        def _copy_then_publish(src, dst):
            check = orig(src, dst)
            _make_reports(self.reports, generation=8, publication_id="pub-8", revision="rev8")
            return check

        backup_mod._copy_db = _copy_then_publish
        try:
            bad = backup_mod.create(self.cfg, self.out, prune=False,
                                    now=datetime(2026, 1, 1, 3, 0, tzinfo=CN))
        finally:
            backup_mod._copy_db = orig
        _make_reports(self.reports, generation=7)
        for day in range(2, 12):     # 再打 10 份正常备份，正常备份只留 7 份
            backup_mod.create(self.cfg, self.out, prune=False,
                              now=datetime(2026, 1, day, 3, 0, tzinfo=CN))
        removed = backup_mod.prune_old(self.out, keep_daily=7, keep_weekly=4)
        bad_name = Path(bad["paths"]["out"]).name
        self.assertNotIn(bad_name, removed)
        self.assertTrue(Path(bad["paths"]["out"]).is_dir())
        self.assertTrue(backup_mod.is_valid(backup_mod.latest(self.out)))

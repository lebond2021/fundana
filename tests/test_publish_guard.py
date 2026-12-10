"""发布守卫测试：发布前自检（precheck）与发布后回读（verify_committed）。"""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from fundana import db
from fundana.publish import commit as commit_mod
from fundana.publish import guard as guard_mod


class StubCfg:
    def __init__(self, root: Path):
        self.app = {"db": {"busy_timeout_ms": 15000, "wal": False}}
        self.root = root
        self.report_root = root / "reports"
        self.report_root.mkdir(parents=True, exist_ok=True)
        self.db_path = root / "t.db"
        self.raw_dir = root / "raw"
        self.freeze_dir = root / "freeze"
        self.code_version = "0.1.0"

    def get(self, *keys, default=None):
        return default


def add_run(conn, run_id="run1", nav_as_of="2026-11-20", status="success",
            metric_as_of=None):
    conn.execute(
        "INSERT INTO screen_run(run_id, profile, config_hash, code_version,"
        " formula_contract, business_date, nav_as_of, metric_as_of, status, created_at)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (run_id, "p", "h", "0.1.0", "fc", nav_as_of, nav_as_of,
         metric_as_of or nav_as_of, status, "2026-11-20T07:30:00+08:00"))
    conn.commit()


def add_picks(conn, run_id="run1", counts=None):
    counts = counts if counts is not None else {"bond_stable": 3, "bond_enhanced": 2}
    rank = 0
    for board, n in counts.items():
        for i in range(n):
            rank += 1
            conn.execute(
                "INSERT INTO screen_pick(run_id, board, rank, fcode, formal_score,"
                " stability_rank, confidence) VALUES(?,?,?,?,?,?,?)",
                (run_id, board, rank, "%06d" % (100000 + rank), 1.0, rank, 0.9))
    conn.commit()


def add_decision(conn, run_id="run1", fcode="100001", style="bond_convertible",
                 layer="L3", passed=0):
    conn.execute(
        "INSERT INTO screen_decision(run_id, fcode, layer_reached, passed,"
        " reason_codes_json, style_code) VALUES(?,?,?,?,?,?)",
        (run_id, fcode, layer, 1 if passed else 0, "[]", style))
    conn.commit()


def make_revision(cfg, run_id="run1", rev_id="rev1", counts=None):
    counts = counts if counts is not None else {"bond_stable": 3, "bond_enhanced": 2}
    rev = cfg.report_root / "runs" / run_id / "revisions" / rev_id
    rev.mkdir(parents=True, exist_ok=True)
    (rev / "summary.md").write_bytes(b"# summary\n")
    files = []
    for p in sorted(rev.rglob("*")):
        if p.is_file() and p.name != "validated.json":
            files.append({"path": p.relative_to(rev).as_posix(),
                          "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
                          "size": p.stat().st_size})
    manifest = {"schema_version": 1, "publication_id": rev_id, "run_id": run_id,
                "gate": {"status": "pass", "blocks": [], "warnings": [], "checks": []},
                "counts": counts, "files": files}
    (rev / "validated.json").write_text(json.dumps(manifest), encoding="utf-8")
    return rev, {"revision_id": rev_id, "revision_path": str(rev), "manifest": manifest}


class GuardBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.cfg = StubCfg(Path(self.tmp.name))
        self.conn = db.connect(self.cfg)
        db.migrate(self.conn)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()


class TestPrecheck(GuardBase):
    def test_healthy_run_passes(self):
        add_run(self.conn)
        add_picks(self.conn)
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["counts"]["bond_stable"], 3)
        self.assertEqual(res["warnings"], [])
        self.assertIsNone(res["duplicate_of"])

    def test_missing_run_blocks(self):
        res = guard_mod.precheck(self.conn, self.cfg, "nope", as_of="2026-11-20")
        self.assertFalse(res["ok"])
        self.assertTrue(any(p.startswith("screen_run_missing") for p in res["problems"]))

    def test_stale_batch_blocks(self):
        add_run(self.conn, nav_as_of="2026-11-19")
        add_picks(self.conn)
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertFalse(res["ok"])
        self.assertTrue(any("as_of_mismatch" in p for p in res["problems"]))

    def test_done_status_is_accepted(self):
        """screen 引擎成功时写 'done'；只认 'success' 会把每轮发布都拦掉。"""
        add_run(self.conn, status="done")
        add_picks(self.conn)
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["problems"], [])

    def test_not_success_blocks(self):
        add_run(self.conn, status="failed")
        add_picks(self.conn)
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertFalse(res["ok"])
        self.assertTrue(any("screen_run_not_success" in p for p in res["problems"]))

    def test_empty_boards_block(self):
        add_run(self.conn)
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertFalse(res["ok"])
        self.assertTrue(any("empty_boards" in p for p in res["problems"]))

    def test_missing_nav_as_of_blocks(self):
        add_run(self.conn, nav_as_of="")
        add_picks(self.conn)
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertFalse(res["ok"])
        self.assertTrue(any("without_nav_as_of" in p for p in res["problems"]))

    def test_duplicate_of_current_warns_only(self):
        add_run(self.conn, run_id="run-old")
        add_picks(self.conn, run_id="run-old")
        rev, built = make_revision(self.cfg, run_id="run-old")
        commit_mod(self.cfg, built, "run-old", self.conn)
        # 新一轮：同样的 as_of、同样的榜单
        add_run(self.conn, run_id="run-new")
        add_picks(self.conn, run_id="run-new")
        res = guard_mod.precheck(self.conn, self.cfg, "run-new", as_of="2026-11-20")
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["duplicate_of"], "run-old")
        self.assertTrue(any("duplicate_of_current" in w for w in res["warnings"]))

    def test_board_zero_but_evaluated_is_warning_only(self):
        """§七.2：候选池被评估过、只是没人过线 = 合法空榜，不拦发布。"""
        add_run(self.conn)
        add_picks(self.conn, counts={"bond_stable": 3})
        add_decision(self.conn, fcode="200001", style="bond_convertible")
        add_decision(self.conn, fcode="200002", style="bond_primary_enhanced")
        res = guard_mod.precheck(self.conn, self.cfg, "run1", as_of="2026-11-20")
        self.assertTrue(res["ok"], res["problems"])
        self.assertTrue(any("formal_board_empty[bond_enhanced]" in w for w in res["warnings"]),
                        res["warnings"])
        self.assertTrue(any("已评估 2 只" in w for w in res["warnings"]), res["warnings"])

    def test_board_zero_without_decisions_after_prev_is_problem(self):
        """上一份发布该榜有货、本轮 0 只且无任何决策 = 该榜计算未执行，必须拦。"""
        add_run(self.conn, run_id="run-old")
        add_picks(self.conn, run_id="run-old")
        _rev, built = make_revision(self.cfg, run_id="run-old")
        commit_mod(self.cfg, built, "run-old", self.conn)
        add_run(self.conn, run_id="run-new")
        add_picks(self.conn, run_id="run-new", counts={"bond_stable": 4})
        add_decision(self.conn, run_id="run-new", fcode="300001", style="bond_core")
        res = guard_mod.precheck(self.conn, self.cfg, "run-new", as_of="2026-11-20")
        self.assertFalse(res["ok"])
        self.assertTrue(any("formal_board_regressed[bond_enhanced]" in p
                            for p in res["problems"]), res["problems"])

    def test_different_picks_not_duplicate(self):
        add_run(self.conn, run_id="run-old")
        add_picks(self.conn, run_id="run-old")
        rev, built = make_revision(self.cfg, run_id="run-old")
        commit_mod(self.cfg, built, "run-old", self.conn)
        add_run(self.conn, run_id="run-new")
        add_picks(self.conn, run_id="run-new", counts={"bond_stable": 4})
        res = guard_mod.precheck(self.conn, self.cfg, "run-new", as_of="2026-11-20")
        self.assertIsNone(res["duplicate_of"])


class TestVerifyCommitted(GuardBase):
    def _committed(self, run_id="run1", rev_id="rev1", counts=None):
        add_run(self.conn, run_id=run_id)
        add_picks(self.conn, run_id=run_id, counts=counts)
        rev, built = make_revision(self.cfg, run_id=run_id, rev_id=rev_id, counts=counts)
        commit_mod(self.cfg, built, run_id, self.conn)
        return rev, built

    def test_ok_after_commit(self):
        rev, built = self._committed()
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1",
                                         revision_id=built["revision_id"])
        self.assertTrue(res["ok"], res["problems"])
        self.assertEqual(res["generation"], 1)
        self.assertEqual(res["publication_id"], "rev1")
        self.assertIn(res["pointer_kind"], ("symlink", "file"))
        self.assertEqual(Path(res["revision"]).resolve(), rev.resolve())

    def test_count_mismatch_detected(self):
        rev, built = self._committed()
        # 篡改 validated.json 的 board 计数，模拟"发出去的与库里的不一致"
        manifest = json.loads((rev / "validated.json").read_text(encoding="utf-8"))
        manifest["counts"]["bond_stable"] = 9
        (rev / "validated.json").write_text(json.dumps(manifest), encoding="utf-8")
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1",
                                         revision_id=built["revision_id"])
        self.assertFalse(res["ok"])
        self.assertTrue(any("count_mismatch[bond_stable]" in p for p in res["problems"]))

    def test_all_boards_are_compared(self):
        """新增榜（core/core10/long/rookie/watch）也要比对：常量表漏项曾把
        五张榜当成 validated=0，每轮发布都被判 count_mismatch。"""
        from fundana.screen import thresholds as T
        self.assertEqual(tuple(guard_mod.BOARDS), tuple(T.ALL_BOARDS))
        counts = {b: 1 for b in T.ALL_BOARDS}
        rev, built = self._committed(counts=counts)
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1",
                                         revision_id=built["revision_id"])
        self.assertTrue(res["ok"], res["problems"])

    def test_manifest_missing_board_is_detected(self):
        """清单里少写一个榜也要报，不能因为常量表没这一项就跳过。"""
        from fundana.screen import thresholds as T
        counts = {b: 1 for b in T.ALL_BOARDS}
        rev, built = self._committed(counts=counts)
        manifest = json.loads((rev / "validated.json").read_text(encoding="utf-8"))
        manifest["counts"].pop("bond_watch")
        (rev / "validated.json").write_text(json.dumps(manifest), encoding="utf-8")
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1",
                                         revision_id=built["revision_id"])
        self.assertFalse(res["ok"])
        self.assertTrue(any("count_mismatch[bond_watch]" in p for p in res["problems"]))

    def test_run_mismatch_detected(self):
        rev, built = self._committed()
        res = guard_mod.verify_committed(self.conn, self.cfg, "other-run",
                                         revision_id=built["revision_id"])
        self.assertFalse(res["ok"])
        self.assertTrue(any("manifest_run_mismatch" in p for p in res["problems"]))

    def test_pointer_elsewhere_detected(self):
        rev, built = self._committed()
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1", revision_id="rev9")
        self.assertFalse(res["ok"])
        self.assertTrue(any("pointer_points_elsewhere" in p for p in res["problems"]))

    def test_missing_pointer_detected(self):
        add_run(self.conn)
        add_picks(self.conn)
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1")
        self.assertFalse(res["ok"])
        self.assertTrue(any("pointer_unreadable" in p for p in res["problems"]))
        self.assertIsNone(res["revision"])

    def test_generation_mismatch_detected(self):
        self._committed()
        state_path = self.cfg.report_root / "publication_state.json"
        state = json.loads(state_path.read_text(encoding="utf-8"))
        state["generation"] = 7
        state_path.write_text(json.dumps(state), encoding="utf-8")
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1")
        self.assertFalse(res["ok"])
        self.assertTrue(any("generation_mismatch" in p for p in res["problems"]))

    def test_missing_publication_state_detected(self):
        self._committed()
        (self.cfg.report_root / "publication_state.json").unlink()
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1")
        self.assertFalse(res["ok"])
        self.assertTrue(any("publication_state_missing" in p for p in res["problems"]))

    def test_nav_as_of_mismatch_detected(self):
        self._committed()
        self.conn.execute("UPDATE screen_run SET nav_as_of='2026-11-18' WHERE run_id='run1'")
        self.conn.commit()
        res = guard_mod.verify_committed(self.conn, self.cfg, "run1")
        self.assertFalse(res["ok"])
        self.assertTrue(any("publication_nav_as_of_mismatch" in p for p in res["problems"]))


if __name__ == "__main__":
    unittest.main()

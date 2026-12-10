"""向前重发：唯一被承认的发布恢复动作（F-14）。

第四阶段演练证明了三件事：
  * 只改符号链接 → `verify` 仍 ok，DB/state/指针三方对不上；
  * 改 state 的 generation → generation_mismatch；
  * 追加一行 publication → 主键/唯一性直接冲突。

所以恢复只有一条路：**用当前库重建成一个新 generation 向前发**，旧行一条不动。
代价是"重建不等于字节复制"：产物按当前数据重算，可能和当初归档的 revision
有差异。因此每次向前重发都必须记录期望值、实际值和差异，并把"历史有没有被
改过"作为硬证据写下来，而不是口头保证。
"""
from __future__ import annotations

import hashlib
import json
import shutil
import uuid
from pathlib import Path
from typing import Any

from .. import db as db_mod
from .. import runcontext
from . import builder, commit as commit_mod, guard

RECOVERY_TABLE = "publication_recovery"


class RecoveryError(RuntimeError):
    pass


# ── 历史指纹 ────────────────────────────────────────────────────────────
def history_fingerprint(conn) -> dict[str, Any]:
    """把"历史发布"压成一个指纹：行数、代号集合、每行 (id, gen, run, nav)。"""
    rows = conn.execute(
        "SELECT publication_id, generation, run_id, nav_as_of, metric_as_of, status, revision_path"
        " FROM publication ORDER BY generation").fetchall()
    items = [[r["publication_id"], r["generation"], r["run_id"], r["nav_as_of"],
              r["metric_as_of"], r["status"], r["revision_path"]] for r in rows]
    blob = json.dumps(items, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return {"rows": len(items), "max_generation": max((r[1] or 0) for r in items) if items else 0,
            "sha256": hashlib.sha256(blob).hexdigest(), "items": items}


def _diff_history(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """旧行必须一字不差；只允许"多出新的最大 generation"这一种变化。"""
    problems: list[str] = []
    old = {tuple(x) for x in before["items"]}
    new = {tuple(x) for x in after["items"]}
    if not old.issubset(new):
        missing = sorted(old - new)[:3]
        problems.append("history_rows_removed_or_modified: %s" % missing)
    added = sorted(new - old)
    if len(added) > 1:
        problems.append("history_rows_added_too_many: %s" % (added[:3],))
    if added and (added[0][1] or 0) <= before["max_generation"]:
        problems.append("history_generation_reused: new=%s max_before=%s"
                        % (added[0][1], before["max_generation"]))
    return problems


# ── 期望值 ──────────────────────────────────────────────────────────────
def expected_from_run(conn, run_id: str) -> dict[str, Any]:
    """从库里取"这一轮本该是什么样"：净值日、指标日、各榜数量、池规模。"""
    run = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    if not run:
        raise RecoveryError("screen_run 不存在: %s" % run_id)
    counts: dict[str, int] = {}
    try:
        from ..screen import thresholds as T
        boards = list(T.ALL_BOARDS)
    except Exception:                                   # noqa: BLE001
        boards = []
    for board in boards:
        try:
            counts[board] = conn.execute(
                "SELECT COUNT(*) FROM screen_board_member WHERE run_id=? AND board=?",
                (run_id, board)).fetchone()[0]
        except Exception:                               # noqa: BLE001
            pass
    ctx = runcontext.load_by_run(conn, run_id)
    return {"run_id": run_id, "nav_as_of": run["nav_as_of"],
            "metric_as_of": run["metric_as_of"], "counts": counts,
            "universe": (ctx or {}).get("universe_size"),
            "context_id": (ctx or {}).get("context_id"),
            "source": "db"}


def expected_from_backup(path) -> dict[str, Any]:
    """从备份 manifest 读"当时发布成什么样"（DB 快照事实，不是产物字节）。"""
    path = Path(path)
    mpath = path / "manifest.json" if path.is_dir() else path
    if not mpath.is_file():
        raise RecoveryError("备份 manifest 不存在: %s" % mpath)
    m = json.loads(mpath.read_text(encoding="utf-8"))
    db = m.get("db") or {}
    return {"generation": db.get("generation"), "publication_id": db.get("publication_id"),
            "nav_as_of": db.get("nav_as_of"), "schema_version": db.get("schema_version"),
            "counts": {}, "source": "backup", "backup": str(path)}


# ── 比较 ────────────────────────────────────────────────────────────────
def compare(expected: dict[str, Any], actual: dict[str, Any]) -> dict[str, Any]:
    diff: list[str] = []
    for key in ("nav_as_of", "metric_as_of"):
        e, a = expected.get(key), actual.get(key)
        if e and a and e != a:
            diff.append("%s: expected=%s actual=%s" % (key, e, a))
    ec, ac = expected.get("counts") or {}, actual.get("counts") or {}
    for board, n in ec.items():
        if board in ac and ac[board] != n:
            diff.append("count[%s]: expected=%s actual=%s" % (board, n, ac[board]))
    if expected.get("universe") and actual.get("universe")             and expected["universe"] != actual["universe"]:
        diff.append("universe: expected=%s actual=%s"
                    % (expected["universe"], actual["universe"]))
    return {"status": "drifted" if diff else "matched", "diff": diff}


# ── 主流程 ──────────────────────────────────────────────────────────────
def forward_republish(cfg, conn, *, run_id: str, expect: dict[str, Any] | None = None,
                      allow_older: bool = True, dry_run: bool = False,
                      note: str | None = None) -> dict[str, Any]:
    """用当前库重建并向前发一个新 generation；旧发布行一条不动。

    expect 为空时以库内该 run 的事实为期望（"重建应还原同一轮筛选结果"）；
    传备份 manifest 的期望则是"恢复到这个数据点"，此时 nav_as_of 差异会被记为 drift。
    """
    # §七.1：向前重发同样是"写发布"，必须与日更互斥。锁被占用时宁可拒绝，
    # 也不要在别人跑到一半时插一个新 generation。
    from .. import lock as lock_mod
    lease = lock_mod.Lease(conn, lock_mod.DAILY_LOCK, run_id=run_id)
    try:
        lease.__enter__()
    except lock_mod.LockHeld as exc:
        return {"ok": False, "status": "locked_out", "error": str(exc),
                "holder": exc.holder, "expected": None, "actual": None, "diff": []}
    try:
        return _forward(cfg, conn, run_id=run_id, expect=expect, allow_older=allow_older,
                        dry_run=dry_run, note=note, lease=lease)
    finally:
        lease.__exit__(None, None, None)


def _forward(cfg, conn, *, run_id: str, expect: dict[str, Any] | None = None,
             allow_older: bool = True, dry_run: bool = False,
             note: str | None = None, lease=None) -> dict[str, Any]:
    before = history_fingerprint(conn)
    exp = expect or expected_from_run(conn, run_id)
    rec_id = uuid.uuid4().hex
    at = db_mod.now_iso()

    built = builder.build(conn, cfg, run_id)
    run_row = conn.execute("SELECT nav_as_of, metric_as_of FROM screen_run WHERE run_id=?",
                           (run_id,)).fetchone()
    actual = {"run_id": run_id,
              "nav_as_of": run_row["nav_as_of"] if run_row else None,
              "metric_as_of": run_row["metric_as_of"] if run_row else None,
              "counts": built["manifest"].get("counts") or {},
              "universe": (runcontext.load_by_run(conn, run_id) or {}).get("universe_size"),
              "revision_id": built.get("revision_id"),
              "revision_path": built.get("revision_path")}
    cmp = compare(exp, actual)

    if dry_run:
        rev = Path(cfg.report_root) / str(built.get("revision_path") or "")
        if rev.is_dir():
            shutil.rmtree(rev, ignore_errors=True)
        _record(conn, rec_id, at, run_id, before["max_generation"], None,
                built.get("revision_id"), None, "dry_run", True, exp, actual, cmp["diff"], note)
        return {"ok": True, "dry_run": True, "status": "dry_run", "expected": exp,
                "actual": actual, "diff": cmp["diff"], "history": before}

    try:
        if lease is not None:
            lease.require()
        out = commit_mod.commit(cfg, built, run_id, conn, allow_older=allow_older,
                                guard=(lease.check if lease is not None else None))
    except Exception as exc:                            # noqa: BLE001
        after = history_fingerprint(conn)
        problems = _diff_history(before, after)
        _record(conn, rec_id, at, run_id, before["max_generation"], None,
                built.get("revision_id"), None, "failed", not problems, exp, actual,
                cmp["diff"], ("%s: %s" % (type(exc).__name__, exc)) + (("; " + note) if note else ""))
        return {"ok": False, "status": "failed", "error": str(exc), "expected": exp,
                "actual": actual, "diff": cmp["diff"], "history_intact": not problems,
                "history_problems": problems}

    after = history_fingerprint(conn)
    problems = _diff_history(before, after)
    status = cmp["status"] if not problems else "drifted"
    if problems:
        cmp["diff"].extend(problems)
    _record(conn, rec_id, at, run_id, before["max_generation"], out.get("generation"),
            built.get("revision_id"), out.get("publication_id"), status, not problems,
            exp, actual, cmp["diff"], note)
    return {"ok": not problems, "status": status, "recovery_id": rec_id,
            "generation": out.get("generation"), "publication_id": out.get("publication_id"),
            "revision": built.get("revision_path"), "expected": exp, "actual": actual,
            "diff": cmp["diff"], "history_intact": not problems,
            "history_problems": problems}


def _record(conn, rec_id, at, run_id, from_gen, to_gen, revision_id, publication_id,
            status, intact, expected, actual, diff, note):
    try:
        conn.execute(
            "INSERT INTO publication_recovery (recovery_id, at, run_id, from_generation,"
            " to_generation, revision_id, publication_id, status, history_intact,"
            " expected_json, actual_json, diff_json, note)"
            " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (rec_id, at, run_id, from_gen, to_gen, revision_id, publication_id, status,
             1 if intact else 0, json.dumps(expected, ensure_ascii=False),
             json.dumps(actual, ensure_ascii=False), json.dumps(diff, ensure_ascii=False), note))
        conn.commit()
    except Exception:                                    # noqa: BLE001 - 旧库无表
        pass


def recoveries(conn, *, run_id: str | None = None, limit: int = 50) -> list[dict[str, Any]]:
    sql = "SELECT * FROM publication_recovery"
    params: list[Any] = []
    if run_id:
        sql += " WHERE run_id=?"
        params.append(run_id)
    sql += " ORDER BY at DESC LIMIT ?"
    params.append(limit)
    try:
        return [dict(r) for r in conn.execute(sql, params)]
    except Exception:                                    # noqa: BLE001
        return []


def recovery_guard(cfg, conn, *, run_id: str) -> dict[str, Any]:
    """上线前自检：当前发布是否自洽、是否已有一次成功的向前重发记录。"""
    files = guard.verify_committed(conn, cfg, run_id) if run_id else {"ok": False}
    recs = recoveries(conn, run_id=run_id, limit=1)
    return {"verify": files, "last_recovery": recs[0] if recs else None,
            "ok": bool(files.get("ok")) and bool(recs)}

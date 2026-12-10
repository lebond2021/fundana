"""发布校验：symlink 不逃逸、manifest 逐文件 SHA256 与 size 一致、schema_version 合法。"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from . import pointer as pointer_mod


class PublicationError(RuntimeError):
    pass


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def current_revision(cfg) -> Path:
    """解析当前发布指针。

    指针有两种合法形态（见 publish/pointer.py）：目录符号链接（POSIX 与开了
    开发者模式的 Windows）和同名文本指针（无符号链接权限的原生 Windows）。
    两者的校验口径必须一致，否则 publish 成功而 verify 失败。
    """
    root = Path(cfg.report_root).resolve()
    name = cfg.get("publish", "commit_pointer", default=".publication_current")
    try:
        return pointer_mod.read(root, name)
    except pointer_mod.PointerError as exc:
        raise PublicationError(str(exc)) from exc


def verify(cfg, full: bool = True) -> dict[str, Any]:
    rev = current_revision(cfg)
    manifest_path = rev / "validated.json"
    if not manifest_path.exists():
        raise PublicationError("validated.json 缺失")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("schema_version") != 1:
        raise PublicationError("schema_version 非法: %r" % manifest.get("schema_version"))
    problems: list[str] = []
    checked = 0
    # full=True 校验 SHA256；full=False（--fast）仍逐文件校验存在性与大小，
    # 只是跳过哈希，避免"fast 模式 checked=0"这种假通过。
    for entry in manifest.get("files", []):
        rel = entry["path"]
        if rel.startswith("/") or ".." in Path(rel).parts:
            problems.append("路径非法: %s" % rel)
            continue
        path = rev / rel
        if not path.exists():
            problems.append("文件缺失: %s" % rel)
            continue
        if path.stat().st_size != entry["size"]:
            problems.append("大小不符: %s" % rel)
        if full and _sha256(path) != entry["sha256"]:
            problems.append("SHA256 不符: %s" % rel)
        checked += 1
    # §16.8 门禁结果必须随 revision 一起冻结；blocked 的 revision 不允许成为 current
    gate = manifest.get("gate")
    if not isinstance(gate, dict):
        problems.append("validated.json 缺少 gate 段")
    else:
        if gate.get("status") not in ("pass", "warning"):
            problems.append("gate 状态非法: %r" % gate.get("status"))
        if gate.get("status") == "blocked":
            problems.append("gate 判定为 blocked，不应成为 current")
    return {"ok": not problems, "revision": str(rev), "checked": checked,
            "publication_id": manifest.get("publication_id"), "problems": problems,
            "gate": (gate or {}).get("status"), "counts": manifest.get("counts")}


def verify_db(cfg, conn) -> dict[str, Any]:
    """DB、指针、revision、state 四方联合校验（F-13）。

    只校验文件（旧 verify）会漏掉最危险的一类事故：文件完好，但指针指向
    别的 revision、或 DB 里的 generation 与 state 不一致。这里把四个来源
    拉到一起比对，任何一个对不上都算失败。

    顺序：指针 → revision 目录 → validated.json → publication_state.json → DB。
    """
    root = Path(cfg.report_root).resolve()
    problems: list[str] = []
    rev = current_revision(cfg)
    manifest_path = rev / "validated.json"
    if not manifest_path.exists():
        return {"ok": False, "revision": str(rev), "problems": ["validated.json 缺失"],
                "sources": {}}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    state_path = root / "publication_state.json"
    state: dict[str, Any] = {}
    if not state_path.is_file():
        problems.append("publication_state_missing: %s" % state_path)
    else:
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            problems.append("publication_state_invalid: %s" % exc)

    pid = manifest.get("publication_id")
    if state and state.get("publication_id") and pid and state["publication_id"] != pid:
        problems.append("pointer_vs_state: 指针 revision %s != state %s"
                        % (pid, state["publication_id"]))
    rel_state = state.get("revision_path")
    if rel_state:
        try:
            if (root / rel_state).resolve() != rev:
                problems.append("pointer_points_elsewhere: 指针 %s != state %s"
                                % (rev, (root / rel_state).resolve()))
        except OSError as exc:
            problems.append("pointer_path_error: %s" % exc)

    row = conn.execute(
        "SELECT * FROM publication ORDER BY generation DESC, created_at DESC LIMIT 1").fetchone()
    db = dict(row) if row else {}
    if not db:
        problems.append("db_publication_missing: 库里没有任何 publication 行")
    else:
        if db.get("status") != "committed":
            problems.append("db_status_not_committed: %r" % db.get("status"))
        if pid and db.get("publication_id") != pid:
            problems.append("db_vs_pointer: DB 最新 %s != 指针 %s"
                            % (db.get("publication_id"), pid))
        if state and db.get("generation") is not None and state.get("generation") is not None                 and int(db["generation"]) != int(state["generation"]):
            problems.append("generation_mismatch: DB %s != state %s"
                            % (db["generation"], state["generation"]))
        if db.get("revision_path") and rel_state and db["revision_path"] != rel_state:
            problems.append("revision_path_mismatch: DB %s != state %s"
                            % (db["revision_path"], rel_state))
        if db.get("run_id") and manifest.get("run_id") and db["run_id"] != manifest["run_id"]:
            problems.append("run_mismatch: DB %s != manifest %s"
                            % (db["run_id"], manifest["run_id"]))

    counts_manifest = manifest.get("counts") or {}
    counts_db = {}
    if db.get("run_id"):
        try:
            counts_db = _board_counts(conn, db["run_id"])
        except Exception as exc:                       # noqa: BLE001 - 旧库缺表
            problems.append("board_counts_unavailable: %s" % exc)
    for board, n in counts_manifest.items():
        if board in counts_db and counts_db[board] != n:
            problems.append("count_mismatch[%s]: manifest=%s db=%s" % (board, n, counts_db[board]))

    return {"ok": not problems, "revision": str(rev), "publication_id": pid,
            "generation": db.get("generation"), "problems": problems,
            "sources": {"manifest": {"publication_id": pid, "run_id": manifest.get("run_id"),
                                     "counts": counts_manifest},
                        "state": state,
                        "db": {k: db.get(k) for k in
                               ("publication_id", "run_id", "generation", "revision_path",
                                "status", "nav_as_of", "metric_as_of")},
                        "db_counts": counts_db}}


def _board_counts(conn, run_id: str) -> dict[str, int]:
    from ..screen import thresholds as T
    out: dict[str, int] = {}
    for board in T.ALL_BOARDS:
        try:
            out[board] = conn.execute(
                "SELECT COUNT(*) FROM screen_board_member WHERE run_id=? AND board=?",
                (run_id, board)).fetchone()[0]
        except Exception:                              # noqa: BLE001 - 缺表
            return out
    return out

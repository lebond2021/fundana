"""发布守卫（P0-3）：提交前后各一道，核对「发布出去的东西 == 库里算出来的东西」。

已有两道门禁只判「能不能发」：
* gate.evaluate() 判定 blocked → commit() 抛 PublicationBlocked，旧 publication 继续对外；
* check_nav_asof_monotonic() 禁止旧 as_of 覆盖新 as_of。

2026-11-03 的事故属于第三类：screen 阶段失败、run 却标 success，对外仍指向旧报告，
从头到尾没有任何一处回读当前发布的 revision 并与库内数据比对。本模块补两道：

1. precheck() 发布前：本次要发的 screen_run 与 as_of 一致、状态为 success、榜单非空；
   若与当前 publication 的榜单完全相同，只记 warning（可能是同日修正，不能拦）。
2. verify_committed() 发布后：回读指针 → validated.json，比对 board 计数、run_id、
   publication 行与 publication_state.json 的 generation；不一致返回 ok=False，
   由 daily 把本次 run 标 failed（报告已切换，回滚比重建更危险，所以只显式报错）。

两个函数都只读数据库与文件，不做任何写入，可以在任何阶段重复调用。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..screen import thresholds as screen_thresholds
from . import emptycheck
from . import pointer as pointer_mod

# 榜单全集只有一个来源（screen/thresholds.ALL_BOARDS）。这里曾经手抄成
# ("bond_stable", "bond_enhanced", "bond_locked") 三项，导致 core/core10/long/
# rookie/watch 五个榜在 verify 里被当成「validated=0」，每轮发布都被判 count_mismatch。
BOARDS = tuple(screen_thresholds.ALL_BOARDS)
# 正式榜：只有它们能证明"本轮正式筛选真的算出了东西"。其余榜单是观察/锁定/
# 历史结转，可以非空，但不能作为发布依据（B2 / F-12）。
FORMAL_BOARDS = tuple(screen_thresholds.FORMAL_BOARDS)


class PublishGuardError(RuntimeError):
    """发布前自检不通过（不应该发出去）。"""

    def __init__(self, report: dict[str, Any]):
        self.report = report
        problems = report.get("problems") or []
        super().__init__("publish_guard_precheck_failed: " + "; ".join(problems))


def _board_counts(conn, run_id: str) -> dict[str, int]:
    rows = conn.execute(
        "SELECT board, COUNT(*) AS c FROM screen_pick WHERE run_id=? GROUP BY board",
        (run_id,)).fetchall()
    counts = {b: 0 for b in BOARDS}
    for r in rows:
        board, n = (r["board"], r["c"]) if hasattr(r, "keys") else (r[0], r[1])
        counts[board] = n
    return counts


def _board_codes(conn, run_id: str) -> dict[str, tuple[str, ...]]:
    rows = conn.execute(
        "SELECT board, fcode FROM screen_pick WHERE run_id=? ORDER BY board, fcode",
        (run_id,)).fetchall()
    out: dict[str, list[str]] = {b: [] for b in BOARDS}
    for r in rows:
        board, fcode = (r["board"], r["fcode"]) if hasattr(r, "keys") else (r[0], r[1])
        out.setdefault(board, []).append(fcode)
    return {b: tuple(v) for b, v in out.items()}


def _current_publication(conn) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT publication_id, run_id, generation, revision_path, nav_as_of, metric_as_of"
        " FROM publication ORDER BY generation DESC LIMIT 1").fetchone()
    return dict(row) if row else None


def _run_row(conn, run_id: str) -> dict[str, Any] | None:
    row = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    return dict(row) if row else None


def _board_scope_counts(conn, run_id: str) -> dict[str, int] | None:
    """每个正式榜"被评估过多少只"——只用于区分合法空榜与计算未执行。"""
    from ..screen import thresholds as T
    enhanced = tuple(T.ENHANCED_STYLES or ())
    marks = ",".join("?" * len(enhanced)) if enhanced else "''"
    out = {"bond_stable": 0, "bond_enhanced": 0, "bond_locked": 0}
    cols = {r[1] for r in conn.execute("PRAGMA table_info(screen_decision)")}
    if "style_code" not in cols:
        # 老库/测试桩没有 style_code：作用域不可判定，返回 None 让调用方降级为
        # 普通 warning——把"未知"当成"未评估"会误拦发布。
        return None
    row = conn.execute(
        "SELECT SUM(CASE WHEN style_code IS NULL OR style_code NOT IN (%s) THEN 1 ELSE 0 END),"
        " SUM(CASE WHEN style_code IN (%s) THEN 1 ELSE 0 END)"
        " FROM screen_decision WHERE run_id=?" % (marks, marks),
        tuple(enhanced) + tuple(enhanced) + (run_id,)).fetchone()
    if row:
        out["bond_stable"] = int(row[0] or 0)
        out["bond_enhanced"] = int(row[1] or 0)
    if "layer_reached" not in cols:
        return None
    row = conn.execute(
        "SELECT COUNT(*) FROM screen_decision WHERE run_id=? AND layer_reached='L2'",
        (run_id,)).fetchone()
    out["bond_locked"] = int(row[0] or 0) if row else 0
    return out


def precheck(conn, cfg, run_id: str, as_of: str | None = None) -> dict[str, Any]:
    """发布前自检。ok=False 表示不该发布；warnings 只做记录。"""
    problems: list[str] = []
    warnings: list[str] = []
    run = _run_row(conn, run_id)
    if run is None:
        return {"ok": False, "problems": ["screen_run_missing: %s" % run_id],
                "warnings": [], "counts": {}, "as_of": as_of, "duplicate_of": None,
                "run_id": run_id}

    nav_as_of = (run.get("nav_as_of") or "")[:10]
    if not nav_as_of:
        problems.append("screen_run_without_nav_as_of: %s" % run_id)
    elif as_of and nav_as_of != str(as_of)[:10]:
        # 拿旧批次冒充新发布：日报写的是 as_of，榜单却是上一轮冻结的
        problems.append("as_of_mismatch: screen_run nav_as_of=%s != as_of=%s"
                        % (nav_as_of, str(as_of)[:10]))
    # screen 引擎成功时写的是 status='done'（engine.py 的 run_screen 收尾），
    # 早期手工补跑写 'success'。只认 'success' 会让每一轮发布都被自家门禁拦下——
    # 2026-11-20 到 12-04 连续两周无发布就是这个原因，所以两种都接受，
    # 但仍然拒绝 running/failed/空状态。
    status = (run.get("status") or "").lower()
    if status not in ("success", "done"):
        problems.append("screen_run_not_success: status=%s" % (status or "?"))

    counts = _board_counts(conn, run_id)
    formal_counts = {b: int(counts.get(b, 0) or 0) for b in FORMAL_BOARDS}
    formal_total = sum(formal_counts.values())
    empty = None
    # B2 / F-12：判据是「正式榜为空」，不是「所有榜单都为空」。
    # 旧写法 sum(counts.values())==0 让 bond_watch=100 / bond_locked=12 这类
    # 非正式榜把 formal=0 的系统异常盖住，precheck 直接 ok=True。
    if formal_total == 0:
        # P1-02：空榜不是一种故障，而是五类。归因写进 problems 与返回值，
        # 让看门狗/health 能区分"业务上确实没有合格基金"和"上下文/数据坏了"。
        empty = emptycheck.classify(conn, run_id, cfg, formal_only=True)
        problems.append("empty_boards: class=%s formal=%s non_formal=%s %s"
                        % (empty.get("class"), empty.get("formal_picks"),
                           empty.get("non_formal_picks"), empty.get("detail") or ""))
    else:
        # 正式榜整体非空，但某个正式榜单独为 0。§七.2：不能一律当合法空榜——
        # 合法空榜 = 候选池被评估过、只是没人过线；计算失败/漏跑 = 连决策都没有。
        # 判据：该榜作用域内的 screen_decision 行数 + 上一份已发布榜单里该榜的只数。
        scope = _board_scope_counts(conn, run_id)
        prev_run = None
        cur_pub = _current_publication(conn)
        if cur_pub and cur_pub.get("run_id") and cur_pub["run_id"] != run_id:
            prev_run = cur_pub["run_id"]
        prev_counts = _board_counts(conn, prev_run) if prev_run else {}
        for board, n in sorted(formal_counts.items()):
            if n:
                continue
            if scope is None:
                warnings.append("formal_board_empty[%s]: 该榜 0 只（决策表缺 style_code，"
                                "无法判定是合法空榜还是漏跑；另一侧正式榜 %d 只）"
                                % (board, formal_total))
                continue
            evaluated = int(scope.get(board, 0) or 0)
            before = int(prev_counts.get(board, 0) or 0)
            if evaluated == 0 and before > 0:
                problems.append("formal_board_regressed[%s]: 上一份发布该榜 %d 只，"
                                "本轮 0 只且无任何决策记录（疑似该榜计算未执行）"
                                % (board, before))
            elif evaluated == 0:
                warnings.append("formal_board_unevaluated[%s]: 该榜 0 只且无决策记录，"
                                "候选池可能为空（另一侧正式榜 %d 只）"
                                % (board, formal_total))
            else:
                warnings.append("formal_board_empty[%s]: 已评估 %d 只、无一入选"
                                "（合法空榜；另一侧正式榜 %d 只）"
                                % (board, evaluated, formal_total))

    current = _current_publication(conn)
    duplicate_of = None
    if current and current.get("run_id") and current["run_id"] != run_id:
        if (current.get("nav_as_of") or "")[:10] == nav_as_of:
            if _board_codes(conn, current["run_id"]) == _board_codes(conn, run_id):
                duplicate_of = current["run_id"]
                warnings.append(
                    "duplicate_of_current: 与 generation %s（run %s）榜单完全相同，"
                    "仅当指标/报告内容有修正才需要重发"
                    % (current.get("generation"), current["run_id"]))

    return {"ok": not problems, "problems": problems, "warnings": warnings,
            "counts": counts, "formal_counts": formal_counts,
            "formal_total": formal_total, "as_of": nav_as_of,
            "duplicate_of": duplicate_of, "run_id": run_id, "empty": empty}


def _read_manifest(rev: Path) -> tuple[dict[str, Any] | None, str | None]:
    path = rev / "validated.json"
    if not path.is_file():
        return None, "validated_json_missing: %s" % path
    try:
        return json.loads(path.read_text(encoding="utf-8")), None
    except (json.JSONDecodeError, OSError) as exc:
        return None, "validated_json_unreadable: %s" % exc


def verify_committed(conn, cfg, run_id: str,
                     revision_id: str | None = None) -> dict[str, Any]:
    """发布后回读：当前指针指向的 revision 必须就是本次要发的那份，且与库内一致。"""
    problems: list[str] = []
    root = Path(cfg.report_root).resolve()
    name = cfg.get("publish", "commit_pointer", default=".publication_current")
    pointer_kind = pointer_mod.kind(root, name)

    try:
        rev = pointer_mod.read(root, name)
    except pointer_mod.PointerError as exc:
        return {"ok": False, "problems": ["pointer_unreadable: %s" % exc],
                "pointer_kind": pointer_kind, "revision": None, "generation": None,
                "publication_id": None, "counts": {}}

    manifest, err = _read_manifest(rev)
    if err or manifest is None:
        return {"ok": False, "problems": [err or "validated_json_missing"],
                "pointer_kind": pointer_kind, "revision": str(rev), "generation": None,
                "publication_id": None, "counts": {}}

    if revision_id and manifest.get("publication_id") != revision_id:
        problems.append("pointer_points_elsewhere: 指针 revision=%s != 本次 %s"
                        % (manifest.get("publication_id"), revision_id))
    if manifest.get("run_id") != run_id:
        problems.append("manifest_run_mismatch: manifest run_id=%s != %s"
                        % (manifest.get("run_id"), run_id))

    db_counts = _board_counts(conn, run_id)
    manifest_counts = manifest.get("counts") or {}
    # 按「库 ∪ 清单 ∪ 已知全集」求并集比较：任何一侧多出来的榜（新增榜单、
    # 清单缺键、库里多写）都必须报出来，不能因为常量表没跟上就静默跳过。
    file_counts = {b: int(manifest_counts.get(b, 0) or 0)
                   for b in set(BOARDS) | set(db_counts) | set(manifest_counts)}
    for board in sorted(set(db_counts) | set(file_counts)):
        if db_counts.get(board, 0) != file_counts.get(board, 0):
            problems.append("count_mismatch[%s]: db=%s validated=%s"
                            % (board, db_counts.get(board, 0), file_counts.get(board, 0)))

    current = _current_publication(conn)
    generation = None
    if current is None:
        problems.append("publication_row_missing: 提交后 publication 表没有记录")
    else:
        generation = current.get("generation")
        state_path = root / "publication_state.json"
        if not state_path.is_file():
            problems.append("publication_state_missing: %s" % state_path)
        else:
            try:
                state = json.loads(state_path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, OSError) as exc:
                problems.append("publication_state_unreadable: %s" % exc)
                state = {}
            if state:
                if int(state.get("generation") or 0) != int(generation or 0):
                    problems.append("generation_mismatch: state=%s db=%s"
                                    % (state.get("generation"), generation))
                if state.get("publication_id") != current.get("publication_id"):
                    problems.append("publication_id_mismatch: state=%s db=%s"
                                    % (state.get("publication_id"),
                                       current.get("publication_id")))
        if current.get("run_id") != run_id:
            problems.append("publication_run_mismatch: db run_id=%s != %s"
                            % (current.get("run_id"), run_id))
        run = _run_row(conn, run_id) or {}
        pub_nav = (current.get("nav_as_of") or "")[:10]
        run_nav = (run.get("nav_as_of") or "")[:10]
        if pub_nav != run_nav:
            problems.append("publication_nav_as_of_mismatch: db=%s screen_run=%s"
                            % (pub_nav, run_nav))

    return {"ok": not problems, "problems": problems, "pointer_kind": pointer_kind,
            "revision": str(rev), "generation": generation,
            "publication_id": manifest.get("publication_id"), "counts": db_counts}

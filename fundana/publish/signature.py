"""F-30 第二层判定 + F-69 同日重复发布（Stage 6.11 / D-71）。

背景
----
F-30（2026-12-09）：同日两轮发布 nav_as_of 相同、榜单相同，只因覆盖率快照不同又发了一代。
Stage 6.2 加了签名，但签名把「覆盖率 covered」「thresholds.created_at」「universe hash」
都算进输入，于是同一天只要有采集/重算漂移就判 material_change：
2026-12-11 07:30 自动窗口在 nav 12-10 已由 gen98/gen99 发布的情况下又发了 gen100
（precheck 只告警 duplicate_of_current），F-69 由此在生产自然运行中复现。

判定口径（D-71）
--------------
签名只装「实质业务内容」：
  * 正式净值日 / 指标日 / 屏幕契约 / 公式契约；
  * 净值内容指纹（fcode:unit_nav，同日修订会变）；
  * 指标内容指纹（365 天行的收益/风险值，重算漂移会变）；
  * 阈值内容指纹（batch 的实际数值，不含 created_at）；
  * 可投资状态指纹（buyable 快照）；
  * 榜单成员 **及名次**（顺序是业务内容）；
  * 政策版本（覆盖率模式、配额模式、配额目标）。
不装：run_id、context_id、覆盖率百分比、文件生成时间、纯运行元数据。

相同实质内容 -> 幂等跳过（controlled_skip / no_material_change）。
同日、同净值日但实质内容确实变化 -> 允许发布，并在 publication 上记
supersedes_publication_id 与 revision_reason；前瞻 cohort 记 is_revision/revision_of，
不把同日修订当成新的独立预测样本。
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from datetime import datetime

STATE_NAME = "publish_signature.json"


def _state_path(cfg) -> str:
    root = getattr(cfg, "root", None) or getattr(cfg, "root_dir", None)
    if root is None:
        try:
            root = cfg.get("paths", "root", default=".")
        except Exception:                                    # noqa: BLE001
            root = "."
    return os.path.join(str(root), "var", "state", STATE_NAME)


def board_members(conn, screen_run: str, boards=None) -> dict:
    """每个榜的成员代码，**按名次顺序**（顺序本身是业务内容，D-71）。

    生产库成员在 screen_pick（run_id/board/rank/fcode）；screen_board_member 只存在于
    测试桩/未来视图，缺表时回退（F-30 曾因只查该表而在生产恒抛 no such table）。
    """
    from ..screen import thresholds as th
    names = list(boards or th.ALL_BOARDS)
    out: dict[str, list] = {}
    for board in names:
        try:
            rows = conn.execute(
                "SELECT fcode FROM screen_board_member WHERE run_id=? AND board=?"
                " ORDER BY fcode", (screen_run, board)).fetchall()
        except sqlite3.OperationalError:
            rows = conn.execute(
                "SELECT fcode FROM screen_pick WHERE run_id=? AND board=?"
                " ORDER BY COALESCE(rank, 999999), fcode", (screen_run, board)).fetchall()
        out[board] = [r[0] for r in rows]
    return out


def _sha_rows(rows, fmt) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    if hasattr(rows, "fetchall") and not isinstance(rows, (list, tuple)):
        rows = rows.fetchall()
    for row in rows:
        h.update(fmt(row).encode("utf-8"))
        n += 1
    return h.hexdigest(), n


def _f(v, nd: int = 6):
    """浮点去噪：同一数值在不同轮次的极小尾差不应判成实质变化。"""
    if v is None:
        return None
    try:
        return round(float(v), nd)
    except (TypeError, ValueError):
        return v


def _table_exists(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone()
    return row is not None


def input_digests(conn, *, nav_as_of, business_date, screen_run) -> dict:
    """发布输入指纹：只装实质内容（见模块 docstring）。"""
    out: dict = {}
    if nav_as_of:
        sha, n = _sha_rows(
            conn.execute("SELECT fcode, unit_nav FROM fund_nav_daily"
                         " WHERE nav_date=? ORDER BY fcode", (nav_as_of,)),
            lambda r: "%s:%s;" % (r[0], r[1]))
        out["nav"] = {"date": nav_as_of, "rows": n, "sha256": sha}
    bd = business_date or nav_as_of
    if bd:
        row = conn.execute(
            "SELECT universe_hash, universe_size FROM run_context_v2"
            " WHERE business_date=? ORDER BY created_at DESC LIMIT 1", (bd,)).fetchone()
        if row:
            # covered（覆盖数）不进签名：覆盖率变化不是发布内容。
            out["universe"] = {"hash": row[0], "size": row[1]}
    if nav_as_of:
        sha, n = _sha_rows(
            conn.execute(
                "SELECT fcode, period_days, formula_contract, total_return_pct, annual_dec,"
                " vol_dec, mdd_dec, sharpe, sortino, calmar_dec, end_date"
                " FROM fund_metric WHERE period_days=365 AND end_date <= ? ORDER BY fcode",
                (nav_as_of,)),
            lambda r: "%s:%s:%s:%s:%s:%s:%s:%s:%s:%s:%s;" % (
                r[0], r[1], r[2], _f(r[3]), _f(r[4]), _f(r[5]), _f(r[6]),
                _f(r[7]), _f(r[8]), _f(r[9]), r[10]))
        out["metric"] = {"rows": n, "sha256": sha}
    if screen_run:
        row = conn.execute(
            "SELECT batch_id, screen_contract, formula_contract FROM screen_run WHERE run_id=?",
            (screen_run,)).fetchone()
        if row:
            out["contracts"] = {"screen": row[1], "formula": row[2]}
            if row[0] and _table_exists(conn, "screen_threshold"):
                sha, n = _sha_rows(
                    conn.execute(
                        "SELECT scope, metric, enter_value, exit_value, n, quantile"
                        " FROM screen_threshold WHERE batch_id=?"
                        " ORDER BY scope, metric", (row[0],)),
                    lambda r: "%s:%s:%s:%s:%s:%s;" % (
                        r[0], r[1], _f(r[2]), _f(r[3]), r[4], _f(r[5])))
                # created_at 不进签名：它每轮都变，会把同日重跑永远判成 material_change。
                out["thresholds"] = {"batch_id": row[0], "rows": n, "sha256": sha}
    if _table_exists(conn, "fund_buyable_daily"):
        bdrow = conn.execute("SELECT MAX(business_date) FROM fund_buyable_daily").fetchone()
        snap = bdrow[0] if bdrow else None
        if snap:
            sha, n = _sha_rows(
                conn.execute("SELECT fcode, buyable_state FROM fund_buyable_daily"
                             " WHERE business_date=? ORDER BY fcode", (snap,)),
                lambda r: "%s:%s;" % (r[0], r[1]))
            out["investability"] = {"date": snap, "rows": n, "sha256": sha}
    return out


def compute(conn, *, as_of: str | None, nav_as_of: str | None,
            metric_as_of: str | None, screen_run: str | None,
            config_hash: str | None = None, code_version: str | None = None,
            boards=None, business_date: str | None = None,
            policy: dict | None = None) -> dict:
    members = board_members(conn, screen_run, boards) if screen_run else {}
    payload = {
        "as_of": as_of, "nav_as_of": nav_as_of, "metric_as_of": metric_as_of,
        "config_hash": config_hash, "code_version": code_version,
        "boards": {k: v for k, v in sorted(members.items())},
        "policy": policy or {},
        "inputs": input_digests(conn, nav_as_of=nav_as_of,
                                business_date=business_date or as_of,
                                screen_run=screen_run),
    }
    blob = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return {"signature": hashlib.sha256(blob.encode("utf-8")).hexdigest(),
            "parts": payload,
            "board_sizes": {k: len(v) for k, v in members.items()}}


def diff(old: dict | None, new: dict) -> dict:
    """逐项比对，返回变化的键与前后值（供 notes 留痕）。"""
    if not old:
        return {"changed": ["<no_previous>"], "detail": {}}
    a = old.get("parts") or {}
    b = new.get("parts") or {}
    changed, detail = [], {}
    for key in ("as_of", "nav_as_of", "metric_as_of", "config_hash", "code_version",
                "policy"):
        if a.get(key) != b.get(key):
            changed.append(key)
            detail[key] = {"from": a.get(key), "to": b.get(key)}
    ai, bi = a.get("inputs") or {}, b.get("inputs") or {}
    for key in sorted(set(ai) | set(bi)):
        if ai.get(key) != bi.get(key):
            changed.append("input:%s" % key)
            detail["input:%s" % key] = {"from": ai.get(key), "to": bi.get(key)}
    ab, bb = a.get("boards") or {}, b.get("boards") or {}
    for board in sorted(set(ab) | set(bb)):
        if ab.get(board) != bb.get(board):
            changed.append("board:%s" % board)
            detail["board:%s" % board] = {"added": sorted(set(bb.get(board, [])) - set(ab.get(board, []))),
                                          "removed": sorted(set(ab.get(board, [])) - set(bb.get(board, []))),
                                          "order_changed": (sorted(set(ab.get(board, [])) & set(bb.get(board, [])))
                                                            and [c for c in bb.get(board, []) if c in ab.get(board, [])]
                                                            != [c for c in ab.get(board, []) if c in bb.get(board, [])])}
    return {"changed": changed, "detail": detail}


REVISION_REASONS = (
    ("input:nav", "nav_revision"),
    ("input:metric", "metric_revision"),
    ("input:thresholds", "threshold_revision"),
    ("input:investability", "investability_change"),
    ("input:universe", "universe_change"),
    ("policy", "policy_change"),
)


def revision_reason(changed: list) -> str:
    """同日修订的归因：优先净值/指标修订，其次政策与榜单。"""
    names = list(changed or [])
    for key, reason in REVISION_REASONS:
        if key in names:
            return reason
    if any(n.startswith("board:") for n in names):
        return "board_change"
    if "metric_as_of" in names or "nav_as_of" in names:
        return "as_of_change"
    return "other_material_change"


def load(cfg) -> dict | None:
    path = _state_path(cfg)
    try:
        with open(path, "r", encoding="utf-8") as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return None


def save(cfg, *, generation, signature: dict, run_id: str | None = None) -> str:
    path = _state_path(cfg)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    payload = {"generation": generation, "run_id": run_id,
               "at": datetime.now().astimezone().isoformat(timespec="seconds"),
               "signature": signature["signature"], "parts": signature["parts"],
               "board_sizes": signature.get("board_sizes")}
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, path)
    return path


def should_skip(cfg, signature: dict, *, force: bool = False) -> tuple[bool, dict]:
    """返回 (skip, info)。force 只跳过"无实质变化"的幂等判定，不放行任何硬门禁。"""
    prev = load(cfg)
    info = {"previous_generation": (prev or {}).get("generation"),
            "previous_signature": (prev or {}).get("signature"),
            "signature": signature["signature"], "changed": [], "detail": {}}
    if force:
        info["reason"] = "force"
        return False, info
    if not prev:
        info["reason"] = "no_previous_signature"
        return False, info
    if prev.get("signature") == signature["signature"]:
        info["reason"] = "no_material_change"
        return True, info
    d = diff(prev, signature)
    info.update({"changed": d["changed"], "detail": d["detail"], "reason": "material_change"})
    return False, info

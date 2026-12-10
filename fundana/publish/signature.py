"""F-30 第二层判定：采集/筛选完成后，判断"这一轮到底有没有实质变化"。

背景（production_acceptance_log §8）：2026-12-09 07:30 与 12-08 23:06 两轮
发布的 nav_as_of 都是 2026-12-08，榜单成员完全一致，只因采集前用上一轮快照
覆盖率（7,771/8,754=88.77%）做了跳过判定，采集后实际达到 91.18%，于是又发了
一个 generation。门禁只能记 stale_publication 警告，拦不住。

判定口径（m07700 §十一）：
  * 签名只包含"会改变发布内容"的输入：正式净值日、指标日、配置哈希、代码版本、
    每个榜的成员集合。覆盖率数字不进签名——覆盖率提升但榜单不变时不该重发。
  * 净值日相同但发生合法修订/缺口补全导致成员变化 → 签名变化 → 允许新 generation。
  * 签名相同 → 可追溯的 controlled_skip（notes 里带 no_material_change 与差异明细）。
  * force=True 时不跳过（人工强制重发仍可用，但会留痕）。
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
    """每个榜的成员代码（排序后），榜名 -> [code]。

    生产库的榜成员在 **screen_pick**（run_id/board/rank/fcode）；早期设计里的
    screen_board_member 从未建表。原实现只查 screen_board_member，导致
    signature.compute 在生产恒抛 no such table、F-30 第二层永不触发
    （隔离集成 10:xx 实测：同日第二轮照发 generation 96）。这里优先用
    screen_board_member（测试桩/未来视图），缺表时回退 screen_pick。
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
            # 生产库没有 screen_board_member，成员在 screen_pick。
            rows = conn.execute(
                "SELECT fcode FROM screen_pick WHERE run_id=? AND board=? ORDER BY fcode",
                (screen_run, board)).fetchall()
        out[board] = [r[0] for r in rows]
    return out


def _sha_pairs(rows) -> tuple[str, int]:
    h = hashlib.sha256()
    n = 0
    for row in rows:
        h.update(("%s:%s;" % (row[0], row[1])).encode("utf-8"))
        n += 1
    return h.hexdigest(), n


def input_digests(conn, *, nav_as_of, business_date, screen_run) -> dict:
    """发布输入指纹（Stage 6.2 §五）。

    只看榜单成员是不够的：净值被合法修订、指标重算、基金池变化都可能改变
    发布内容而榜单恰好不变；反过来，同日重跑而输入完全没变就不该再发一代。
    这里记录的是"输入"，不记录任何覆盖率百分比（覆盖率本身不是发布内容）。
    """
    out: dict = {}
    if nav_as_of:
        sha, n = _sha_pairs(conn.execute(
            "SELECT fcode, unit_nav FROM fund_nav_daily WHERE nav_date=? ORDER BY fcode",
            (nav_as_of,)).fetchall())
        out["nav"] = {"date": nav_as_of, "rows": n, "sha256": sha}
    bd = business_date or nav_as_of
    if bd:
        row = conn.execute(
            "SELECT context_id, universe_hash, universe_size, covered_on_as_of"
            " FROM run_context_v2 WHERE business_date=? ORDER BY created_at DESC LIMIT 1",
            (bd,)).fetchone()
        if row:
            # context_id 是"哪一轮算的"的身份，每轮都变；它不进签名，否则同日
            # 重跑永远被判成 material_change（F-30 第二层失效）。
            out["universe"] = {"hash": row[1], "size": row[2], "covered": row[3]}
    if nav_as_of:
        row = conn.execute(
            "SELECT COUNT(*), MAX(end_date) FROM fund_metric WHERE end_date <= ?",
            (nav_as_of,)).fetchone()
        if row is not None:
            out["metric"] = {"rows": row[0], "max_end": row[1]}
    if screen_run:
        row = conn.execute("SELECT batch_id FROM screen_run WHERE run_id=?",
                           (screen_run,)).fetchone()
        if row and row[0]:
            th = conn.execute(
                "SELECT COUNT(*), MAX(created_at) FROM screen_threshold WHERE batch_id=?",
                (row[0],)).fetchone()
            if th is not None:
                out["thresholds"] = {"batch_id": row[0], "rows": th[0],
                                     "created_at": th[1]}
    return out


def compute(conn, *, as_of: str | None, nav_as_of: str | None,
            metric_as_of: str | None, screen_run: str | None,
            config_hash: str | None = None, code_version: str | None = None,
            boards=None, business_date: str | None = None) -> dict:
    members = board_members(conn, screen_run, boards) if screen_run else {}
    payload = {
        "as_of": as_of, "nav_as_of": nav_as_of, "metric_as_of": metric_as_of,
        "config_hash": config_hash, "code_version": code_version,
        "boards": {k: v for k, v in sorted(members.items())},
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
    for key in ("as_of", "nav_as_of", "metric_as_of", "config_hash", "code_version"):
        if a.get(key) != b.get(key):
            changed.append(key)
            detail[key] = {"from": a.get(key), "to": b.get(key)}
    ai, bi = a.get("inputs") or {}, b.get("inputs") or {}
    if ai != bi:
        changed.append("inputs")
        detail["inputs"] = {"from": ai, "to": bi}
    ab, bb = a.get("boards") or {}, b.get("boards") or {}
    for board in sorted(set(ab) | set(bb)):
        if ab.get(board) != bb.get(board):
            changed.append("board:%s" % board)
            detail["board:%s" % board] = {"added": sorted(set(bb.get(board, [])) - set(ab.get(board, []))),
                                          "removed": sorted(set(ab.get(board, [])) - set(bb.get(board, [])))}
    return {"changed": changed, "detail": detail}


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
    """返回 (skip, info)。force 时永不跳过。"""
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

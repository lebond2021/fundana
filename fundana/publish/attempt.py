"""发布尝试流水（P2-5）。

为什么单独一张表：run.status 只描述"这一轮日更整体成功/失败"，发布失败时
reason 只能塞进 notes 字符串，既不能按阶段统计，也不能回答"最近 20 次发布里
有几次被门禁拦下"。这张表只追加、不改写，写入点只有 daily 的 publish 阶段。
"""
from __future__ import annotations

from typing import Any

from .. import db


def start(conn, run_id: str, *, stage: str = "publish") -> int | None:
    """记一条 started；表不存在（旧库未迁移）时返回 None，调用方无需分支。"""
    try:
        cur = conn.execute(
            "INSERT INTO publication_attempt(run_id, started_at, status, stage)"
            " VALUES(?,?,?,?)", (run_id, db.now_iso(), "started", stage))
        conn.commit()
        return int(cur.lastrowid)
    except Exception:                                    # noqa: BLE001
        return None


def finish(conn, attempt_id: int | None, status: str, *, generation: int | None = None,
           revision_id: str | None = None, stage: str | None = None,
           detail: str | None = None) -> None:
    if attempt_id is None:
        return
    try:
        conn.execute(
            "UPDATE publication_attempt SET finished_at=?, status=?, generation=?,"
            " revision_id=?, stage=COALESCE(?, stage), detail=?"
            " WHERE attempt_id=? AND status='started'",
            (db.now_iso(), status, generation, revision_id, stage,
             None if detail is None else str(detail)[:500], attempt_id))
        conn.commit()
    except Exception:                                    # noqa: BLE001
        return


def recent(conn, limit: int = 20) -> list[dict[str, Any]]:
    try:
        rows = conn.execute(
            "SELECT attempt_id, run_id, started_at, finished_at, status, generation,"
            " revision_id, stage, detail FROM publication_attempt"
            " ORDER BY attempt_id DESC LIMIT ?", (int(limit),)).fetchall()
    except Exception:                                    # noqa: BLE001
        return []
    return [dict(r) for r in rows]

"""跨进程任务互斥（A5 / F-11）。

日更可以被四个入口同时拉起：容器内 scheduler、docker compose run 一次性任务、
CLI 手动 daily、以及人工补跑。SQLite 的 busy_timeout 只能避免"写冲突报错"，
不能避免"两轮同时跑、互相覆盖 run_context / freeze / publication"。

设计：
- 锁是 DB 里的一行（daily_lock），不是文件锁：容器、宿主机、不同进程看到同一把锁；
- 取锁用单条 UPSERT ... WHERE，靠 SQLite 的语句原子性，不需要 BEGIN IMMEDIATE；
- 持有者必须定期 heartbeat（默认 30s），TTL 默认 1800s；
  只有心跳过期才允许被接管——正常运行中的长任务不会因为"跑太久"被误杀；
- 每次取锁/接管/释放都写 daily_lock_event，事后可查是谁抢了谁；
- 释放用 released_at 标记，保留行供审计，不删除。

注意：这里只做互斥，不负责杀进程。接管一个过期锁，意味着"上一个持有者已经
不再心跳"，而不是"我要把它干掉"。
"""
from __future__ import annotations

import os
import socket
import sqlite3
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from . import db

LOCK_TABLE = "daily_lock"
EVENT_TABLE = "daily_lock_event"
DAILY_LOCK = "daily"
DEFAULT_TTL = 1800
DEFAULT_HEARTBEAT = 30.0


class LockHeld(RuntimeError):
    """锁被别的持有者占着。"""

    def __init__(self, name: str, holder: dict[str, Any] | None) -> None:
        self.name = name
        self.holder = holder or {}
        super().__init__("lock_held: %s by %s (heartbeat %s)"
                         % (name, self.holder.get("owner"), self.holder.get("heartbeat_at")))


class LockLost(RuntimeError):
    """锁已被别人接管：本进程不再有写库/发布资格（fencing）。"""

    def __init__(self, name: str, owner: str | None, fence: int | None,
                 current: dict[str, Any] | None) -> None:
        self.name = name
        self.owner = owner
        self.fence = fence
        self.current = current or {}
        super().__init__(
            "lock_lost: %s owner=%s fence=%s now owner=%s fence=%s"
            % (name, owner, fence, self.current.get("owner"), self.current.get("fence")))


def _db_path(conn) -> str | None:
    """取主库文件路径：心跳必须用独立连接，不能和主线程共用。"""
    try:
        for row in conn.execute("PRAGMA database_list"):
            if row[1] == "main" and row[2]:
                return str(row[2])
    except Exception:                                        # noqa: BLE001
        return None
    return None


def _has_table(conn, name: str) -> bool:
    row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                       (name,)).fetchone()
    return row is not None


def _now() -> str:
    return db.now_iso()


def _owner(tag: str | None = None) -> str:
    return "%s:%s:%s" % (socket.gethostname() or "host", os.getpid(),
                         tag or uuid.uuid4().hex[:8])


def _log(conn, name: str, action: str, owner: str | None, run_id: str | None,
         detail: str | None = None) -> None:
    if not _has_table(conn, EVENT_TABLE):
        return
    conn.execute("INSERT INTO daily_lock_event(lock_name, action, owner, run_id, detail, at)"
                 " VALUES(?,?,?,?,?,?)", (name, action, owner, run_id, detail, _now()))


def holder(conn, name: str) -> dict[str, Any] | None:
    if not _has_table(conn, LOCK_TABLE):
        return None
    row = conn.execute("SELECT * FROM daily_lock WHERE lock_name=?", (name,)).fetchone()
    return dict(row) if row else None


def is_held(conn, name: str) -> bool:
    row = holder(conn, name)
    if not row or row.get("released_at"):
        return False
    return not _expired(conn, name)


def _expired(conn, name: str) -> bool:
    row = conn.execute(
        "SELECT CASE WHEN datetime(heartbeat_at, '+' || ttl_seconds || ' seconds')"
        " <= datetime('now') THEN 1 ELSE 0 END AS expired FROM daily_lock WHERE lock_name=?",
        (name,)).fetchone()
    return bool(row and row["expired"])


def acquire(conn, name: str, *, run_id: str | None = None, ttl: int = DEFAULT_TTL,
            owner: str | None = None, host: str | None = None,
            pid: int | None = None) -> str:
    """取锁；成功返回 owner，被占用抛 LockHeld（不等待、不轮询）。"""
    if not _has_table(conn, LOCK_TABLE):
        raise RuntimeError("daily_lock 表不存在：请先执行迁移 0046")
    who = owner or _owner()
    ts = _now()
    prev = holder(conn, name)
    # fence 单调递增：接管一次就加一。旧持有者即使进程还活着，也拿不到新 fence，
    # 关键写入前的校验会拒绝它（§七.1）。
    fence = int(conn.execute(
        "SELECT COALESCE(MAX(fence), 0) + 1 FROM daily_lock").fetchone()[0])
    cur = conn.execute(
        "INSERT INTO daily_lock(lock_name, owner, run_id, host, pid, acquired_at,"
        " heartbeat_at, ttl_seconds, released_at, fence)"
        " VALUES(?,?,?,?,?,?,?,?,NULL,?)"
        " ON CONFLICT(lock_name) DO UPDATE SET"
        "   owner=excluded.owner, run_id=excluded.run_id, host=excluded.host,"
        "   pid=excluded.pid, acquired_at=excluded.acquired_at,"
        "   heartbeat_at=excluded.heartbeat_at, ttl_seconds=excluded.ttl_seconds,"
        "   released_at=NULL, fence=excluded.fence"
        " WHERE daily_lock.released_at IS NOT NULL"
        "   OR datetime(daily_lock.heartbeat_at, '+' || daily_lock.ttl_seconds"
        "        || ' seconds') <= datetime('now')",
        (name, who, run_id, host or socket.gethostname(), pid or os.getpid(),
         ts, ts, int(ttl), fence))
    if not cur.rowcount:
        conn.commit()
        raise LockHeld(name, prev)
    conn.commit()
    stolen = bool(prev and not prev.get("released_at") and prev.get("owner") != who)
    _log(conn, name, "stolen" if stolen else "acquired", who, run_id,
         "prev=%s" % (prev or {}).get("owner") if stolen else None)
    conn.commit()
    return who


def set_run_id(conn, name: str, run_id: str, owner: str | None = None) -> bool:
    """拿到 run_id 之后补写进锁行，便于"锁持有期间的状态查询"。

    owner 必须参与条件：锁被接管后，旧进程不得改写新持有者的 run_id（§七.1）。
    """
    if not _has_table(conn, LOCK_TABLE):
        return False
    if owner:
        cur = conn.execute(
            "UPDATE daily_lock SET run_id=? WHERE lock_name=? AND owner=?"
            " AND released_at IS NULL", (run_id, name, owner))
    else:
        cur = conn.execute(
            "UPDATE daily_lock SET run_id=? WHERE lock_name=? AND released_at IS NULL",
            (run_id, name))
    conn.commit()
    return bool(cur.rowcount)


def heartbeat(conn, name: str, owner: str) -> bool:
    """续期；返回 False 表示锁已不属于自己（被接管或已释放）。"""
    if not _has_table(conn, LOCK_TABLE):
        return False
    cur = conn.execute("UPDATE daily_lock SET heartbeat_at=? WHERE lock_name=?"
                       " AND owner=? AND released_at IS NULL", (_now(), name, owner))
    conn.commit()
    return bool(cur.rowcount)


def release(conn, name: str, owner: str, detail: str | None = None) -> bool:
    if not _has_table(conn, LOCK_TABLE):
        return False
    cur = conn.execute("UPDATE daily_lock SET released_at=? WHERE lock_name=?"
                       " AND owner=? AND released_at IS NULL", (_now(), name, owner))
    conn.commit()
    ok = bool(cur.rowcount)
    if ok:
        _log(conn, name, "released", owner, None, detail)
        conn.commit()
    return ok


def force_release(conn, name: str, note: str = "manual") -> bool:
    """人工清锁（只用于确认进程已死）。"""
    if not _has_table(conn, LOCK_TABLE):
        return False
    row = holder(conn, name)
    if not row or row.get("released_at"):
        return False
    conn.execute("UPDATE daily_lock SET released_at=? WHERE lock_name=?", (_now(), name))
    _log(conn, name, "force_released", row.get("owner"), row.get("run_id"), note)
    conn.commit()
    return True


def history(conn, name: str, limit: int = 20) -> list[dict[str, Any]]:
    if not _has_table(conn, EVENT_TABLE):
        return []
    return [dict(r) for r in conn.execute(
        "SELECT * FROM daily_lock_event WHERE lock_name=? ORDER BY id DESC LIMIT ?",
        (name, limit)).fetchall()]


class Lease:
    """with 语句用的租约：调用方在阶段边界续期、退出时释放、关键写入前校验 fence。

    **不要用第二条连接做后台心跳**（2026-12-08 隔离演练实测的教训）：
    WAL 下另一条连接每次 commit 都会推进 WAL 写指针，主连接手里那个"读快照"
    随之失效；主连接下一次写入立刻抛 SQLITE_BUSY「database is locked」，而不是
    等 busy_timeout。表现为日更跑到 cross_check / metrics 时整段失败、后面的
    commit 又恢复正常——极难从日志看出根因。

    因此续期走主连接（同一事务上下文里 UPDATE 一行再 commit），由调用方在
    阶段之间显式 beat()。TTL 默认 1800s，远大于单个阶段的耗时，阶段边界续期足够；
    真卡死超过 TTL 时锁会被接管，fencing 仍会在发布提交前拦住旧进程。
    """

    def __init__(self, conn, name: str, *, run_id: str | None = None,
                 ttl: int = DEFAULT_TTL, interval: float = DEFAULT_HEARTBEAT,
                 db_path: str | None = None) -> None:
        self.conn = conn
        self.name = name
        self.run_id = run_id
        self.ttl = ttl
        self.interval = interval          # 保留字段：调用方自定节奏用，Lease 不自己起线程
        self.db_path = db_path or _db_path(conn)
        self.owner: str | None = None
        self.fence: int | None = None
        self.lost = False
        self.lost_reason: str | None = None
        self.beats = 0
        self.last_beat_at: str | None = None

    def __enter__(self) -> "Lease":
        self.owner = acquire(self.conn, self.name, run_id=self.run_id, ttl=self.ttl)
        row = holder(self.conn, self.name) or {}
        self.fence = int(row.get("fence") or 0)
        return self

    def beat(self) -> bool:
        """在主连接上续期（调用方负责在阶段边界调用）。返回 False = 锁已不属于自己。"""
        if not self.owner:
            self.lost = True
            self.lost_reason = "no_owner"
            return False
        cur = self.conn.execute(
            "UPDATE daily_lock SET heartbeat_at=? WHERE lock_name=? AND owner=?"
            " AND fence=? AND released_at IS NULL",
            (_now(), self.name, self.owner, int(self.fence or 0)))
        self.conn.commit()
        if not cur.rowcount:
            self.lost = True
            self.lost_reason = "heartbeat_rejected"
            return False
        self.beats += 1
        self.last_beat_at = _now()
        return True

    def check(self) -> bool:
        """关键写入/发布提交前调用：确认锁仍归自己且 fence 未被接管。"""
        if not self.owner:
            self.lost = True
            self.lost_reason = "no_owner"
            return False
        row = holder(self.conn, self.name)
        ok = bool(row) and row.get("owner") == self.owner \
            and not row.get("released_at") \
            and int(row.get("fence") or 0) == int(self.fence or 0)
        if not ok:
            self.lost = True
            self.lost_reason = "fence_taken_over"
        return ok

    def require(self) -> None:
        if not self.check():
            raise LockLost(self.name, self.owner, self.fence, holder(self.conn, self.name))

    def release(self) -> bool:
        """显式释放（不等 __exit__）。

        2026-12-10 生产事故：cmd_nav_fuse 在 finally 里调 lease.release()，
        但 Lease 当时只有 __exit__，AttributeError 被 except Exception 吞掉，
        融合跑完锁一直挂到 TTL —— 后续 daily / 融合全部被 lock_held 挡住。
        显式方法既修好该调用点，也让"提前释放"成为受支持的用法。
        """
        if not self.owner:
            return False
        ok = release(self.conn, self.name, self.owner,
                     "lost_heartbeat" if self.lost else None)
        if ok:
            self.owner = None
        return ok

    def __exit__(self, *exc: Any) -> None:
        if self.owner:
            release(self.conn, self.name, self.owner,
                    "lost_heartbeat" if self.lost else None)
            self.owner = None


def status(conn, name: str) -> dict[str, Any]:
    row = holder(conn, name)
    if not row:
        return {"name": name, "held": False, "holder": None}
    expired = _expired(conn, name) if not row.get("released_at") else False
    return {"name": name, "held": bool(not row.get("released_at") and not expired),
            "expired": expired, "holder": row}


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone(timedelta(hours=8))).strftime("%Y-%m-%dT%H:%M:%S")

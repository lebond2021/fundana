"""SQLite 连接、迁移、run/fetch_log/source_state 记账。"""
from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

CN = ZoneInfo("Asia/Shanghai")
MIGRATIONS = Path(__file__).resolve().parent / "migrations"


def now_iso() -> str:
    return datetime.now(CN).isoformat(timespec="seconds")


def today_cn() -> str:
    return datetime.now(CN).date().isoformat()


def parse_ts(value: str | None) -> datetime | None:
    """把库内时间戳解析成上海时区的 aware datetime。

    历史数据/测试夹具里可能有没有偏移量的裸时间（例如 2026-11-01T00:00:00）。
    本项目全程按 Asia/Shanghai 解释，绝不能把裸时间当 UTC 或本机时区；
    带偏移量的时间统一换算到 +08:00 再比较。
    """
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(str(value).strip())
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=CN)
    return dt.astimezone(CN)


def connect(cfg) -> sqlite3.Connection:
    cfg.db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(cfg.db_path, timeout=cfg.app["db"].get("busy_timeout_ms", 15000) / 1000)
    conn.row_factory = sqlite3.Row
    if cfg.app["db"].get("wal", True):
        conn.execute("PRAGMA journal_mode=WAL")
    conn.execute(f"PRAGMA busy_timeout={int(cfg.app['db'].get('busy_timeout_ms', 15000))}")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA synchronous=NORMAL")
    return conn


def ensure_schema(cfg) -> list[str]:
    """打开库、在全新库上建表、关库；返回本次新应用的版本列表。

    Stage 6.12 / F-80：本函数不再"补迁"。已有 schema_migration 的库若存在未应用
    迁移，会抛 guards.GuardBlocked——迁移必须走 python -m fundana migrate --apply。
    保留入口是为了 bootstrap（空库建表）与历史调用方的兼容。
    """
    conn = connect(cfg)
    try:
        from . import guards
        return guards.ensure_schema(conn, cfg)
    finally:
        conn.close()


def pending_migrations(cfg) -> list[str]:
    """还没应用到库里的迁移文件名（只读，不建表、不改 schema）。

    serve 启动时用它判断"新代码 + 旧库"。Stage 6.9 起服务默认**拒绝**自动迁移：
    2026-12-10 16:19 的事故就是一次性备份容器漏了 --entrypoint，入口起了 serve，
    serve 顺手把 0056–0058 迁到了没有事前备份的生产库上。迁移必须走显式维护流程，
    由人确认恢复点之后再执行。
    """
    path = Path(cfg.db_path)
    if not path.is_file():
        return [p.name for p in sorted(MIGRATIONS.glob("*.sql"))]
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    try:
        try:
            applied = {r[0] for r in conn.execute("SELECT version FROM schema_migration")}
        except sqlite3.Error:
            applied = set()
        return [p.name for p in sorted(MIGRATIONS.glob("*.sql")) if p.name not in applied]
    finally:
        conn.close()


def split_statements(sql: str) -> list[str]:
    """把迁移脚本切成单条语句。

    不能用 `executescript`：它在执行前会隐式 COMMIT 已有事务，脚本里的每条语句
    各自自动提交 —— 迁移中途失败会留下半套 schema 且 `schema_migration` 里没有记录，
    重跑直接撞 "duplicate column name"。用 `sqlite3.complete_statement` 切分后
    在**一个事务**里逐条执行，失败整份回滚（m08764 §三.9 要求的失败恢复）。
    """
    stmts: list[str] = []
    buf = ""
    for line in sql.splitlines(keepends=True):
        buf += line
        if sqlite3.complete_statement(buf):
            body = buf.strip()
            if body and not _only_comments(body):
                stmts.append(body)
            buf = ""
    tail = buf.strip()
    if tail and not _only_comments(tail):
        stmts.append(tail)
    return stmts


def _only_comments(stmt: str) -> bool:
    for line in stmt.splitlines():
        line = line.strip()
        if not line or line.startswith("--"):
            continue
        return False
    return True


def migrate(conn: sqlite3.Connection) -> list[str]:
    conn.execute(
        "CREATE TABLE IF NOT EXISTS schema_migration(version TEXT PRIMARY KEY, applied_at TEXT NOT NULL, sha256 TEXT NOT NULL)"
    )
    applied = {r["version"] for r in conn.execute("SELECT version FROM schema_migration")}
    done: list[str] = []
    for path in sorted(MIGRATIONS.glob("*.sql")):
        if path.name in applied:
            continue
        sql = path.read_text(encoding="utf-8")
        sha = hashlib.sha256(sql.encode()).hexdigest()
        # 调用方可能已经把连接放在事务里（例如传入 conn 的测试/批处理）；
        # 这时不要再 BEGIN（会抛 "cannot start a transaction within a transaction"），
        # 迁移语句加入外层事务，提交/回滚由调用方负责 —— 语义仍是全有或全无。
        own_tx = not conn.in_transaction
        if own_tx:
            conn.execute("BEGIN")
        try:
            for stmt in split_statements(sql):
                conn.execute(stmt)
            conn.execute(
                "INSERT INTO schema_migration(version, applied_at, sha256) VALUES(?,?,?)",
                (path.name, now_iso(), sha),
            )
        except Exception:
            if own_tx:
                conn.rollback()
            raise
        if own_tx:
            conn.commit()
        done.append(path.name)
    return done


# ── run 生命周期 ──────────────────────────────────────────────
def start_run(conn: sqlite3.Connection, mode: str, config_hash: str, code_version: str, notes: str | None = None) -> str:
    run_id = f"{datetime.now(CN).strftime('%Y%m%dT%H%M%S')}-{mode}-{uuid.uuid4().hex[:6]}"
    stamp = now_iso()
    conn.execute(
        "INSERT INTO run(run_id, mode, started_at, status, config_hash, code_version, notes, heartbeat_at)"
        " VALUES(?,?,?,?,?,?,?,?)",
        (run_id, mode, stamp, "running", config_hash, code_version, notes, stamp),
    )
    conn.commit()
    return run_id


def finish_run(conn: sqlite3.Connection, run_id: str, status: str, notes: str | None = None) -> None:
    conn.execute(
        "UPDATE run SET finished_at=?, status=?, notes=COALESCE(?, notes), heartbeat_at=? WHERE run_id=?",
        (now_iso(), status, notes, now_iso(), run_id),
    )
    conn.commit()


def touch_run(conn: sqlite3.Connection, run_id: str) -> None:
    """刷新 run 心跳。看门狗据此区分"还在跑"和"进程已经没了"。

    只有 status 仍是 running 时才写：并发场景下（例如看门狗刚回收、日更
    线程才落最后一条阶段）不能把 abandoned 又改回有心跳的活口。
    """
    try:
        conn.execute("UPDATE run SET heartbeat_at=? WHERE run_id=? AND status='running'",
                     (now_iso(), run_id))
        conn.commit()
    except sqlite3.Error:
        pass


class RunStages(list):
    """按顺序记录 run 的阶段，并逐条落库。

    过去 daily 的 stages 只活在内存里：进程被 OOM/重启杀掉后，run 表只剩
    running，journal 也拿不到结构化阶段。这里保持 list 接口，append 时写
    run_stage 并提交，调用方无需改动。
    """

    def __init__(self, conn: sqlite3.Connection, run_id: str):
        super().__init__()
        self._conn = conn
        self._run_id = run_id
        self._seq = 0

    def append(self, item: dict) -> None:  # type: ignore[override]
        super().append(item)
        self._seq += 1
        ok = item.get("ok")
        status = "ok" if ok is True else ("failed" if ok is False else "info")
        try:
            self._conn.execute(
                "INSERT OR REPLACE INTO run_stage(run_id, seq, stage, status, recorded_at, detail_json)"
                " VALUES(?,?,?,?,?,?)",
                (self._run_id, self._seq, str(item.get("stage") or "unknown"), status,
                 now_iso(), json.dumps(item, ensure_ascii=False, default=str, separators=(",", ":"))),
            )
            self._conn.commit()
            touch_run(self._conn, self._run_id)
        except sqlite3.Error:
            # 观测信息不能反过来把日更弄挂；内存里的 stages 仍然返回给调用方。
            pass


# ── L0 原始对象 ───────────────────────────────────────────────
def put_raw(conn: sqlite3.Connection, cfg, body: bytes, url: str, http_status: int | None,
            content_type: str | None, encoding: str, origin: str = "original",
            replaces_sha: str | None = None) -> str:
    """内容寻址落库。

    §七.4：内容寻址意味着"同样字节=同一个对象"，所以事后重新抓到的替代响应
    只有两种可能——字节相同（同一对象，天然同身份）或字节不同（新 sha）。
    为了不让替代品冒充原件，重新抓取必须显式传 origin='refetch' 与 replaces_sha，
    这里会把身份记进 raw_object，且只允许 original→refetch 单向升级。
    """
    sha = hashlib.sha256(body).hexdigest()
    exists = conn.execute("SELECT origin FROM raw_object WHERE sha256=?", (sha,)).fetchone()
    if not exists:
        blob = gzip.compress(body, compresslevel=6)
        conn.execute(
            "INSERT INTO raw_object(sha256, bytes_gz, raw_size, content_type, encoding, url,"
            " http_status, fetched_at, origin, replaces_sha)"
            " VALUES(?,?,?,?,?,?,?,?,?,?)",
            (sha, blob, len(body), content_type, encoding, url, http_status, now_iso(),
             origin, replaces_sha),
        )
        target = cfg.raw_dir / sha[:2] / f"{sha}.gz"
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(blob)
    elif origin == "refetch" and (exists[0] or "original") == "original":
        conn.execute("UPDATE raw_object SET origin='refetch', replaces_sha=COALESCE(?, replaces_sha)"
                     " WHERE sha256=?", (replaces_sha, sha))
    return sha


def get_raw(conn: sqlite3.Connection, sha: str) -> bytes:
    row = conn.execute("SELECT bytes_gz FROM raw_object WHERE sha256=?", (sha,)).fetchone()
    if row is None:
        raise KeyError(f"raw_object 不存在: {sha}")
    return gzip.decompress(row["bytes_gz"])


def log_fetch(conn: sqlite3.Connection, run_id: str, source_id: str, key: str | None, url: str,
              started_at: str, duration_ms: int, http_status: int | None, business_ok: bool,
              status: str, error_msg: str | None, raw_sha: str | None, attempt: int = 1) -> None:
    conn.execute(
        "INSERT INTO fetch_log(run_id, source_id, key, url, started_at, duration_ms, http_status,"
        " business_ok, status, error_msg, raw_sha256, attempt) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
        (run_id, source_id, key, url, started_at, duration_ms, http_status, 1 if business_ok else 0,
         status, error_msg, raw_sha, attempt),
    )


def get_source_state(conn: sqlite3.Connection, source_id: str, key: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM source_state WHERE source_id=? AND key=?", (source_id, key)).fetchone()


def update_source_state(conn: sqlite3.Connection, source_id: str, key: str, status: str,
                        raw_sha: str | None, error: str | None, success: bool,
                        cooldown_until: str | None = None) -> None:
    prev = get_source_state(conn, source_id, key)
    fails = 0 if success else (prev["consecutive_failures"] if prev else 0) + 1
    conn.execute(
        "INSERT INTO source_state(source_id, key, last_attempt_at, last_success_at, last_status,"
        " consecutive_failures, cooldown_until, last_raw_sha256, last_error)"
        " VALUES(?,?,?,?,?,?,?,?,?)"
        " ON CONFLICT(source_id, key) DO UPDATE SET"
        " last_attempt_at=excluded.last_attempt_at,"
        " last_success_at=COALESCE(excluded.last_success_at, source_state.last_success_at),"
        " last_status=excluded.last_status,"
        " consecutive_failures=excluded.consecutive_failures,"
        " cooldown_until=excluded.cooldown_until,"
        " last_raw_sha256=COALESCE(excluded.last_raw_sha256, source_state.last_raw_sha256),"
        " last_error=excluded.last_error",
        (source_id, key, now_iso(), now_iso() if success else None, status, fails,
         cooldown_until, raw_sha, error),
    )


def invalidate_source_state(conn: sqlite3.Connection, source_id: str, key: str) -> None:
    """撤销「新鲜」标记：解析失败时调用，避免坏响应在 ttl 内被当成缓存命中。"""
    conn.execute(
        "UPDATE source_state SET last_success_at=NULL, last_raw_sha256=NULL"
        " WHERE source_id=? AND key=?", (source_id, key or "-"))


def stats(conn: sqlite3.Connection) -> dict[str, int]:
    tables = [r["name"] for r in conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    out: dict[str, int] = {}
    for t in tables:
        out[t] = conn.execute(f'SELECT COUNT(*) AS c FROM "{t}"').fetchone()["c"]
    return out

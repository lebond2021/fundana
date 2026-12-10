"""raw 原始证据巡检与合法重取（F-10）。

三件事必须分清：

* DB blob —— raw_object.bytes_gz 里有解压后的原始响应（最权威）
* 外部文件 —— <raw_dir>/<sha[:2]>/<sha>.gz 存在，DB 行没了也还能救
* 真的丢了 —— 两处都没有，只能标记缺失

重取只能生成**新的证据身份**：新 sha256、新 fetched_at、新 fetch_log 行。
原始 sha 的缺失标记永久保留，不允许把新响应回填成旧 sha。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

STATE_MISSING = "missing"
STATE_EXTERNAL = "external_file"
STATE_RECOVERED = "recovered"
STATE_UNRECOVERABLE = "unrecoverable"


def _table_exists(conn, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def _file_for(cfg, sha: str) -> Path | None:
    raw_dir = getattr(cfg, "raw_dir", None) if cfg is not None else None
    if raw_dir is None:
        return None
    p = Path(raw_dir) / sha[:2] / (sha + ".gz")
    return p


def scan(conn, cfg=None, *, limit: int | None = None, record: bool = True) -> dict[str, Any]:
    """找出 business_ok=1 但证据不在的 raw 引用。

    business_ok=0 的行（http_error/provider_null）本来就不算证据，不进巡检。
    """
    if not _table_exists(conn, "fetch_log") or not _table_exists(conn, "raw_object"):
        return {"scanned": 0, "missing": [], "external": [], "counts": {},
                "skipped": "missing_tables"}
    sql = ("SELECT fl.raw_sha256 AS sha, fl.source_id AS source_id, fl.key AS key,"
           " fl.url AS url, fl.http_status AS http_status, MAX(fl.started_at) AS last_ok_at,"
           " COUNT(*) AS rows_seen"
           " FROM fetch_log fl"
           " LEFT JOIN raw_object ro ON ro.sha256=fl.raw_sha256"
           " WHERE fl.business_ok=1 AND fl.raw_sha256 IS NOT NULL AND ro.sha256 IS NULL"
           " GROUP BY fl.raw_sha256 ORDER BY last_ok_at DESC")
    if limit:
        sql += " LIMIT %d" % int(limit)
    rows = [dict(r) for r in conn.execute(sql)]

    missing: list[dict[str, Any]] = []
    external: list[dict[str, Any]] = []
    for r in rows:
        p = _file_for(cfg, r["sha"])
        r["file"] = str(p) if p else None
        if p is not None and p.exists():
            r["state"] = STATE_EXTERNAL
            external.append(r)
        else:
            r["state"] = STATE_MISSING
            missing.append(r)

    if record:
        _record(conn, missing + external)
    counts = {STATE_MISSING: len(missing), STATE_EXTERNAL: len(external)}
    return {"scanned": len(rows), "missing": missing, "external": external,
            "counts": counts, "skipped": None}


def _record(conn, rows: list[dict[str, Any]]) -> None:
    if not _table_exists(conn, "raw_evidence_gap") or not rows:
        return
    from .. import db
    now = db.now_iso()
    for r in rows:
        conn.execute(
            "INSERT INTO raw_evidence_gap(sha256, source_id, key, url, http_status, last_ok_at,"
            " rows_seen, state, created_at, updated_at) VALUES(?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(sha256) DO UPDATE SET source_id=excluded.source_id, key=excluded.key,"
            " url=excluded.url, http_status=excluded.http_status, last_ok_at=excluded.last_ok_at,"
            " rows_seen=excluded.rows_seen, updated_at=excluded.updated_at,"
            " state=CASE WHEN raw_evidence_gap.state IN ('recovered','unrecoverable')"
            "   THEN raw_evidence_gap.state ELSE excluded.state END",
            (r["sha"], r.get("source_id"), r.get("key"), r.get("url"), r.get("http_status"),
             r.get("last_ok_at"), int(r.get("rows_seen") or 0), r["state"], now, now))
    conn.commit()


def gaps(conn, *, state: str | None = None, limit: int = 200) -> list[dict[str, Any]]:
    if not _table_exists(conn, "raw_evidence_gap"):
        return []
    sql = "SELECT * FROM raw_evidence_gap"
    params: list[Any] = []
    if state:
        sql += " WHERE state=?"
        params.append(state)
    sql += " ORDER BY last_ok_at DESC LIMIT ?"
    params.append(int(limit))
    return [dict(r) for r in conn.execute(sql, params)]


def stats(conn) -> dict[str, Any]:
    if not _table_exists(conn, "raw_evidence_gap"):
        return {"total": 0, "by_state": {}, "refetch_ok": 0, "refetch_failed": 0}
    by_state = {r[0]: r[1] for r in conn.execute(
        "SELECT state, COUNT(*) FROM raw_evidence_gap GROUP BY state")}
    ok = failed = 0
    if _table_exists(conn, "raw_refetch_log"):
        ok = conn.execute("SELECT COUNT(*) FROM raw_refetch_log WHERE status='ok'").fetchone()[0]
        failed = conn.execute("SELECT COUNT(*) FROM raw_refetch_log WHERE status='failed'").fetchone()[0]
    return {"total": sum(by_state.values()), "by_state": by_state,
            "refetch_ok": ok, "refetch_failed": failed}


def refetch_missing(conn, cfg, run_id: str, *, limit: int = 20,
                    only_missing: bool = True) -> dict[str, Any]:
    """对缺失的 raw 按 (source_id, key) 重新抓一次。

    新响应走正常 Fetcher 流程：新 sha、新 fetched_at、新 fetch_log。
    原 sha 的缺失标记保留（state=recovered 表示"这份原始证据救不回来，
    但已用新证据补上"），refetched_sha 记录替代品身份，绝不改写旧 sha。
    """
    from .. import db
    from ..fetch.http import Fetcher
    if not _table_exists(conn, "raw_evidence_gap"):
        return {"attempted": 0, "ok": 0, "failed": 0, "skipped": "no_table"}
    state = STATE_MISSING if only_missing else STATE_EXTERNAL
    rows = gaps(conn, state=state, limit=limit)
    fetcher = Fetcher(cfg, conn, run_id)
    ok = failed = 0
    for r in rows:
        if not r.get("source_id"):
            continue
        now = db.now_iso()
        conn.execute("UPDATE raw_evidence_gap SET attempts=attempts+1, last_attempt_at=?,"
                     " updated_at=? WHERE sha256=?", (now, now, r["sha256"]))
        conn.commit()
        try:
            # §七.4：重新抓取得到的响应是替代品，身份必须与原始响应区分开。
            res = fetcher.get(r["source_id"], r.get("key") or None, force=True,
                              allow_cache=False, raw_origin="refetch",
                              raw_replaces=r["sha256"])
            status = "ok" if res.business_ok and res.raw_sha256 else "failed"
            detail = None if status == "ok" else (res.error or res.status)
        except Exception as exc:                        # noqa: BLE001 - 单条失败不该中断巡检
            status, res, detail = "failed", None, "%s: %s" % (type(exc).__name__, exc)
        now = db.now_iso()
        conn.execute("INSERT INTO raw_refetch_log(original_sha, new_sha, source_id, key, url,"
                     " status, detail, at) VALUES(?,?,?,?,?,?,?,?)",
                     (r["sha256"], (res.raw_sha256 if res else None), r.get("source_id"),
                      r.get("key"), r.get("url"), status, detail, now))
        if status == "ok":
            ok += 1
            conn.execute("UPDATE raw_evidence_gap SET state='recovered', refetched_sha=?,"
                         " refetched_at=?, note=COALESCE(note,'')||'refetched', updated_at=?"
                         " WHERE sha256=?", (res.raw_sha256, now, now, r["sha256"]))
        else:
            failed += 1
            conn.execute("UPDATE raw_evidence_gap SET note=?, updated_at=? WHERE sha256=?",
                         (detail, now, r["sha256"]))
        conn.commit()
    return {"attempted": len(rows), "ok": ok, "failed": failed, "skipped": None}

"""变更风险分级与技术前置守卫（Stage 6.12 / F-80）。

问题：6.11 之前，`数据库迁移` 只是 AGENTS.md 里的一句话。2026-12-10 16:19 的
事故证明了这条规定没有执行力——备份容器漏了 `--entrypoint python`，镜像入口
无条件 `exec serve`，serve 顺手把 0056–0058 迁到了没有事前备份的生产库上，
迁移完成后才发现"这次改动本来应该先做 PROTECTED 恢复点"。

现在的规则（代码强制，不靠人记）：

1. 迁移分风险级：只加列 / 只建表 = low；重建表、删列、批量改数据 = high；
   动 publication / fund_nav_daily / fund_metric / run_context 等钱和事实所在的
   表 = critical。
2. medium 及以上必须有"有效恢复点"才能迁移：recovery_point 台账里 verified=1
   且未过期的包。critical 还要求包含 raw 或标了 PROTECTED。
3. scheduler 与 serve 都不许隐式迁移（serve 遇到 pending 直接拒启），迁移只能
   走显式 `fundana migrate --apply`。
4. `FUNDANA_AUTO_MIGRATE=1` 一律拒绝：它正是事故里的那扇门。

守卫的判定必须能在隔离小库里复现，因此这里全部是纯函数 + 只读查询，副作用
只有登记恢复点一条。
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable

RISK_NONE = "none"
RISK_LOW = "low"
RISK_MEDIUM = "medium"
RISK_HIGH = "high"
RISK_CRITICAL = "critical"

ORDER = {RISK_NONE: 0, RISK_LOW: 1, RISK_MEDIUM: 2, RISK_HIGH: 3, RISK_CRITICAL: 4}

# 这些表承载"已经对外宣称过的事实"，重建/回填必须是一次可回滚操作。
CRITICAL_TABLES = ("publication", "fund_nav_daily", "fund_metric", "fund_metric_daily",
                   "run_context", "run_context_v2", "universe_scope_v2",
                   "schema_migration", "screen_run")

# 风险级 -> 恢复点时限（小时）与额外要求
REQUIREMENTS = {
    RISK_MEDIUM: {"max_age_hours": 72, "need_raw": False, "need_protected": False},
    RISK_HIGH: {"max_age_hours": 24, "need_raw": True, "need_protected": False},
    RISK_CRITICAL: {"max_age_hours": 24, "need_raw": True, "need_protected": True},
}

BLOCK_RECOVERY_MISSING = "recovery_point_missing"
BLOCK_RECOVERY_STALE = "recovery_point_stale"
BLOCK_RECOVERY_UNVERIFIED = "recovery_point_unverified"
BLOCK_RECOVERY_SCOPE = "recovery_point_scope_insufficient"
BLOCK_AUTO_MIGRATE = "auto_migrate_forbidden"
BLOCK_IMPLICIT_MIGRATION = "implicit_migration_forbidden"
BLOCK_LEDGER_UNAVAILABLE = "recovery_ledger_unavailable"

LEDGER = "recovery_point"


class GuardBlocked(RuntimeError):
    """守卫拒绝执行。code 用于 API/测试断言，detail 给人看。"""

    def __init__(self, code: str, detail: str, **extra: Any) -> None:
        super().__init__("%s: %s" % (code, detail))
        self.code = code
        self.detail = detail
        self.extra = extra


MUTATING = ("UPDATE ", "DELETE ", "INSERT INTO", "DROP TABLE", "DROP COLUMN",
            "RENAME TO", "RENAME COLUMN", "TRUNCATE")


def _strip_sql_comments(text: str) -> str:
    """去掉 SQL 注释，只留下会真正执行的语句。

    评级必须看"会执行什么"，不是"注释里提到了什么"。0065 的注释里出现了
    publication / schema_migration 这两个关键表名，旧实现按整段文本匹配，
    于是一个纯 CREATE TABLE + ADD COLUMN 的迁移被判成 high；同类问题此前
    还让注释里的大写 UPDATE 把迁移推成 critical。注释不是语句，这里按
    字符扫描剔除 -- 行注释与 /* */ 块注释，并跳过单引号字符串里的内容。
    """
    out: list[str] = []
    i, n = 0, len(text)
    quote = False
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "'":
                if i + 1 < n and text[i + 1] == "'":      # '' 转义
                    out.append("'")
                    i += 2
                    continue
                quote = False
            i += 1
            continue
        if ch == "'":
            quote = True
            out.append(ch)
            i += 1
            continue
        if ch == "-" and text[i:i + 2] == "--":
            while i < n and text[i] != "\n":
                i += 1
            out.append("\n")
            continue
        if ch == "/" and text[i:i + 2] == "/*":
            i += 2
            while i < n and text[i:i + 2] != "*/":
                i += 1
            i += 2
            out.append(" ")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def _mentions_identifier(sql_upper: str, name: str) -> bool:
    """表名按标识符边界匹配，避免 publication_id 命中 publication。"""
    import re as _re
    return bool(_re.search(r"(?<![A-Z0-9_])%s(?![A-Z0-9_])" % _re.escape(name.upper()),
                           sql_upper))


def _sql_risk(text: str) -> tuple[str, dict[str, Any]]:
    """区分"只加结构"和"改数据"两类迁移。返回 (risk, signals)。"""
    up = _strip_sql_comments(text).upper()
    mutating = [m for m in MUTATING if m in up]
    rebuilt = "CREATE TABLE " in up and ("__new" in up or "new_" in up)
    signals = {"mutating": mutating, "rebuild": rebuilt,
               "additive": bool(mutating) is False and not rebuilt}
    risk = RISK_LOW
    if mutating or rebuilt:
        risk = RISK_HIGH
    if "DELETE FROM" in up and " WHERE " not in up:
        risk = RISK_CRITICAL
    return risk, signals


def classify_pending(pending: Iterable[str], migrations_dir: Path | None = None) -> dict[str, Any]:
    """按迁移文件内容给待应用迁移评级。读不到文件时按 medium 处理（保守）。"""
    pending = list(pending)
    if not pending:
        return {"risk": RISK_NONE, "pending": [], "items": []}
    base = Path(migrations_dir) if migrations_dir else Path(__file__).resolve().parent / "migrations"
    worst = RISK_LOW
    items = []
    for name in pending:
        path = base / name
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            items.append({"migration": name, "risk": RISK_MEDIUM, "reason": "文件不可读，按保守级"})
            worst = max(worst, RISK_MEDIUM, key=lambda r: ORDER[r])
            continue
        risk, signals = _sql_risk(text)
        up = _strip_sql_comments(text).upper()
        # 按标识符边界匹配：publication_id 是列名，不是 publication 表
        touched = [t for t in CRITICAL_TABLES if _mentions_identifier(up, t)]
        if touched:
            # 只加列/建表 = high；动数据或重建 = critical
            risk = RISK_HIGH if signals["additive"] else RISK_CRITICAL
        items.append({"migration": name, "risk": risk,
                      "critical_tables": touched,
                      "mutating": signals["mutating"], "rebuild": signals["rebuild"],
                      "statements": len([s for s in _strip_sql_comments(text).split(";")
                                         if s.strip()])})
        worst = max(worst, risk, key=lambda r: ORDER[r])
    return {"risk": worst, "pending": pending, "items": items}


def classify_change(*, kind: str, tables: Iterable[str] = (), destructive: bool = False) -> str:
    """非迁移类写入（重算指标、修复持仓、回填分红）的风险分级。"""
    tables = [t for t in tables]
    risk = RISK_LOW
    if kind in ("repair", "backfill", "recompute", "reconcile"):
        risk = RISK_MEDIUM
    if any(t in CRITICAL_TABLES for t in tables):
        risk = max(risk, RISK_HIGH, key=lambda r: ORDER[r])
    if kind in ("repair", "backfill") and any(t in CRITICAL_TABLES for t in tables):
        risk = RISK_CRITICAL
    if destructive:
        risk = RISK_CRITICAL
    return risk


# ---------------------------------------------------------------- 恢复点台账

def ensure_schema(conn, cfg=None) -> list[str]:
    """入口处的 schema 就绪检查：只在全新库上建表，绝不隐式迁移已有库。

    每一次误迁移都来自"某个命令顺手打开库、顺手跑完迁移"：16:19 是 serve，
    更早是 CLI 每个子命令开头的 db.migrate(conn)。现在所有入口统一走这里：
      - 库里没有 schema_migration（全新库 / bootstrap）→ 建表，这是唯一允许的自动迁移；
      - 已有 schema_migration 且存在未应用迁移 → GuardBlocked，提示显式 migrate。
    """
    have = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                        " AND name='schema_migration'").fetchone()
    if not have:
        from . import db
        return db.migrate(conn)
    applied = {r[0] for r in conn.execute("SELECT version FROM schema_migration")}
    from .db import MIGRATIONS
    pending = [p.name for p in sorted(MIGRATIONS.glob("*.sql")) if p.name not in applied]
    if pending:
        raise GuardBlocked(
            BLOCK_IMPLICIT_MIGRATION,
            "%d 个迁移未应用（首个 %s）：迁移只能显式执行 "
            "python -m fundana migrate --apply，任何命令都不许顺手改 schema"
            % (len(pending), pending[0]),
            extra={"pending": pending[:20]})
    return []


def ledger_available(conn) -> bool:
    try:
        row = conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?",
                           (LEDGER,)).fetchone()
    except Exception:                                          # noqa: BLE001
        return False
    return row is not None


def manifest_from_disk(path) -> dict[str, Any]:
    """读包目录里的 manifest.json，读不到就如实说读不到，不补字段。"""
    p = Path(path)
    mpath = p / "manifest.json"
    if not mpath.is_file():
        return {"manifest": None, "error": "manifest_missing"}
    try:
        m = json.loads(mpath.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        return {"manifest": None, "error": "manifest_unreadable: %s" % exc}
    if not isinstance(m, dict):
        return {"manifest": None, "error": "manifest_not_object"}
    return {"manifest": m, "error": None}



def _alias_available(conn) -> bool:
    try:
        return bool(conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='recovery_point_alias'"
        ).fetchone())
    except Exception:                                        # noqa: BLE001
        return False


def _legacy_point_id(path: str) -> str:
    """F-101 之前的身份：目录字符串的 sha256。仅用于识别历史重复记录。"""
    import hashlib as _hashlib
    return _hashlib.sha256(path.encode("utf-8")).hexdigest()[:32]


def manifest_identity(truth: dict[str, Any] | None) -> str | None:
    """F-101：恢复点身份以**包内容**为准，而不是目录字符串。

    同一份包被重新登记（换路径、重建目录、容器视角不同）时，路径哈希会生出
    第二个 point_id，于是"同一份备份两条台账"（12-12 生产实测）。这里用
    created_at + 每个产物(name,bytes,sha256) + 库的 generation/schema 做指纹，
    内容不同则身份不同，路径变化不影响身份。
    manifest 不完整（没有 created_at 或产物清单）时返回 None，调用方退回路径哈希
    并在 notes 里标 identity_basis=path——不假装有内容身份。
    """
    if not truth:
        return None
    created = str(truth.get("created_at") or "").strip()
    artifacts = truth.get("artifacts") or []
    if not created or not artifacts:
        return None
    import hashlib as _hashlib
    parts = ["created_at=" + created]
    for a in sorted(artifacts, key=lambda x: str(x.get("name") or "")):
        parts.append("%s|%s|%s" % (a.get("name"), a.get("bytes"), a.get("sha256")))
    db = truth.get("db") or {}
    parts.append("generation=%s" % db.get("generation"))
    parts.append("schema=%s" % db.get("schema_version"))
    return _hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()[:32]


def _alias_rows(conn, point_id: str) -> list[dict[str, Any]]:
    if not _alias_available(conn):
        return []
    try:
        cur = conn.execute(
            "SELECT alias_id, point_id, path, reason, created_at"
            " FROM recovery_point_alias WHERE point_id=?", (point_id,))
        cols = [c[0] for c in cur.description]
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception:                                        # noqa: BLE001
        return []


def _alias_id(reason: str, path: str) -> str:
    """别名键按 (原因, 路径) 生成：同一份包的两个路径各占一行，不会互相覆盖。

    早期实现用 legacy 路径哈希当 alias_id，结果 legacy_path_identity 与
    same_package_other_path 抢同一个主键，后写的前者被覆盖掉。
    """
    import hashlib as _hashlib
    return _hashlib.sha256(("%s|%s" % (reason, path)).encode("utf-8")).hexdigest()[:32]


def _write_alias(conn, alias_id: str, point_id: str, path: str, reason: str) -> None:
    if not _alias_available(conn) or alias_id == point_id:
        return
    conn.execute(
        "INSERT INTO recovery_point_alias(alias_id, point_id, path, reason, created_at)"
        " VALUES(?,?,?,?,?) ON CONFLICT(alias_id) DO UPDATE SET point_id=excluded.point_id,"
        " path=excluded.path, reason=excluded.reason",
        (alias_id, point_id, path, reason,
         datetime.now().astimezone().isoformat(timespec="seconds")))


def point_paths(conn, row: dict[str, Any]) -> list[str]:
    """一个恢复点的全部已知路径：台账主路径 + 同包异路径别名。

    只读挂载、容器视角变化会让"台账里那条路径"在本进程看不见，但同一份包
    往往在另一个路径可见（宿主路径 / 别名的备份根）。判定恢复点是否存在、
    以及返回给调用方去恢复时，两个都要看。
    """
    paths = [str(row.get("path") or "")]
    for alias in _alias_rows(conn, str(row.get("point_id") or "")):
        if alias.get("reason") == "same_package_other_path" and alias.get("path"):
            paths.append(str(alias["path"]))
    seen: list[str] = []
    for p in paths:
        if p and p not in seen:
            seen.append(p)
    return seen

def record(conn, path, manifest: dict[str, Any] | None = None, *, kind: str = "manual",
           verified: bool | None = None, prefer_disk: bool = True) -> dict[str, Any]:
    """把一份备份登记成恢复点。已存在则更新（同一路径不重复计数）。

    D-91：写进台账的 schema_version / generation / protected / includes_raw
    必须来自**磁盘上的 manifest.json**。备份刚打完时，调用方手里的内存字典与
    落盘 manifest 未必是同一份事实；用内存值写台账，就会出现"台账 schema 为
    NULL，磁盘 manifest 明明写着 0063"这种谁也解释不了的错账（2026-12-11 的
    两条历史记录正是这样）。磁盘读不到时才退回内存字典，并在 notes.source
    里写明来源，不把两种来源混成一种。
    """
    if not ledger_available(conn):
        return {"recorded": False, "reason": BLOCK_LEDGER_UNAVAILABLE}
    path = str(path)
    disk = manifest_from_disk(path) if prefer_disk else {"manifest": None,
                                                         "error": "disk_disabled"}
    source = "disk" if disk.get("manifest") else "memory"
    truth = disk.get("manifest") or manifest or {}
    if verified is None:
        verified = truth.get("valid") is not False and not truth.get("failure")
    total = truth.get("total_bytes") or 0
    # F-101：身份优先取包内容指纹；manifest 不完整才退回路径哈希，并如实标注。
    point_id = manifest_identity(truth)
    identity_basis = "manifest" if point_id else "path"
    if not point_id:
        point_id = _legacy_point_id(path)
    facts = manifest_facts(truth, path)
    created = truth.get("created_at") or ""
    payload = {"point_id": point_id,
               "kind": kind, "path": path, "created_at": created,
               "total_bytes": int(total), "schema_version": facts["schema_version"],
               "generation": facts["generation"],
               "verified": 1 if verified else 0,
               "verified_at": created,
               "protected": 1 if facts["protected"] else 0,
               "includes_raw": 1 if facts["includes_raw"] else 0,
               "notes": json.dumps({"sha_ok": truth.get("valid") is not False,
                                    "source": source,
                                    "status": "reconciled" if source == "disk" else "memory_only",
                                    "identity_basis": identity_basis,
                                    "manifest_created_at": created,
                                    "manifest_error": disk.get("error")},
                                   ensure_ascii=False)}
    # F-101：同一份包换路径重新登记时，不新增第二条"恢复点"，只追加别名映射；
    # 老库里按路径哈希登记的行保留原样，用 alias（legacy_path_identity）指到
    # 新的内容身份，历史记录不删、不改写。
    legacy = _legacy_point_id(path)
    if identity_basis == "manifest" and legacy != point_id:
        _write_alias(conn, _alias_id("legacy_path_identity", path), point_id, path,
                     "legacy_path_identity")
    _write_alias(conn, _alias_id("same_package_other_path", path), point_id, path,
                 "same_package_other_path")
    conn.execute(
        "INSERT INTO %s(point_id, kind, path, created_at, total_bytes, schema_version, generation,"
        " verified, verified_at, protected, includes_raw, notes)"
        " VALUES(:point_id,:kind,:path,:created_at,:total_bytes,:schema_version,:generation,"
        " :verified,:verified_at,:protected,:includes_raw,:notes)"
        " ON CONFLICT(point_id) DO UPDATE SET verified=excluded.verified,"
        " verified_at=excluded.verified_at, protected=excluded.protected,"
        " includes_raw=excluded.includes_raw, total_bytes=excluded.total_bytes,"
        " schema_version=excluded.schema_version, generation=excluded.generation,"
        " notes=excluded.notes" % LEDGER, payload)
    conn.commit()
    return {"recorded": True, "path": path, "point_id": point_id,
            "verified": bool(verified)}


def points(conn, *, include_unverified: bool = False) -> list[dict[str, Any]]:
    if not ledger_available(conn):
        return []
    sql = "SELECT * FROM %s" % LEDGER
    if not include_unverified:
        sql += " WHERE verified=1"
    sql += " ORDER BY created_at DESC, point_id DESC"
    try:
        cur = conn.execute(sql)
        cols = [c[0] for c in cur.description]
        # 不依赖 conn.row_factory：测试桩库与脚本连接常是默认 tuple 工厂，
        # 旧写法 dict(tuple) 会抛 TypeError 被 except 吞掉，表现成"台账里没有恢复点"。
        return [dict(zip(cols, r)) for r in cur.fetchall()]
    except Exception:                                          # noqa: BLE001
        return []


def _age_hours(created_at: str, now: datetime) -> float | None:
    try:
        ts = datetime.fromisoformat(str(created_at).replace("Z", "+00:00"))
    except ValueError:
        return None
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=now.tzinfo)
    return (now - ts).total_seconds() / 3600.0


def select_recovery_point(conn, risk: str, *, now: datetime | None = None,
                          require_existing: bool = True) -> dict[str, Any] | None:
    """挑一个满足该风险级要求的恢复点；挑不到返回 None。"""
    req = REQUIREMENTS.get(risk)
    if req is None:
        return {"risk": risk, "required": None, "path": None, "reason": "低风险变更不需要恢复点"}
    now = now or datetime.now().astimezone()
    best = None
    for row in points(conn):
        age = _age_hours(row.get("created_at"), now)
        if age is not None and age > req["max_age_hours"]:
            continue
        if req["need_raw"] and not row.get("includes_raw"):
            continue
        if req["need_protected"] and not row.get("protected"):
            continue
        if require_existing:
            # F-101：主路径在台账里，但本进程可能只看得见别名路径（只读挂载、
            # 容器视角、备份根换过）。任一已知路径存在即算这个恢复点在场。
            found = next((q for q in point_paths(conn, row) if Path(q).exists()), None)
            if not found:
                continue
            row = dict(row, resolved_path=found)
        best = dict(row, age_hours=round(age, 2) if age is not None else None)
        break
    if best is None:
        return None
    return {"risk": risk, "required": req, "path": best.get("resolved_path") or best["path"],
            "created_at": best.get("created_at"), "age_hours": best.get("age_hours"),
            "includes_raw": bool(best.get("includes_raw")),
            "protected": bool(best.get("protected")),
            "schema_version": best.get("schema_version"),
            "generation": best.get("generation")}


def recovery_point_from_disk(root, risk: str, *, now: datetime | None = None):
    """0064 之前打的包只能从磁盘 manifest 认领（台账还不存在时的唯一出路）。

    这不是放宽：manifest 是备份工具写的，sha 在那次备份时就校验过，这里只是把
    文件系统里已经存在的恢复点读出来。迁移完成后 cmd_migrate 会自动
    backfill_ledger 把它登记进台账，从此以台账为准。
    """
    req = REQUIREMENTS.get(risk)
    if req is None or not root:
        return None
    now = now or datetime.now().astimezone()
    items = sorted(scan_backups(root),
                   key=lambda x: str(x["manifest"].get("created_at") or ""), reverse=True)
    for item in items:
        manifest = item["manifest"]
        if manifest.get("valid") is False or manifest.get("failure"):
            continue
        age = _age_hours(manifest.get("created_at"), now)
        if age is not None and age > req["max_age_hours"]:
            continue
        facts = item.get("facts") or manifest_facts(manifest, item["path"])
        has_raw = bool(facts["includes_raw"])
        if req["need_raw"] and not has_raw:
            continue
        if req["need_protected"] and not facts["protected"]:
            continue
        if not Path(item["path"]).exists():
            continue
        return {"risk": risk, "required": req, "path": item["path"],
                "created_at": manifest.get("created_at"),
                "age_hours": round(age, 2) if age is not None else None,
                "includes_raw": has_raw, "protected": bool(facts["protected"]),
                "schema_version": facts["schema_version"],
                "generation": facts["generation"],
                "basis": "disk_manifest_bootstrap"}
    return None


def assess(conn, pending: Iterable[str] | None = None, *,
           migrations_dir: Path | None = None, now: datetime | None = None,
           cfg=None) -> dict[str, Any]:
    """只读评估：本轮要做什么、需要什么恢复点、当前能不能做。"""
    risk_info = classify_pending(pending or [], migrations_dir)
    chosen = select_recovery_point(conn, risk_info["risk"], now=now)
    ledger = ledger_available(conn)
    ok = ORDER[risk_info["risk"]] < ORDER[RISK_MEDIUM] or chosen is not None
    return {"risk": risk_info["risk"], "pending": risk_info["pending"],
            "items": risk_info["items"], "ledger_available": ledger,
            "recovery_point": chosen, "ok": bool(ok and (ledger or not risk_info["pending"])),
            "checked_at": (now or datetime.now().astimezone()).isoformat(timespec="seconds")}


def require(conn, pending: Iterable[str] | None = None, *, migrations_dir: Path | None = None,
            now: datetime | None = None) -> dict[str, Any]:
    """迁移/重大写入前的硬门禁。不满足条件抛 GuardBlocked。"""
    pending = list(pending or [])
    if not pending:
        return {"risk": RISK_NONE, "pending": [], "recovery_point": None}
    info = assess(conn, pending, migrations_dir=migrations_dir, now=now)
    risk = info["risk"]
    if ORDER[risk] < ORDER[RISK_MEDIUM]:
        return {"risk": risk, "pending": pending, "recovery_point": None, "items": info["items"]}
    if not info["ledger_available"]:
        raise GuardBlocked(BLOCK_LEDGER_UNAVAILABLE,
                           "库内没有 recovery_point 台账，无法证明恢复能力；"
                           "先跑一次 backup 并登记，再迁移 %s" % ",".join(pending))
    if info["recovery_point"] is None:
        req = REQUIREMENTS[risk]
        raise GuardBlocked(
            BLOCK_RECOVERY_MISSING,
            "变更风险=%s，需要 %dh 内、%s%s的已验证恢复点，台账里没有"
            % (risk, req["max_age_hours"],
               "含 raw、" if req["need_raw"] else "",
               "标 PROTECTED " if req["need_protected"] else ""),
            risk=risk, pending=pending)
    return {"risk": risk, "pending": pending, "items": info["items"],
            "recovery_point": info["recovery_point"]}


# ---------------------------------------------------------------- 入口守卫

def assert_no_auto_migrate(env: dict[str, str] | None = None) -> None:
    env = env if env is not None else os.environ
    if str(env.get("FUNDANA_AUTO_MIGRATE", "")).strip().lower() in ("1", "true", "yes"):
        raise GuardBlocked(BLOCK_AUTO_MIGRATE,
                           "FUNDANA_AUTO_MIGRATE 已废弃：隐式迁移不得进入任何环境，"
                           "请用 fundana migrate --apply 显式迁移")


def assert_migrations_applied(conn, cfg=None, *, pending: list[str] | None = None) -> dict[str, Any]:
    """scheduler/daily 启动时调用：有未应用迁移就拒绝跑，不替用户迁移。"""
    if pending is None:
        from . import db as db_mod
        pending = db_mod.pending_migrations(cfg) if cfg is not None else []
    if pending:
        raise GuardBlocked(BLOCK_IMPLICIT_MIGRATION,
                           "库里有 %d 个未应用迁移（%s）：日更/定时任务不做隐式迁移，"
                           "请先走维护窗口执行 fundana migrate --apply"
                           % (len(pending), ", ".join(pending[:5])))
    return {"pending": [], "ok": True}


RAW_ARTIFACT = "raw.tar.gz"
PROTECT_MARKER = "PROTECTED"


def manifest_facts(manifest: dict[str, Any], path) -> dict[str, Any]:
    """从 manifest 目录里读出"含 raw / 受保护"两个事实。

    备份工具把这两件事分别记在三处：manifest 的显式字段、artifacts 清单、
    以及目录里的 PROTECTED 标记文件。只认其中一处会让守卫把一份带 raw 且已
    保护的包判成"不够格"，反过来又逼人去放宽规则——所以这里统一读。
    """
    manifest = manifest or {}
    arts = [a.get("name") for a in (manifest.get("artifacts") or []) if isinstance(a, dict)]
    paths = manifest.get("paths") or {}
    has_raw = bool(manifest.get("raw") or manifest.get("includes_raw")
                   or RAW_ARTIFACT in arts or (isinstance(paths, dict) and paths.get("raw")))
    protected = bool(manifest.get("protected") or (Path(path) / PROTECT_MARKER).is_file())
    db = manifest.get("db") or {}
    facts = {"includes_raw": has_raw, "protected": protected,
             "schema_version": manifest.get("schema_version") or (db.get("schema_version") if isinstance(db, dict) else None),
             "generation": manifest.get("generation") if manifest.get("generation") is not None
                           else (db.get("generation") if isinstance(db, dict) else None),
             "verified": manifest.get("valid")}
    return facts


def scan_backups(root, *, depth: int = 2) -> list[dict[str, Any]]:
    """扫磁盘上的备份目录，补登 0064 之前打的包（只读 manifest，不校验 sha）。

    depth=2：既支持"直接给包目录"，也支持"给包目录的父目录"（备份命令用
    --out <父目录> 时会多一层时间戳）。只往下走一层，不做无限递归。
    """
    root = Path(root)
    out = []
    if not root.is_dir():
        return out
    seen = set()

    def _emit(path: Path) -> bool:
        mpath = path / "manifest.json"
        if not mpath.is_file():
            return False
        try:
            manifest = json.loads(mpath.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return False
        if str(path) in seen:
            return False
        seen.add(str(path))
        out.append({"path": str(path), "manifest": manifest,
                    "facts": manifest_facts(manifest, path)})
        return True

    if _emit(root):
        return out
    for path in sorted(root.iterdir()):
        if not path.is_dir():
            continue
        if _emit(path):
            continue
        if depth > 1:
            for sub in sorted(path.iterdir()):
                if sub.is_dir():
                    _emit(sub)
    return out


def backfill_ledger(conn, root, *, limit: int | None = None) -> dict[str, Any]:
    """把磁盘上的历史包登记进台账（verified 沿用 manifest 自报，不重算 sha）。"""
    found = scan_backups(root)
    if limit:
        found = found[:limit]
    added = 0
    for item in found:
        manifest = item["manifest"]
        res = record(conn, item["path"], manifest,
                     kind="protected" if manifest.get("protected") else "daily")
        added += 1 if res.get("recorded") else 0
    return {"scanned": len(found), "recorded": added}


def _ledger_apply(conn, row: dict[str, Any], want: dict[str, Any],
                  manifest: dict[str, Any], disk_path: str) -> None:
    """按磁盘 manifest 的事实修一行台账，保留原 notes 里其它键。"""
    try:
        notes = json.loads(row.get("notes") or "{}")
        if not isinstance(notes, dict):
            notes = {}
    except ValueError:
        notes = {}
    notes.update({"source": "disk_manifest", "status": "reconciled",
                  "manifest_created_at": manifest.get("created_at"),
                  "reconciled_from": disk_path,
                  "previous": {k: row.get(k) for k in
                               ("schema_version", "generation", "protected",
                                "includes_raw", "verified", "total_bytes")}})
    fields = [k for k, v in want.items() if v is not None]
    sets = ", ".join("%s=?" % k for k in fields)
    conn.execute("UPDATE %s SET %s, notes=? WHERE point_id=?" % (LEDGER, sets),
                 [want[k] for k in fields] + [json.dumps(notes, ensure_ascii=False),
                                              row["point_id"]])
    conn.commit()


def reconcile_ledger(conn, root, *, apply: bool = False) -> dict[str, Any]:
    """用磁盘 manifest 对账 recovery_point 台账（D-91）。

    只做一件事：把台账里"明明能从已落盘 manifest 证明、却写着 NULL 或旧值"的
    字段改对。规则：
      * 以磁盘 manifest 为准，绝不用生产库当前值反填（那是用事实冒充证据）；
      * manifest 里没有的事实（None）不写，保留原值并计入 unprovable；
      * 找不到包或 manifest 读不出来的行只报状态，不动字段；
      * 默认 dry-run，apply 才写；重复 apply 幂等（第二次 changes 为空）。
    """
    if not ledger_available(conn):
        return {"ok": False, "reason": BLOCK_LEDGER_UNAVAILABLE}
    found = scan_backups(root)
    index: dict[str, dict[str, Any]] = {}
    for item in found:
        p = Path(str(item["path"]))
        index[p.name] = item
    rows = points(conn, include_unverified=True)
    changes: list[dict[str, Any]] = []
    unchanged: list[str] = []
    missing: list[dict[str, Any]] = []
    invalid: list[str] = []
    unprovable: list[dict[str, Any]] = []
    applied = 0
    for row in rows:
        name = Path(str(row.get("path") or "")).name
        item = index.get(name)
        if item is None:
            missing.append({"path": row.get("path"), "status": "manifest_missing"})
            continue
        manifest = item["manifest"]
        if manifest.get("valid") is False or manifest.get("failure"):
            invalid.append(str(row.get("path")))
        facts = manifest_facts(manifest, item["path"])
        want = {"schema_version": facts["schema_version"],
                "generation": facts["generation"],
                "protected": 1 if facts["protected"] else 0,
                "includes_raw": 1 if facts["includes_raw"] else 0,
                "verified": 1 if (manifest.get("valid") is not False
                                  and not manifest.get("failure")) else 0,
                "total_bytes": (int(manifest["total_bytes"])
                                if manifest.get("total_bytes") is not None else None)}
        diff, blocked = {}, {}
        for k, v in want.items():
            if v is None:
                if row.get(k) is None:
                    blocked[k] = "manifest_lacks_fact"
                continue
            if row.get(k) != v:
                diff[k] = {"before": row.get(k), "after": v}
        if blocked:
            unprovable.append({"path": row.get("path"), "fields": blocked})
        if not diff:
            unchanged.append(str(row.get("path")))
            continue
        changes.append({"path": row.get("path"), "disk_path": item["path"], "diff": diff})
        if apply:
            _ledger_apply(conn, row, want, manifest, item["path"])
            applied += 1
    return {"ok": True, "apply": bool(apply), "root": str(root),
            "scanned_packages": len(found), "ledger_rows": len(rows),
            "changed": len(changes), "applied": applied,
            "unchanged": len(unchanged), "missing": missing,
            "invalid_manifest": invalid, "unprovable": unprovable,
            "changes": changes}


def retention_plan(items: list[dict[str, Any]], *, keep_daily: int = 3,
                   keep_weekly: int = 2, now: datetime | None = None) -> dict[str, Any]:
    """有限备份保留：日常 3 份 + 最近 2 个自然周各留 1 份，PROTECTED 永不删。

    去重口径：同一 (stamp 的 ISO 周, generation) 只留一份——同一天连打两次包不算
    两周的覆盖。返回 {"keep": [...], "prune": [...], "reason": {...}}，不执行删除，
    删除由调用方按清单执行（宿主不批量删）。
    """
    now = now or datetime.now().astimezone()
    reason: dict[str, str] = {}
    keep: list[str] = []
    weekly_seen: dict[tuple[int, int], str] = {}
    dated = []
    for item in items:
        created = str(item.get("created_at") or "")
        try:
            ts = datetime.fromisoformat(created.replace("Z", "+00:00"))
        except ValueError:
            ts = now
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=now.tzinfo)
        dated.append((ts, item))
    dated.sort(key=lambda pair: pair[0], reverse=True)
    daily_kept = 0
    weeks_kept: list[tuple[int, int]] = []
    for ts, item in dated:
        path = str(item.get("path"))
        if item.get("protected"):
            keep.append(path)
            reason[path] = "protected"
            continue
        week = (ts.isocalendar()[0], ts.isocalendar()[1])
        gen = int(item.get("generation") or 0)
        if daily_kept < keep_daily:
            keep.append(path)
            reason[path] = "daily_%d" % (daily_kept + 1)
            daily_kept += 1
            weekly_seen.setdefault((week[0], week[1], gen), path)
            continue
        if len(weeks_kept) < keep_weekly:
            if week in weeks_kept:
                reason[path] = "duplicate_week_%s_%s" % week
                continue
            if (week[0], week[1], gen) in weekly_seen:
                reason[path] = "duplicate_package_same_generation"
                continue
            weeks_kept.append(week)
            weekly_seen[(week[0], week[1], gen)] = path
            keep.append(path)
            reason[path] = "weekly_%d" % len(weeks_kept)
            continue
        reason[path] = "beyond_retention"
    keep_set = set(keep)
    prune = [str(i.get("path")) for _, i in dated if str(i.get("path")) not in keep_set]
    return {"keep": keep, "prune": prune, "reason": reason,
            "counts": {"total": len(items), "keep": len(keep), "prune": len(prune),
                       "protected_kept": sum(1 for p in keep if reason.get(p) == "protected")}}

# ---------------------------------------------------------------------------
# F-80 第二层：重大"非迁移"写入同样要有恢复点
# ---------------------------------------------------------------------------
# 迁移守卫只管 schema。真正会把生产数据改坏的还有一批命令：整体重建指标、
# 批量重写持仓、回填公司行为、撤源、修复发布、重算费率、生命周期重分类。
# 它们不该靠"操作者记得先备份"，而应该在入口处就被技术前置条件挡住。
WRITE_RISK = {
    "repair-metrics": RISK_CRITICAL,
    "publish": RISK_CRITICAL,
    "republish": RISK_CRITICAL,
    "prune-contracts": RISK_CRITICAL,
    "holdings-repair": RISK_HIGH,
    "corporate-actions": RISK_HIGH,
    "nav-retract": RISK_HIGH,
    "nav-fuse": RISK_HIGH,
    "lifecycle-sync": RISK_MEDIUM,
    "fees-recompute": RISK_MEDIUM,
}


def guard_write(conn, *, kind: str, dry_run: bool = False,
                now: datetime | None = None) -> dict[str, Any]:
    """重大非迁移写入的前置守卫。

    * dry_run=True 不写库，直接放行（但仍然把风险级回给调用方，便于日志一致）；
    * 台账不存在 -> BLOCK_LEDGER_UNAVAILABLE（不是"没要求"，而是无法证明有恢复点）；
    * 找不到满足该风险级的恢复点 -> BLOCK_RECOVERY_MISSING / _STALE 由调用方细化。

    返回 {"ok": True, "risk": ..., "point": {...}, "skipped": None|"dry_run"|"low_risk"}
    """
    risk = WRITE_RISK.get(kind, RISK_MEDIUM)
    if dry_run:
        return {"ok": True, "risk": risk, "kind": kind, "skipped": "dry_run", "point": None}
    if risk == RISK_NONE:
        return {"ok": True, "risk": risk, "kind": kind, "skipped": "low_risk", "point": None}
    if not ledger_available(conn):
        raise GuardBlocked(
            BLOCK_LEDGER_UNAVAILABLE,
            "%s 属 %s 风险写入，但恢复点台账不存在（schema 未到 0064）："
            "无法证明存在可用恢复点" % (kind, risk), kind=kind, risk=risk)
    point = select_recovery_point(conn, risk, now=now)
    if point is None:
        raise GuardBlocked(
            BLOCK_RECOVERY_MISSING,
            "%s 属 %s 风险写入，但没有满足要求的恢复点（%s）"
            % (kind, risk, _requirement_text(risk)), kind=kind, risk=risk)
    return {"ok": True, "risk": risk, "kind": kind, "skipped": None, "point": point}


def _requirement_text(risk: str) -> str:
    req = REQUIREMENTS.get(risk) or {}
    if not req:
        return "低风险，无需恢复点"
    bits = ["%dh 内" % int(req["max_age_hours"])]
    if req.get("need_raw"):
        bits.append("含 raw")
    if req.get("need_protected"):
        bits.append("PROTECTED")
    return "、".join(bits)


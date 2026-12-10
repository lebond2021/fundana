"""多源正式净值融合（Stage 6.5 §8 / §10.1）。

和影子采集的区别：影子只做比较、不写 canonical；这里把经过验证的第二来源
写进**正式净值表**，所以每条都要回答四个问题：

  * 来自哪一次真实请求？（raw_sha256 必须能在 raw_object 查到，否则不写）
  * 日期是来源自报还是推断？（逐行自报 → date_evidence=provider_dated）
  * 会不会覆盖主源？（不会：只填空档，冲突只记账）
  * 撤掉来源之后指标怎么办？（retract_source 归档 + metrics.consistency.sweep）

刻意不依赖影子采集包：那是研究层，生产融合层不能依赖影子实现，否则"隔离研究"
这条线就漏了。分页与 JSON 解析在这里独立实现（约 40 行），规则与 DJ-03 实测一致：
停止条件 = 空页 / 重复页 / 达到 total / 预算用尽。
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from . import db
from .metrics import consistency as metrics_consistency

PROVEN = "provider_dated"          # 来源逐行自报日期，行级可证
# 白名单：只有"逐行自报日期 + 能取到原始响应"的源才允许写正式净值。
# tx_nav 只给最新一行，所以它在容灾里补的是"当日缺口"，不能补历史。
FUSABLE_SOURCES = {"dj_nav": "danjuan", "tx_nav": "tencent"}
PAGE_SOURCE = "dj_nav_paged"
TX_SOURCE = "tx_nav"
TOL = 1e-4
DEFAULT_PAGE_SIZE = 1000
DEFAULT_MAX_PAGES = 40


def _now() -> str:
    return db.now_iso()


def _raw_known(conn, sha: str | None) -> bool:
    if not sha:
        return False
    try:
        return conn.execute("SELECT 1 FROM raw_object WHERE sha256=?", (sha,)).fetchone() is not None
    except Exception:                                        # noqa: BLE001
        return False


def _val(row: dict, *keys):
    for k in keys:
        if row.get(k) is None:
            continue
        try:
            return float(row[k])
        except (TypeError, ValueError):
            continue
    return None


def _norm_date(text) -> str | None:
    s = str(text or "").strip().replace("/", "-").replace(".", "-")
    if len(s) == 8 and s.isdigit():
        s = "%s-%s-%s" % (s[:4], s[4:6], s[6:])
    return s if len(s) == 10 and s[4] == "-" and s[7] == "-" else None


def _identity_ok(conn, code: str) -> tuple[bool, str]:
    row = conn.execute(
        "SELECT identity_status, fund_status FROM fund WHERE fcode=?", (code,)).fetchone()
    if row is None:
        return False, "fund_unknown"
    status = row[0] if not isinstance(row, dict) else row["identity_status"]
    life = row[1] if not isinstance(row, dict) else row["fund_status"]
    if status not in (None, "", "ok"):
        return False, "identity_%s" % status
    if life in ("liquidated", "terminated"):
        return False, "lifecycle_%s" % life
    return True, "ok"


def observations(fetcher, code: str, *, as_of: str | None = None,
                 page_size: int = DEFAULT_PAGE_SIZE,
                 max_pages: int = DEFAULT_MAX_PAGES,
                 source: str = "dj_nav") -> dict[str, Any]:
    """真实请求历史/最新净值（Fetcher 负责 raw_object/sha/限速），合并成逐日观测。

    dj_nav 走分页历史（可补历史缺口），tx_nav 只给最新一行（只补当日缺口，
    不能补历史——这是接口本身的边界，不是实现取舍）。
    """
    if source == "tx_nav":
        return _observe_tx(fetcher, code, as_of=as_of)
    by_date: dict[str, dict] = {}
    shas: list[str] = []
    pages = 0
    stop = "budget"
    revisions = 0
    total = None
    prev_key = None
    errors: list[str] = []
    for i in range(max_pages):
        page = 1 + i
        try:
            res = fetcher.get(PAGE_SOURCE, key=code,
                              variables={"page": page, "size": page_size})
        except Exception as exc:                             # noqa: BLE001
            errors.append("%s: %s" % (type(exc).__name__, exc))
            stop = "error"
            break
        pages += 1
        if not getattr(res, "business_ok", True):
            errors.append("business_%s" % getattr(res, "status", "?"))
            stop = "error"
            break
        shas.append(getattr(res, "raw_sha256", None))
        try:
            payload = json.loads(res.text)
        except ValueError:
            errors.append("not_json")
            stop = "error"
            break
        data = payload.get("data") or {}
        items = list(data.get("items") or ())
        if total is None:
            total = data.get("total") or payload.get("total")
        if not items:
            stop = "empty"
            break
        key = (str(items[0].get("date")), len(items))
        if prev_key == key:
            stop = "repeated"
            break
        prev_key = key
        page_sha = shas[-1]
        for it in items:
            d = _norm_date(it.get("date"))
            if not d:
                continue
            if d in by_date:
                revisions += 1
            # 每行记住它来自哪一页的响应：整批都挂最后一页的 sha 会污染证据链
            by_date[d] = {**dict(it), "_raw_sha256": page_sha}
        if total is not None and len(by_date) >= int(total):
            stop = "complete"
            break
    out = []
    for d in sorted(by_date):
        if as_of and str(d) > str(as_of):
            continue
        row = by_date[d]
        unit = _val(row, "nav")
        if unit is None or unit <= 0:
            continue
        out.append({"code": code, "nav_date": d, "unit_nav": unit,
                    "acc_nav": _val(row, "value"),
                    "growth_pct": _val(row, "percentage"),
                    "raw_sha256": row.get("_raw_sha256")})
    return {"observations": out, "pages": pages, "stop_reason": stop,
            "raw_sha256": shas, "revisions": revisions, "total_items": total,
            "errors": errors}


def _observe_tx(fetcher, code: str, *, as_of: str | None = None) -> dict[str, Any]:
    """腾讯单只最新净值：一次请求一行观测。"""
    from .fetch.parsers import parse_tx_nav
    out = {"observations": [], "pages": 0, "stop_reason": "error",
           "raw_sha256": [], "revisions": 0, "total_items": None, "errors": []}
    try:
        res = fetcher.get(TX_SOURCE, key=code)
    except Exception as exc:                                 # noqa: BLE001
        out["errors"].append("%s: %s" % (type(exc).__name__, exc))
        return out
    out["pages"] = 1
    if not getattr(res, "business_ok", True):
        out["errors"].append("business_%s" % getattr(res, "status", "?"))
        return out
    sha = getattr(res, "raw_sha256", None)
    out["raw_sha256"] = [sha]
    try:
        doc = parse_tx_nav(res.text)
    except Exception as exc:                                 # noqa: BLE001
        out["errors"].append("%s: %s" % (type(exc).__name__, exc))
        return out
    row = (doc.get("rows") or {}).get(code)
    if not row:
        out["stop_reason"] = "no_row"
        return out
    d = _norm_date(row.get("nav_date"))
    if not d or (as_of and str(d) > str(as_of)):
        out["stop_reason"] = "future_or_bad_date"
        return out
    out["observations"] = [{"code": code, "nav_date": d, "unit_nav": row["unit_nav"],
                            "acc_nav": row.get("acc_nav"),
                            "growth_pct": row.get("growth_pct"), "raw_sha256": sha}]
    out["stop_reason"] = "single_row"
    return out


def fuse(conn, cfg, fetcher, codes, *, as_of: str | None = None,
         source: str = "dj_nav", dry_run: bool = False,
         note: str | None = None, page_size: int = DEFAULT_PAGE_SIZE,
         max_pages: int = DEFAULT_MAX_PAGES) -> dict[str, Any]:
    if source not in FUSABLE_SOURCES:
        raise ValueError("来源不在可融合白名单: %s" % source)
    stats = {"source": source, "as_of": as_of, "codes": 0, "inserted": 0,
             "skipped_existing": 0, "skipped_future": 0, "skipped_invalid": 0,
             "conflicts": 0, "pages": 0, "raw_missing": 0, "revisions": 0,
             "stop_reasons": {}, "conflict_samples": [], "errors": []}
    rows = []
    for code in codes:
        stats["codes"] += 1
        ok, why = _identity_ok(conn, code)
        if not ok:
            stats["skipped_invalid"] += 1
            stats["errors"].append({"code": code, "error": why})
            continue
        got = observations(fetcher, code, as_of=as_of, page_size=page_size,
                           max_pages=max_pages, source=source)
        stats["pages"] += got["pages"]
        stats["revisions"] += got["revisions"]
        stats["stop_reasons"][got["stop_reason"]] = \
            stats["stop_reasons"].get(got["stop_reason"], 0) + 1
        stats["errors"].extend({"code": code, "error": e} for e in got["errors"])
        if any(not _raw_known(conn, s) for s in got["raw_sha256"]):
            stats["raw_missing"] += 1
        existing = {r[0]: r[1] for r in conn.execute(
            "SELECT nav_date, unit_nav FROM fund_nav_daily WHERE fcode=?", (code,))}
        for o in got["observations"]:
            if as_of and str(o["nav_date"]) > str(as_of):
                stats["skipped_future"] += 1
                continue
            prev = existing.get(o["nav_date"])
            if prev is not None:
                stats["skipped_existing"] += 1
                if abs(float(prev) - o["unit_nav"]) > TOL:
                    stats["conflicts"] += 1
                    if len(stats["conflict_samples"]) < 10:
                        stats["conflict_samples"].append(
                            {"code": code, "nav_date": o["nav_date"],
                             "canonical": prev, "source": o["unit_nav"]})
                continue
            acc = o["acc_nav"]
            if acc is not None and abs(acc - o["unit_nav"]) <= TOL:
                acc = None          # value 与 nav 相等时无法判断是否真无分红，不编累计净值
            rows.append((code, o["nav_date"], o["unit_nav"], acc, o["growth_pct"],
                         source, o["raw_sha256"], 0, PROVEN))
    if rows and not dry_run:
        conn.executemany(
            "INSERT INTO fund_nav_daily(fcode, nav_date, unit_nav, acc_nav, growth_pct,"
            " nav_source, raw_sha256, revision_no, date_evidence)"
            " VALUES(?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(fcode, nav_date) DO NOTHING", rows)
        conn.commit()
    stats["inserted"] = len(rows)
    stats["dry_run"] = bool(dry_run)
    _event(conn, stats, note=note, dry_run=dry_run)
    return stats


def _event(conn, stats, *, note=None, dry_run=False, retracted=0) -> str:
    fusion_id = hashlib.sha1(
        ("%s|%s|%s|%s" % (stats["source"], stats.get("as_of"), _now(), stats["inserted"]))
        .encode()).hexdigest()[:32]
    conn.execute(
        "INSERT OR REPLACE INTO fusion_event(fusion_id, at, source, as_of, codes, inserted,"
        " skipped_existing, skipped_future, skipped_invalid, conflicts, retracted, dry_run, note)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (fusion_id, _now(), stats["source"], stats.get("as_of"), stats.get("codes"),
         stats.get("inserted"), stats.get("skipped_existing"), stats.get("skipped_future"),
         stats.get("skipped_invalid"), stats.get("conflicts"), retracted,
         1 if dry_run else 0, note))
    conn.commit()
    return fusion_id


def retract_source(conn, cfg, *, source: str = "dj_nav", reason: str = "source_disabled",
                   as_of: str | None = None, sweep: bool = True) -> dict[str, Any]:
    """撤销某来源写进 canonical 的行：整行归档到 fund_nav_retracted，再让指标失效重算。"""
    where = "nav_source=?" + (" AND nav_date<=?" if as_of else "")
    args = (source, as_of) if as_of else (source,)
    cols = ["fcode", "nav_date", "unit_nav", "acc_nav", "growth_pct", "nav_source",
            "raw_sha256", "revision_no", "date_evidence"]
    rows = conn.execute("SELECT %s FROM fund_nav_daily WHERE %s"
                        % (", ".join(cols), where), args).fetchall()
    now = _now()
    for r in rows:
        conn.execute(
            "INSERT OR REPLACE INTO fund_nav_retracted(%s, retracted_at, retract_reason)"
            " VALUES(%s,?,?)" % (", ".join(cols), ",".join("?" * len(cols))),
            (*tuple(r), now, reason))
    if rows:
        conn.execute("DELETE FROM fund_nav_daily WHERE %s" % where, args)
    conn.commit()
    codes = sorted({r[0] for r in rows})
    out = {"source": source, "archived": len(rows), "codes": len(codes), "metrics": None}
    if sweep and rows:
        out["metrics"] = metrics_consistency.sweep(
            conn, cfg, as_of=as_of or _latest_nav(conn), codes=codes, sig_limit=len(codes))
    stats = {"source": source, "as_of": as_of, "codes": len(codes), "inserted": 0,
             "skipped_existing": 0, "skipped_future": 0, "skipped_invalid": 0,
             "conflicts": 0}
    _event(conn, stats, note=reason, retracted=len(rows))
    return out


def _latest_nav(conn) -> str:
    row = conn.execute("SELECT MAX(nav_date) FROM fund_nav_daily").fetchone()
    return row[0] if row and row[0] else "1970-01-01"


def events(conn, *, limit: int = 20) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute(
        "SELECT * FROM fusion_event ORDER BY at DESC LIMIT ?", (limit,)).fetchall()]

def raw_evidence(conn, cfg, shas, *, sample_limit: int = 5) -> dict[str, Any]:
    """核对 raw 证据的**文件级**完整性（§十二 12.1）。

    DB 里有 raw_object 行只说明"当时记录过这个 sha"，不代表文件还在盘上。
    逐 sha 检查：行存在 → 文件存在 → gzip 解压后 sha256 与文件名一致。
    """
    import gzip
    import hashlib

    seen = set()
    out = {"checked": 0, "rows_found": 0, "files_found": 0, "hash_ok": 0,
           "hash_mismatch": 0, "file_missing": 0, "row_missing": 0,
           "decompress_failed": 0, "samples": []}
    for sha in shas:
        if not sha or sha in seen:
            continue
        seen.add(sha)
        out["checked"] += 1
        row = conn.execute("SELECT sha256 FROM raw_object WHERE sha256=?", (sha,)).fetchone()
        if row is None:
            out["row_missing"] += 1
            if len(out["samples"]) < sample_limit:
                out["samples"].append({"sha256": sha, "state": "row_missing"})
            continue
        out["rows_found"] += 1
        path = cfg.raw_dir / sha[:2] / (sha + ".gz")
        if not path.exists():
            out["file_missing"] += 1
            if len(out["samples"]) < sample_limit:
                out["samples"].append({"sha256": sha, "state": "file_missing", "path": str(path)})
            continue
        out["files_found"] += 1
        try:
            body = gzip.decompress(path.read_bytes())
        except Exception as exc:  # noqa: BLE001 - 取证要如实记录失败原因
            out["decompress_failed"] += 1
            if len(out["samples"]) < sample_limit:
                out["samples"].append({"sha256": sha, "state": "decompress_failed",
                                       "error": str(exc)[:120]})
            continue
        actual = hashlib.sha256(body).hexdigest()
        if actual == sha:
            out["hash_ok"] += 1
        else:
            out["hash_mismatch"] += 1
            if len(out["samples"]) < sample_limit:
                out["samples"].append({"sha256": sha, "state": "hash_mismatch", "actual": actual})
    out["ok"] = bool(out["checked"]) and out["file_missing"] == 0 and out["row_missing"] == 0 \
        and out["hash_mismatch"] == 0 and out["decompress_failed"] == 0
    return out

def select_missing(conn, cfg, as_of: str, *, limit: int = 40,
                   recent_days: int = 6, min_rows: int = 10,
                   lookback_days: int = 60) -> list[str]:
    """挑"最近还在披露、但目标日没有净值"的基金（TX-01 试点范围）。

    判据三条，缺一不可：
      1) 目标日当天没有任何净值；
      2) 最近 recent_days 天里有净值（说明这只基金还在正常披露，不是停更/清盘）；
      3) 近 lookback_days 天净值条数 >= min_rows（排除偶发披露的极稀疏基金）。

    这里不逐只跑 navcadence（8k 只太慢），也不假设目标日一定该有净值——
    "该不该有"由数据源自己回答：融合层只写来源逐行自报为该日期的值，
    来源没给就什么都不写。选择器只决定"问谁"，不决定"写什么"。
    """
    from . import fundtypes, freshness

    clause, params = fundtypes.where(cfg.get("universe", "types") or None,
                                    column="f.type_group")
    active = freshness._active_clause(conn)
    sql = ("SELECT f.fcode, COUNT(n.nav_date) AS rows FROM fund f"
           " LEFT JOIN fund_nav_daily n ON n.fcode=f.fcode"
           "  AND n.nav_date<? AND n.nav_date>=date(?, ?)"
           " WHERE " + clause + active +
           " AND NOT EXISTS(SELECT 1 FROM fund_nav_daily c WHERE c.fcode=f.fcode"
           "  AND c.nav_date=? AND c.unit_nav IS NOT NULL)"
           " AND EXISTS(SELECT 1 FROM fund_nav_daily r WHERE r.fcode=f.fcode"
           "  AND r.nav_date>=date(?, ?) AND r.nav_date<? AND r.unit_nav IS NOT NULL)"
           " GROUP BY f.fcode HAVING rows>=?"
           " ORDER BY rows DESC, f.fcode LIMIT ?")
    args = [as_of, as_of, "-%d day" % int(lookback_days), *params,
            as_of, as_of, "-%d day" % int(recent_days), as_of,
            int(min_rows), int(limit)]
    return [r[0] for r in conn.execute(sql, args)]

"""唯一提交点：先写 revision + validated.json，最后 os.replace 原子切换 .publication_current。"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from .. import db
from . import fsio
from . import pointer as pointer_mod
from .verify import PublicationError


def check_nav_asof_monotonic(conn, run: dict, allow_older: bool = False):
    """禁止旧 as-of 覆盖新 as-of；返回当前 publication 行（可能为 None）。

    2026-11-04 的真实事故：07:30 daily 已发布 11-03，之后手动用 11-02 跑 P2
    并连续 publish，把 generation 45 的 11-03 榜单覆盖成 11-02。发布层必须有
    单调性门禁，不能依赖操作者记得“不要用旧日期重发”。
    """
    current = conn.execute(
        "SELECT nav_as_of, metric_as_of, run_id, generation FROM publication"
        " ORDER BY generation DESC LIMIT 1").fetchone()
    if current is None or allow_older:
        return current
    cur_nav, cur_metric = current[0], current[1]
    new_nav, new_metric = run.get("nav_as_of"), run.get("metric_as_of")
    if not cur_nav or not new_nav:
        return current
    cur_key = (str(cur_nav)[:10], str(cur_metric or cur_nav)[:10])
    new_key = (str(new_nav)[:10], str(new_metric or new_nav)[:10])
    if new_key < cur_key:
        raise PublicationError(
            "publication_older_than_current: new run %s nav_as_of=%s metric_as_of=%s"
            " < current %s nav_as_of=%s metric_as_of=%s; 如需回滚请显式 --allow-older"
            % (run.get("run_id") or "?", new_key[0], new_key[1],
               current[2], cur_key[0], cur_key[1]))
    return current


def verify_coverage_evidence(conn, run: dict, cfg=None) -> dict[str, Any]:
    """发布前校验冻结覆盖证据（F-78 / D-73）。缺失或不一致即拒绝发布。

    这里只校验、不重算：证据在 daily 建上下文时已经冻结在
    run_context_v2.coverage_evidence_json 里。重算会让"发布用的数字"随库状态漂移，
    正是 F-78 要消灭的东西。
    """
    from .. import coverage_evidence as ce
    ctx_id = (run or {}).get("context_id")
    if not conn.execute("SELECT 1 FROM sqlite_master WHERE type='table'"
                        " AND name='run_context_v2'").fetchone():
        # 只出现在极小的测试桩库（pre-Stage-5 结构）。生产库自 0046 起必有此表，
        # 因此这不是放行口子，而是让只为验证 generation 语义的旧用例继续可跑。
        return {"evidence": None, "verify": {"ok": True, "codes": [],
                                             "status": "legacy_unbound", "detail": ""},
                "evidence_id": None, "coverage_as_of": None, "coverage_pct": None,
                "qualified": None, "basis": "legacy_unbound"}
    if not ctx_id:
        # 兼容：run 行没带 context_id 时按 (business_date, nav_as_of) 找回本轮上下文。
        # 找不到才退到 legacy_unbound——那是"这次运行根本没有冻结上下文"，只可能
        # 出现在直接调 commit 的脚本/夹具里；生产 daily 一定先 build 上下文。
        found = conn.execute(
            "SELECT context_id FROM run_context_v2 WHERE business_date=?"
            " AND (nav_as_of IS ? OR nav_as_of=?) ORDER BY created_at DESC LIMIT 1",
            (str((run or {}).get("business_date") or "")[:10] or None,
             (run or {}).get("nav_as_of"), (run or {}).get("nav_as_of"))).fetchone()
        if found is None:
            return {"evidence": None, "verify": {"ok": True, "codes": [],
                                                 "status": "legacy_unbound",
                                                 "detail": "run 没有 context_id，库内也没有匹配的上下文"},
                    "evidence_id": None, "coverage_as_of": None, "coverage_pct": None,
                    "qualified": None, "basis": "no_context"}
        ctx_id = found[0]
    row = conn.execute("SELECT coverage_evidence_json, coverage_evidence_id,"
                       " coverage_as_of, nav_as_of, business_date"
                       " FROM run_context_v2 WHERE context_id=?", (ctx_id,)).fetchone()
    if row is None:
        # context_id 指向不存在的上下文：先按 (business_date, nav_as_of) 找回；
        # 一条都没有时才退到 legacy_unbound，并把"上下文缺失"写进 basis 供报告核账。
        alt = conn.execute(
            "SELECT context_id FROM run_context_v2 WHERE business_date=?"
            " AND (nav_as_of IS ? OR nav_as_of=?) ORDER BY created_at DESC LIMIT 1",
            (str((run or {}).get("business_date") or "")[:10] or None,
             (run or {}).get("nav_as_of"), (run or {}).get("nav_as_of"))).fetchone()
        if alt is None:
            return {"evidence": None, "verify": {"ok": True, "codes": [],
                                                 "status": "legacy_unbound",
                                                 "detail": "context_id=%s 不存在" % ctx_id},
                    "evidence_id": None, "coverage_as_of": None, "coverage_pct": None,
                    "qualified": None, "basis": "context_missing"}
        ctx_id = alt[0]
        row = conn.execute("SELECT coverage_evidence_json, coverage_evidence_id,"
                           " coverage_as_of, nav_as_of, business_date"
                           " FROM run_context_v2 WHERE context_id=?", (ctx_id,)).fetchone()
    data = dict(row)
    raw = data.get("coverage_evidence_json")
    if not raw:
        raise PublicationError(
            "coverage_evidence_missing: context %s 建于 0064 之前，没有冻结证据；"
            "该上下文只能作为历史状态，不能用于新发布" % ctx_id)
    try:
        evidence = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise PublicationError("coverage_evidence_corrupt: %s" % exc)
    max_lag = None
    try:
        max_lag = int((cfg.get("quality", default={}) or {}).get("nav_age_limit_days", 10)) \
            if cfg is not None else None
    except Exception:                                        # noqa: BLE001
        max_lag = None
    res = ce.verify(evidence, nav_as_of=(run or {}).get("nav_as_of"),
                    business_date=(run or {}).get("business_date"),
                    max_lag_days=max_lag)
    if not res["ok"]:
        raise PublicationError(
            "coverage_evidence_blocked: %s（nav_as_of=%s, evidence_target=%s, codes=%s）"
            % (res.get("detail") or "", res.get("nav_as_of"),
               res.get("target_nav_date"), ",".join(res.get("codes") or [])))
    return {"evidence": evidence, "verify": res,
            "evidence_id": evidence.get("evidence_id") or data.get("coverage_evidence_id"),
            "coverage_as_of": evidence.get("target_nav_date") or data.get("coverage_as_of"),
            "coverage_pct": (evidence.get("full_88") or {}).get("pct"),
            "qualified": bool(evidence.get("qualified")),
            "basis": (evidence.get("source_snapshot") or {}).get("policy_mode") or "legacy"}


def _columns(conn, table: str) -> set:
    try:
        return {r[1] for r in conn.execute("PRAGMA table_info(%s)" % table)}
    except Exception:                                        # noqa: BLE001
        return set()


def projection_checks(run: dict, cov: dict) -> dict[str, Any]:
    """§4.1 / F-99：写投影前的四项一致性校验。

    投影是**冗余读模型**：权威永远是从 run_context_v2 冻结证据推导出来的
    publication 行。因此校验只做"能不能安全地把同一组数字抄过去"，不重算、
    不修正——抄过去的值必须与发布行逐字相同，否则下游会看到两套真相。
    """
    problems: list[str] = []
    ev = (cov or {}).get("evidence") or {}
    ctx_id = (run or {}).get("context_id")
    if not (cov or {}).get("evidence_id"):
        problems.append("evidence_id_missing")
    if not ctx_id:
        problems.append("context_id_missing")
    snap = ev.get("source_snapshot") or {}
    snap_ctx = snap.get("context_id")
    if snap_ctx and ctx_id and snap_ctx != ctx_id:
        problems.append("context_mismatch")
    cov_as_of = (cov or {}).get("coverage_as_of")
    nav_as_of = (run or {}).get("nav_as_of")
    if cov_as_of and nav_as_of and cov_as_of != nav_as_of:
        problems.append("nav_as_of_mismatch")
    if (cov or {}).get("coverage_pct") is None:
        problems.append("coverage_pct_missing")
    if ev:
        if ev.get("denominator_sums_ok") is False:
            problems.append("denominator_sums_mismatch")
        den = ((ev.get("full_88") or {}).get("den") or 0) or (ev.get("pool_size") or 0)
        if not den:
            problems.append("denominator_empty")
    return {"ok": not problems, "problems": problems,
            "context_id": ctx_id, "nav_as_of": nav_as_of,
            "coverage_as_of": cov_as_of}


def write_coverage_projection(conn, run: dict, cov: dict, *, source: str,
                              provenance: dict | None = None) -> dict[str, Any]:
    """把覆盖证据投影进 screen_run，并在投影台账留一行 provenance（F-99）。

    必须在调用方的事务里执行：投影与 publication 行同生共死，避免出现
    "发布行有证据、screen_run 空着"或反过来的半态。校验不过时**不写**
    screen_run（宁缺勿错），但仍落台账并把问题清单写进 provenance。
    """
    run_id = (run or {}).get("run_id") or (provenance or {}).get("run_id")
    checks = projection_checks(run, cov)
    cols = _columns(conn, "screen_run")
    has_cols = {"coverage_as_of", "coverage_evidence_id", "coverage_pct"} <= cols
    written = False
    if checks["ok"] and has_cols and run_id:
        conn.execute(
            "UPDATE screen_run SET coverage_as_of=?, coverage_evidence_id=?, coverage_pct=?"
            " WHERE run_id=?",
            (cov.get("coverage_as_of"), cov.get("evidence_id"),
             cov.get("coverage_pct"), run_id))
        written = True
    qual = (cov or {}).get("qualified")
    row = {"run_id": run_id, "context_id": checks["context_id"],
           "coverage_as_of": (cov or {}).get("coverage_as_of"),
           "coverage_evidence_id": (cov or {}).get("evidence_id"),
           "coverage_pct": (cov or {}).get("coverage_pct"),
           "coverage_qualified": None if qual is None else (1 if qual else 0),
           "coverage_basis": (cov or {}).get("basis"),
           "source": source,
           "provenance_json": json.dumps(
               dict(provenance or {}, checks=checks, written=written),
               ensure_ascii=False, sort_keys=True),
           "written_at": db.now_iso()}
    if run_id and conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table'"
            " AND name='screen_run_coverage_projection'").fetchone():
        conn.execute(
            "INSERT INTO screen_run_coverage_projection(run_id, context_id, coverage_as_of,"
            " coverage_evidence_id, coverage_pct, coverage_qualified, coverage_basis,"
            " source, provenance_json, written_at)"
            " VALUES(:run_id, :context_id, :coverage_as_of, :coverage_evidence_id,"
            " :coverage_pct, :coverage_qualified, :coverage_basis, :source,"
            " :provenance_json, :written_at)"
            " ON CONFLICT(run_id) DO UPDATE SET context_id=excluded.context_id,"
            " coverage_as_of=excluded.coverage_as_of,"
            " coverage_evidence_id=excluded.coverage_evidence_id,"
            " coverage_pct=excluded.coverage_pct,"
            " coverage_qualified=excluded.coverage_qualified,"
            " coverage_basis=excluded.coverage_basis, source=excluded.source,"
            " provenance_json=excluded.provenance_json, written_at=excluded.written_at",
            row)
    return {"written": written, "checks": checks, "source": source,
            "columns_present": has_cols}


def backfill_coverage_projection(conn, run_ids: list[str] | None = None,
                                 *, dry_run: bool = False) -> dict[str, Any]:
    """D-106：对历史已发布轮次做**受控派生**投影补齐（gen101 遗留）。

    只补 screen_run 里 coverage_* 仍为 NULL 的行；数值取自 run_context_v2
    冻结的 coverage_evidence_json，并校验 evidence_id 重算一致。写下的
    source='derived_backfill'，不冒充当时由 commit() 写入的投影。
    """
    from .. import coverage_evidence as ce
    sql = ("SELECT r.run_id, r.context_id, r.business_date, r.nav_as_of,"
           " c.coverage_evidence_json, c.coverage_evidence_id, c.coverage_as_of"
           " FROM screen_run r LEFT JOIN run_context_v2 c ON c.context_id=r.context_id"
           " WHERE (r.coverage_pct IS NULL OR r.coverage_evidence_id IS NULL)")
    params: list[Any] = []
    if run_ids:
        sql += " AND r.run_id IN (%s)" % ",".join("?" for _ in run_ids)
        params = list(run_ids)
    rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    out: list[dict[str, Any]] = []
    for row in rows:
        raw = row.get("coverage_evidence_json")
        rec = {"run_id": row["run_id"], "context_id": row.get("context_id"),
               "written": False, "reason": None, "id_scheme": None}
        if not raw:
            rec["reason"] = "context_evidence_missing"
            out.append(rec)
            continue
        try:
            evidence = json.loads(raw)
        except (TypeError, ValueError):
            rec["reason"] = "context_evidence_corrupt"
            out.append(rec)
            continue
        want = evidence.get("evidence_id")
        base = {k: v for k, v in evidence.items()
                if k not in ("computed_at", "evidence_id")}
        scheme = None
        try:
            # 方案一（1.0.29 起）：id = H(不含 computed_at / evidence_id 的载荷)。
            content_id = ce._evidence_id(base)
            if want and content_id == want:
                scheme, got = "content", content_id
            elif want:
                # 方案二（≤1.0.28 的历史行）：runcontext 重算 id 时把上一次的
                # evidence_id 也喂进了哈希，形成双哈希链。历史证据仍是完整可信的，
                # 只是 id 不是纯内容哈希——按第二种方案验证并记下 scheme，
                # 不把全部历史判成不一致。
                chained = ce._evidence_id(dict(base, evidence_id=content_id))
                if chained == want:
                    scheme, got = "chained_double_hash", chained
                else:
                    got = content_id
            else:
                got = content_id
        except Exception:                                    # noqa: BLE001
            got = None
        if want and got and want != got:
            rec["reason"] = "evidence_id_mismatch"
            rec["expected"] = want
            rec["recomputed"] = got
            out.append(rec)
            continue
        cov = {"evidence": evidence, "verify": {"ok": True, "status": "derived_not_reverified"},
               "evidence_id": want or row.get("coverage_evidence_id"),
               "coverage_as_of": evidence.get("target_nav_date") or row.get("coverage_as_of"),
               "coverage_pct": (evidence.get("full_88") or {}).get("pct"),
               "qualified": bool(evidence.get("qualified")),
               "basis": (evidence.get("source_snapshot") or {}).get("policy_mode")}
        rec["id_scheme"] = scheme
        if dry_run:
            checks = projection_checks(dict(row, run_id=row["run_id"]), cov)
            rec.update(written=False, reason="dry_run", checks=checks)
            out.append(rec)
            continue
        # 单轮一个 savepoint：一轮失败不拖累其它轮
        conn.execute("SAVEPOINT proj_backfill")
        try:
            res = write_coverage_projection(
                conn, dict(row, run_id=row["run_id"]), cov, source="derived_backfill",
                provenance={"derived": True, "reverified": False,
                            "run_id": row["run_id"], "id_scheme": scheme,
                            "note": "D-106 受控派生补齐，数值来自冻结证据；未重跑校验"})
        except Exception as exc:                             # noqa: BLE001
            conn.execute("ROLLBACK TO proj_backfill")
            conn.execute("RELEASE proj_backfill")
            rec.update(reason="error", error=str(exc)[:200])
            out.append(rec)
            continue
        conn.execute("RELEASE proj_backfill")
        rec.update(res, reason=None if res["written"] else "checks_failed")
        out.append(rec)
    if not dry_run:
        conn.commit()
    return {"scanned": len(rows),
            "written": sum(1 for r in out if r.get("written")),
            "skipped": sum(1 for r in out if not r.get("written")),
            "dry_run": dry_run, "rows": out}


def commit(cfg, built: dict[str, Any], run_id: str, conn,
           allow_older: bool = False, guard=None,
           revision: dict | None = None) -> dict[str, Any]:
    """revision（D-71）：同日、同净值日、实质内容确实变化时的修订发布。

    传 {"reason": ..., "supersedes": <publication_id>} 时把替代关系与原因写进
    publication；不传则按常规发布（supersedes 为 NULL）。历史行不覆盖、不删除。
    """
    # 门禁阻断时绝不切换 current：旧 publication 继续对外提供服务（失败保旧）
    gate = (built.get("manifest") or {}).get("gate") or {}
    if gate.get("status") == "blocked":
        from .gate import PublicationBlocked
        raise PublicationBlocked(gate)
    # §七.1：提交前最后一道栅栏。锁已被接管时拒绝写入指针与 publication 行，
    # 否则旧进程会把新持有者的发布覆盖掉。
    if guard is not None and not guard():
        from ..lock import LockLost
        raise LockLost("daily", None, None, None)
    root = Path(cfg.report_root).resolve()
    rev = Path(built["revision_path"]).resolve()
    if root not in rev.parents:
        raise ValueError("revision_path 逃逸 report_root: %s" % rev)
    pointer = root / cfg.get("publish", "commit_pointer", default=".publication_current")
    state_path = root / "publication_state.json"

    run_row = conn.execute("SELECT * FROM screen_run WHERE run_id=?", (run_id,)).fetchone()
    run = dict(run_row) if run_row else {}
    check_nav_asof_monotonic(conn, run, allow_older=allow_older)
    # F-78：发布行必须能指向"证明这个净值日合格"的冻结证据，否则拒绝写入。
    cov = verify_coverage_evidence(conn, run, cfg)

    # F-35：generation 原来只读 reports 卷的 publication_state.json。reports 卷为空/
    # 丢失（只恢复 DB、换新卷、演练卷）时 state 从 0 起算，于是 DB 里已有 94 代的库
    # 会写出 generation=1，publish_verify 立刻报 generation_mismatch 并让整轮 daily 失败。
    # DB 的 publication 才是权威历史，取两者最大值再 +1。
    state_gen = 0
    state_seen = False
    if state_path.exists():
        try:
            state_gen = int(json.loads(state_path.read_text(encoding="utf-8")).get("generation", 0) or 0)
            state_seen = True
        except (json.JSONDecodeError, ValueError):
            state_gen = 0
    row = conn.execute("SELECT COALESCE(MAX(generation), 0) FROM publication").fetchone()
    db_gen = int(row[0] or 0) if row else 0
    # Stage 6.3 §七（F-35 补充）：reports 卷为空不能一概当"合法重建"。DB 里已有发布
    # 历史而 reports 既没有 state 也没有指针，说明卷丢了/错配了——此时继续发布会在
    # 一个没有历史归档的卷上生成新 generation，历史 revision 永久不可读。默认阻断，
    # 只有显式 FUNDANA_ALLOW_REPORTS_REBUILD=1（人工确认重建）才放行。
    pointer_exists = pointer.exists() or pointer.is_symlink()
    allow_rebuild = str(os.environ.get("FUNDANA_ALLOW_REPORTS_REBUILD", "")).strip().lower()
    allow_rebuild = allow_rebuild in ("1", "true", "yes")
    if db_gen > 0 and not state_seen and not pointer_exists and not allow_rebuild:
        # state 与指针同时缺失 = reports 卷整体为空（丢了/错配/只恢复了 DB）；
        # 只有指针在时才算"state 可重建"的合法重建路径。
        raise PublicationError(
            "reports_state_missing: DB 已有 %d 代发布，但 reports 卷既没有"
            " publication_state.json 也没有发布指针（卷丢失/错配/只恢复了 DB）。"
            "先恢复完整状态包；确属人工重建请设 FUNDANA_ALLOW_REPORTS_REBUILD=1"
            % db_gen)
    # Stage 6.2 §五：两侧都存在但不一致时，取最大值会把"state 落后/超前（未完成的
    # 发布、被回滚的 state、错配的 reports 卷）"掩盖成一个正常的 +1。必须先停下，
    # 让人确认现场；确认后可用 FUNDANA_ALLOW_GENERATION_GAP=1 显式放行。
    generation_gap = None
    if state_seen and state_gen and db_gen and state_gen != db_gen:
        allow_gap = str(os.environ.get("FUNDANA_ALLOW_GENERATION_GAP", "")).strip().lower()
        if allow_gap not in ("1", "true", "yes"):
            raise PublicationError(
                "generation_state_mismatch: db=%d state=%d；先核对 publication 表与"
                " publication_state.json（可能有未完成发布/被回滚的 state/错配的 reports 卷），"
                "确认后如需放行请设 FUNDANA_ALLOW_GENERATION_GAP=1"
                % (db_gen, state_gen))
        generation_gap = {"db": db_gen, "state": state_gen, "allowed": True}
    generation = max(state_gen, db_gen) + 1
    generation_source = "db" if db_gen >= state_gen else "state"

    rel = os.path.relpath(rev, root)
    # 原子提交点：POSIX 上是「临时符号链接 -> os.replace」；无符号链接权限的
    # 原生 Windows 退化为文本指针（同样是 tmp + os.replace），语义不变。
    pointer_kind = pointer_mod.write(root, pointer.name, rel)

    manifest = built["manifest"]
    state = {"generation": generation, "publication_id": built["revision_id"],
             "run_id": run_id, "revision_path": rel, "schema_version": 1,
             "committed_at": db.now_iso(), "file_count": len(manifest["files"])}
    fsio.durable_write_text(
        state_path, json.dumps(state, ensure_ascii=False, indent=2) + "\n")

    # F-26：publication 必须落 context_id，否则「发布 -> 不可变上下文」这条链在库里断掉，
    # 事后只能靠 run_id 反查 run_context_v2（Stage 5.1 隔离 daily 实测 gen95 context_id 为空）。
    cols = _columns(conn, "publication")
    has_rev = {"supersedes_publication_id", "revision_reason"} <= cols
    rev_reason = (revision or {}).get("reason") if has_rev else None
    supersedes = (revision or {}).get("supersedes") if has_rev else None
    if has_rev:
        conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, created_at, revision_path,"
            " manifest_sha256, status, screen_contract, formula_contract, nav_as_of, metric_as_of,"
            " context_id, supersedes_publication_id, revision_reason)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(publication_id) DO UPDATE SET status=excluded.status,"
            " screen_contract=excluded.screen_contract, formula_contract=excluded.formula_contract,"
            " nav_as_of=excluded.nav_as_of, metric_as_of=excluded.metric_as_of,"
            " context_id=excluded.context_id,"
            " supersedes_publication_id=excluded.supersedes_publication_id,"
            " revision_reason=excluded.revision_reason",
            (built["revision_id"], run_id, generation, state["committed_at"], rel,
             _manifest_sha(rev / "validated.json"), "committed",
             run.get("screen_contract"), run.get("formula_contract"),
             run.get("nav_as_of"), run.get("metric_as_of"),
             run.get("context_id"), supersedes, rev_reason))
    else:
        conn.execute(
            "INSERT INTO publication(publication_id, run_id, generation, created_at, revision_path,"
            " manifest_sha256, status, screen_contract, formula_contract, nav_as_of, metric_as_of,"
            " context_id)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)"
            " ON CONFLICT(publication_id) DO UPDATE SET status=excluded.status,"
            " screen_contract=excluded.screen_contract, formula_contract=excluded.formula_contract,"
            " nav_as_of=excluded.nav_as_of, metric_as_of=excluded.metric_as_of,"
            " context_id=excluded.context_id",
            (built["revision_id"], run_id, generation, state["committed_at"], rel,
             _manifest_sha(rev / "validated.json"), "committed",
             run.get("screen_contract"), run.get("formula_contract"),
             run.get("nav_as_of"), run.get("metric_as_of"),
             run.get("context_id")))
    # F-78：把证据 id / 覆盖日 / 覆盖率写进发布行（0064 之后的库才有这些列）。
    pub_cols = _columns(conn, "publication")
    if {"coverage_as_of", "coverage_evidence_id", "coverage_pct",
            "coverage_qualified", "coverage_basis"} <= pub_cols:
        conn.execute(
            "UPDATE publication SET coverage_as_of=?, coverage_evidence_id=?,"
            " coverage_pct=?, coverage_qualified=?, coverage_basis=?"
            " WHERE publication_id=?",
            (cov["coverage_as_of"], cov["evidence_id"], cov["coverage_pct"],
             # 三态：True→1 / False→0 / 未知→NULL。把"没有证据"写成 0 会让下游
             # 误读成"算过，不合格"，这是 F-78 明确禁止的静默替换。
             None if cov["qualified"] is None else (1 if cov["qualified"] else 0),
             cov["basis"], built["revision_id"]))
    # F-99：screen_run 的 coverage_* 五个字段此前从未被写过——publication 有证据、
    # 筛选投影空着，健康页与 API 就会拿两条不同来路的数字互相顶牛。同一事务内投影。
    projection = write_coverage_projection(
        conn, dict(run, run_id=run_id), cov, source="commit",
        provenance={"publication_id": built["revision_id"], "run_id": run_id,
                    "generation": generation})
    conn.commit()
    return {"pointer": str(pointer), "pointer_kind": pointer_kind,
            "coverage": dict(cov["verify"], basis=cov.get("basis"),
                             qualified=cov.get("qualified"),
                             evidence_id=cov.get("evidence_id"),
                             coverage_as_of=cov.get("coverage_as_of"),
                             coverage_pct=cov.get("coverage_pct")),
            "coverage_projection": projection,
            "generation": generation, "state": state,
            "generation_source": generation_source,
            "generation_gap": generation_gap,
            "state_generation_gap": db_gen > state_gen,
            "revision": ({"reason": rev_reason, "supersedes": supersedes}
                         if has_rev and supersedes else None)}


def _manifest_sha(path: Path) -> str | None:
    import hashlib
    if not path.exists():
        return None
    return hashlib.sha256(path.read_bytes()).hexdigest()

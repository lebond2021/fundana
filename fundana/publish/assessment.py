"""发布评估台账：把"发布当时冻结的事实"与"事后重建的评估"分开记录。

Stage 6.14 §5.1 / D-82：Gen98/99/100 的上下文建于 0064 之前，没有冻结覆盖证据。
对这些发布做独立 reconstructed 评估，必须保留：

* 真实重建时间（assessed_at）；
* 可用输入（目标净值日、业务日、当前库内 cadence，而不是当时冻结的池快照）；
* 上下文与策略（context_id、policy_version、config_hash、universe_hash）；
* 分子分母与比例；
* 证据缺陷（哪些事实无法复原）。

原 publication 的冻结字段一律不动：不补假数据、不晋级资格、不改历史预测。
无法完全复原时 verdict 记 incomplete，并在 codes 里逐条写明缺什么。
"""
from __future__ import annotations

import json
import sqlite3
from typing import Any

from fundana import coverage_policy
from fundana.db import now_iso

BASIS_RECONSTRUCTED = "reconstructed"
BASIS_FROZEN = "frozen"
ASSESS_VERSION = "assessment-2026.12.1"


def _codes(items: list[dict[str, Any]]) -> str:
    return json.dumps(items, ensure_ascii=False)


def reconstruct(conn: sqlite3.Connection, cfg: Any, publication: dict[str, Any], *,
                business_date: str | None = None) -> dict[str, Any]:
    """用当前库重算一次覆盖评估，并与发布时记录的数值并列。"""
    pub = dict(publication or {})
    target = pub.get("nav_as_of") or pub.get("coverage_as_of")
    bdate = business_date or pub.get("business_date") or target
    codes: list[dict[str, Any]] = []
    out: dict[str, Any] = {
        "publication_id": pub.get("publication_id"),
        "run_id": pub.get("run_id"),
        "basis": BASIS_RECONSTRUCTED,
        "assessed_at": now_iso(),
        "target_nav_date": target,
        "nav_as_of": target,
        "business_date": bdate,
        "evidence_id": pub.get("coverage_evidence_id"),
        "coverage_pct": None,
        "due_pct": None,
        "legacy_pct": None,
        "verdict": "incomplete",
        "codes": codes,
        "notes": {},
    }
    if not target or not bdate:
        codes.append({"code": "missing_target_date"})
        return out
    try:
        res = coverage_policy.evaluate_day(conn, cfg, bdate, as_of=target)
    except Exception as exc:                                     # noqa: BLE001
        codes.append({"code": "recompute_failed", "detail": str(exc)[:200]})
        return out

    full = res.get("exact_date_coverage") or {}
    due_n = int(res.get("due_universe_size") or 0)
    due_cov = int(res.get("verified_due_covered") or 0)
    out["coverage_pct"] = full.get("pct")
    out["due_pct"] = round(100.0 * due_cov / due_n, 4) if due_n else None
    out["legacy_pct"] = (res.get("legacy_coverage_90") or {}).get("pct")
    out["verdict"] = "qualified" if res.get("qualified") else "unqualified"
    for code in (res.get("blocked_by") or []):
        codes.append({"code": "blocked_by", "detail": code})
    if due_n == 0:
        codes.append({"code": "zero_due_denominator"})

    stored_cov = pub.get("coverage_pct")
    if stored_cov is not None and out["coverage_pct"] is not None             and abs(float(stored_cov) - float(out["coverage_pct"])) > 0.01:
        codes.append({"code": "stored_coverage_differs",
                      "detail": {"stored": stored_cov, "recomputed": out["coverage_pct"]}})
    if not pub.get("coverage_evidence_id"):
        codes.append({"code": "no_frozen_coverage_evidence"})
        # 没有冻结证据就无法复原"当时"的到期分母，只能给当前口径的重建值
        out["verdict"] = "incomplete" if out["verdict"] == "qualified" else out["verdict"]

    out["notes"] = {
        "assess_version": ASSESS_VERSION,
        "policy_version": res.get("policy_version"),
        "context_id": pub.get("context_id"),
        "universe_hash": pub.get("universe_hash"),
        "config_hash": pub.get("config_hash"),
        "due_universe_size": due_n,
        "verified_due_covered": due_cov,
        "full_universe_size": res.get("full_universe_size"),
        "by_class": {k: {"n": v.get("n"), "due": v.get("due"),
                         "due_covered": v.get("due_covered")}
                     for k, v in (res.get("by_class") or {}).items()},
        "inputs_note": ("重建使用当前库内 cadence 与净值，不是发布当时冻结的池快照；"
                        "因此本行只能证明「当下能否复现」，不能替换冻结证据"),
        "stored": {"coverage_pct": stored_cov,
                   "coverage_qualified": pub.get("coverage_qualified"),
                   "coverage_as_of": pub.get("coverage_as_of"),
                   "coverage_basis": pub.get("coverage_basis")},
    }
    return out


def record(conn: sqlite3.Connection, payload: dict[str, Any]) -> str:
    """写一行评估；同一 publication 允许保留多次重建（按 assessed_at 取最新）。"""
    import hashlib
    key = "%s|%s|%s" % (payload.get("publication_id"), payload.get("basis"),
                        payload.get("assessed_at"))
    assessment_id = hashlib.sha1(key.encode("utf-8")).hexdigest()[:32]
    conn.execute(
        "INSERT OR REPLACE INTO publication_assessment"
        " (assessment_id, publication_id, run_id, assessed_at, basis, verdict,"
        "  codes_json, evidence_id, target_nav_date, nav_as_of, business_date,"
        "  coverage_pct, due_pct, legacy_pct, notes)"
        " VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
        (assessment_id, payload.get("publication_id"), payload.get("run_id"),
         payload.get("assessed_at") or now_iso(), payload.get("basis") or BASIS_RECONSTRUCTED,
         payload.get("verdict") or "incomplete", _codes(payload.get("codes") or []),
         payload.get("evidence_id"), payload.get("target_nav_date"), payload.get("nav_as_of"),
         payload.get("business_date"), payload.get("coverage_pct"), payload.get("due_pct"),
         payload.get("legacy_pct"),
         json.dumps(payload.get("notes") or {}, ensure_ascii=False)))
    conn.commit()
    return assessment_id


def latest(conn: sqlite3.Connection, publication_id: str) -> dict[str, Any] | None:
    row = conn.execute(
        "SELECT * FROM publication_assessment WHERE publication_id=?"
        " ORDER BY assessed_at DESC LIMIT 1", (publication_id,)).fetchone()
    if not row:
        return None
    out = dict(row)
    for key in ("codes_json", "notes"):
        try:
            out[key.replace("_json", "")] = json.loads(out.pop(key) or "null")
        except (TypeError, ValueError):
            out[key.replace("_json", "")] = None
    return out

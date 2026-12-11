"""F-78/F-82 全链核验（只读）：run_context → screen_run → gate/commit → publication
→ tracker/forward → API。生产只读运行：

  docker exec -i fundana-api python - < verify_f78_chain.py

输出一个 JSON：每一步给 ok / status / 关键读数，缺证据如实报 missing，不补默认值。
"""
import json
import sqlite3
import sys

from fundana import coverage_evidence as ce
from fundana import daily
from fundana.publish import emptycheck
from fundana.publish.commit import verify_coverage_evidence

DB = "/app/var/db/fundana.db"
conn = sqlite3.connect("file:%s?mode=ro" % DB, uri=True)
conn.row_factory = sqlite3.Row
out = {"steps": [], "ok": None}


def step(name, **kw):
    rec = {"step": name, **kw}
    out["steps"].append(rec)
    return rec


def row(sql, params=()):
    return conn.execute(sql, params).fetchone()


# ---- S1 本轮上下文是否冻结了覆盖证据，且证据未被改写
ctx = row("SELECT * FROM run_context_v2 ORDER BY created_at DESC LIMIT 1")
ev = None
if ctx is None:
    step("S1_context_evidence", ok=False, status="no_context")
else:
    pools = {}
    try:
        pools = json.loads(ctx["pools_json"] or "{}")
    except Exception:                                          # noqa: BLE001
        pools = {}
    stored = None
    if ctx["coverage_evidence_json"]:
        try:
            stored = json.loads(ctx["coverage_evidence_json"])
        except Exception:                                      # noqa: BLE001
            stored = None
    rebuilt = ce.from_pools(pools, business_date=ctx["business_date"],
                            nav_as_of=ctx["nav_as_of"], universe_hash=ctx["universe_hash"],
                            context_id=ctx["context_id"], computed_at=ctx["created_at"])
    same_id = bool(stored and rebuilt.get("evidence_id") == stored.get("evidence_id"))
    step("S1_context_evidence",
         ok=bool(stored) and same_id,
         context_id=ctx["context_id"], business_date=ctx["business_date"],
         nav_as_of=ctx["nav_as_of"], coverage_as_of=ctx["coverage_as_of"],
         has_evidence=bool(stored), stored_evidence_id=(stored or {}).get("evidence_id"),
         rebuilt_evidence_id=rebuilt.get("evidence_id"),
         evidence_id_matches=same_id,
         rebuilt_status=rebuilt.get("status"), rebuilt_qualified=rebuilt.get("qualified"),
         rebuilt_blocked_by=rebuilt.get("blocked_by"))
    ev = stored or rebuilt

# ---- S2 screen_run 与上下文是否同源
sr = row("SELECT * FROM screen_run ORDER BY created_at DESC LIMIT 1")
if sr is None:
    step("S2_screen_run_binding", ok=False, status="no_screen_run")
else:
    step("S2_screen_run_binding",
         ok=bool(sr["coverage_evidence_id"]) and sr["coverage_evidence_id"] == (ev or {}).get("evidence_id"),
         run_id=sr["run_id"], business_date=sr["business_date"], nav_as_of=sr["nav_as_of"],
         metric_as_of=sr["metric_as_of"], coverage_as_of=sr["coverage_as_of"],
         coverage_evidence_id=sr["coverage_evidence_id"], coverage_pct=sr["coverage_pct"],
         context_id=sr["context_id"])

# ---- S3 publication 行是否带覆盖结论，且与自身 nav_as_of 同日
pub = row("SELECT * FROM publication WHERE status='committed' ORDER BY generation DESC LIMIT 1")
pub_ver = None
if pub is None:
    step("S3_publication_binding", ok=False, status="no_publication")
else:
    pub_ver = ce.verify(ev, nav_as_of=pub["nav_as_of"], business_date=None) if ev else \
        {"ok": False, "codes": ["coverage_evidence_missing"]}
    # 注意区分两件事：publication 自己有没有携带冻结证据（可审计性），
    # 与"用当时 pools 重建出来的证据是否合格"（历史资格评估）。
    step("S3_publication_binding",
         ok=bool(pub["coverage_evidence_id"]) and bool(pub_ver.get("ok")),
         publication_carries_evidence=bool(pub["coverage_evidence_id"]),
         reconstructed_verdict=pub_ver.get("status"),
         reconstructed_qualified=pub_ver.get("ok"),
         publication_id=pub["publication_id"], generation=pub["generation"],
         nav_as_of=pub["nav_as_of"], metric_as_of=pub["metric_as_of"],
         coverage_as_of=pub["coverage_as_of"], coverage_pct=pub["coverage_pct"],
         coverage_qualified=pub["coverage_qualified"], coverage_basis=pub["coverage_basis"],
         evidence_id=pub["coverage_evidence_id"],
         verify=pub_ver)

# ---- S4 门禁：publish_gate + emptycheck 的覆盖判据
if ctx is not None and sr is not None:
    pools = {}
    try:
        pools = json.loads(ctx["pools_json"] or "{}")
    except Exception:                                          # noqa: BLE001
        pools = {}
    ctx_like = {"coverage_report": {"should_disclose": pools.get("should_disclose") or {}},
                "coverage_policy": pools.get("coverage_policy") or {},
                "coverage_policy_mode": (pools.get("coverage_policy") or {}).get("mode")}
    gate = daily.publish_gate(ctx_like)
    step("S4_gate", ok=True, mode=gate.get("mode"), allowed=gate.get("allowed"),
         legacy_qualified=gate.get("legacy_qualified"),
         policy_qualified=gate.get("policy_qualified"),
         blocked_by=gate.get("blocked_by"),
         legacy_coverage_pct=gate.get("legacy_coverage_pct"))

# ---- S5 commit 前的硬校验（只读，不写库）
try:
    cov = verify_coverage_evidence(conn, dict(sr) if sr is not None else {})
    step("S5_commit_precheck", ok=bool((cov.get("verify") or {}).get("ok")), **cov)
except Exception as exc:                                       # noqa: BLE001
    # PublicationError 是预期结果：没有冻结证据就该被硬拦，不是脚本失败
    step("S5_commit_precheck", ok=False, blocked=True,
         error="%s: %s" % (type(exc).__name__, exc),
         note="commit 在校验阶段直接拒绝，说明 force/幂等跳过都绕不过覆盖证据")


# ---- S6 emptycheck 是否会因覆盖不合格而拒绝（非空榜单也不得盖过它）
try:
    cls = emptycheck.classify(conn, sr["run_id"] if sr is not None else None)
    # 判据：覆盖不合格时，即使榜单非空（本次 267 条）也必须被覆盖判据挡住。
    want = "ok" if (ev or {}).get("qualified") else "coverage_unqualified"
    step("S6_emptycheck", ok=cls.get("class") == want, expected_class=want, **cls)
except Exception as exc:                                       # noqa: BLE001
    step("S6_emptycheck", ok=False, error="%s: %s" % (type(exc).__name__, exc))

# ---- S7 API 语义：latest_status 是否与上下文一致
try:
    st = ce.latest_status(conn)
    step("S7_api_status", ok=bool(st.get("evidence_id")) and st.get("evidence_id") == (ev or {}).get("evidence_id"),
         **{k: st.get(k) for k in ("nav_as_of", "coverage_as_of", "target_nav_date",
                                   "latest_observed_date", "business_date", "qualified",
                                   "status", "blocked_by", "evidence_id", "basis",
                                   "generation", "publication_id", "run_id")})
except Exception as exc:                                       # noqa: BLE001
    step("S7_api_status", ok=False, error="%s: %s" % (type(exc).__name__, exc))

# ---- S8 tracker / forward 是否按已实现净值日记账
if pub is not None:
    snap = row("SELECT * FROM screening_snapshot WHERE publication_id=?", (pub["publication_id"],))
    evn = row("SELECT COUNT(*) n FROM screening_tracker_event WHERE publication_id=?",
              (pub["publication_id"],))
    coh = row("SELECT cohort_id, business_date, publication_id, is_revision FROM forward_cohort"
              " WHERE publication_id=? OR run_id=? ORDER BY created_at DESC LIMIT 1",
              (pub["publication_id"], pub["run_id"]))
    step("S8_tracker_forward",
         ok=snap is not None,
         snapshot_business_date=(snap["business_date"] if snap else None),
         publication_nav_as_of=pub["nav_as_of"],
         tracker_events=(evn["n"] if evn else 0),
         cohort=(dict(coh) if coh else None),
         note="tracker 用 nav_as_of 记账；forward cohort 冻结 publication_id")

out["ok"] = all(s.get("ok") for s in out["steps"])
print(json.dumps(out, ensure_ascii=False, indent=2))

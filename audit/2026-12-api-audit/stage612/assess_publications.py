"""F-78 历史发布资格评估：把 gen98/99/100 等已发布轮次的覆盖资格写进
publication_assessment（只追加，不改 publication，不删历史）。

口径：用当时冻结的 run_context_v2.pools_json 重建证据（basis=reconstructed）；
如果该上下文没有 pools_json，标 basis=unverifiable 并说明原因。
用法（生产只读探测 + 追加评估）：
  docker exec -i fundana-api python - < assess_publications.py            # 只评估打印
  docker exec -i fundana-api python - < assess_publications.py --write    # 落库（需 0064）
"""
import hashlib
import json
import sqlite3
import sys

from fundana import coverage_evidence as ce

WRITE = "--write" in sys.argv
db = sqlite3.connect("/app/var/db/fundana.db")
db.row_factory = sqlite3.Row

rows = db.execute(
    "SELECT p.publication_id, p.run_id, p.generation, p.nav_as_of, p.created_at,"
    " r.business_date, r.context_id FROM publication p"
    " LEFT JOIN screen_run r ON r.run_id=p.run_id"
    " ORDER BY p.generation DESC").fetchall()

out = []
for r in rows:
    ctx = None
    if r["context_id"]:
        ctx = db.execute(
            "SELECT pools_json, universe_hash, business_date, nav_as_of"
            " FROM run_context_v2 WHERE context_id=?", (r["context_id"],)).fetchone()
    if not ctx or not ctx["pools_json"]:
        rec = {"publication_id": r["publication_id"], "generation": r["generation"],
               "verdict": "unverifiable", "basis": "unverifiable",
               "codes": ["coverage_evidence_missing"], "nav_as_of": r["nav_as_of"]}
        out.append(rec)
        continue
    pools = json.loads(ctx["pools_json"])
    ev = ce.from_pools(pools, business_date=(ctx["business_date"] or r["business_date"]),
                       nav_as_of=r["nav_as_of"], universe_hash=ctx["universe_hash"],
                       context_id=r["context_id"], computed_at=r["created_at"])
    rec = ce.assess_publication(ev, publication_id=r["publication_id"], run_id=r["run_id"],
                                nav_as_of=r["nav_as_of"], business_date=r["business_date"],
                                basis="reconstructed")
    rec["generation"] = r["generation"]
    out.append(rec)

print(json.dumps(out, ensure_ascii=False, indent=2))

if WRITE:
    try:
        db.execute("SELECT 1 FROM publication_assessment LIMIT 1")
    except sqlite3.OperationalError:
        raise SystemExit("publication_assessment 不存在：先应用 0064")
    n = 0
    for rec in out:
        aid = hashlib.sha256(("%s|%s|%s" % (rec["publication_id"], rec.get("evidence_id"),
                                            rec["verdict"])).encode()).hexdigest()[:32]
        cur = db.execute(
            "INSERT OR IGNORE INTO publication_assessment(assessment_id, publication_id,"
            " run_id, assessed_at, basis, verdict, codes_json, evidence_id, target_nav_date,"
            " nav_as_of, business_date, coverage_pct, due_pct, legacy_pct, notes)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (aid, rec["publication_id"], rec.get("run_id"), "2026-12-11T00:00:00+08:00",
             rec.get("basis"), rec["verdict"],
             json.dumps(rec.get("codes") or [], ensure_ascii=False),
             rec.get("evidence_id"), rec.get("target_nav_date"), rec.get("nav_as_of"),
             rec.get("business_date"), rec.get("coverage_pct"), rec.get("due_pct"),
             rec.get("legacy_pct"),
             json.dumps({"generation": rec.get("generation")}, ensure_ascii=False)))
        n += cur.rowcount
    db.commit()
    print("inserted", n)

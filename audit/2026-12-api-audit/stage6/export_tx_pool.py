import json, sqlite3, random
from pathlib import Path
OUT = Path("/s/tx_pool.json")
conn = sqlite3.connect("/app/var/db/fundana.db", timeout=60)
conn.row_factory = sqlite3.Row
AS_OF = "2026-12-08"

canon = {r["fcode"]: {"unit": r["unit_nav"], "acc": r["acc_nav"], "src": r["nav_source"]}
         for r in conn.execute("SELECT fcode, unit_nav, acc_nav, nav_source FROM fund_nav_daily WHERE nav_date=?", (AS_OF,))}
ctx = conn.execute("SELECT context_id FROM run_context_v2 WHERE business_date=?"
                   " ORDER BY created_at DESC LIMIT 1", (AS_OF,)).fetchone()
ctx_id = ctx["context_id"] if ctx else None
screening = [r[0] for r in conn.execute(
    "SELECT fcode FROM universe_scope_v2 WHERE context_id=? AND pool='screening'", (ctx_id,))]
random.seed(20261209)
samp_screen = random.sample(screening, min(200, len(screening)))

def by_reason(reason, n):
    rows = [r[0] for r in conn.execute(
        "SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason=? AND resolved_at IS NULL", (reason,))]
    return random.sample(rows, min(n, len(rows))), len(rows)

miss, miss_n = by_reason("missing_on_as_of", 60)
never, never_n = by_reason("never_nav", 40)
hist, hist_n = by_reason("historical_gap", 60)
hist_due = [r[0] for r in conn.execute(
    "SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason='historical_gap' AND resolved_at IS NULL"
    " AND schedule_class='daily' AND gap_state='due'")]
gaps = {}
for r in conn.execute("SELECT fcode, gap_date FROM nav_gap_queue"
                      " WHERE resolved_at IS NULL AND reason='historical_gap' AND schedule_class='daily'"
                      " AND gap_state='due'"):
    gaps.setdefault(r["fcode"], []).append(r["gap_date"])

payload = {
  "as_of": AS_OF, "context_id": ctx_id, "canonical": canon,
  "pools": {"screening": samp_screen, "missing_on_as_of": miss, "never_nav": never,
            "historical_gap": hist, "historical_due": hist_due[:40]},
  "pool_sizes": {"screening_total": len(screening), "missing_total": miss_n,
                 "never_total": never_n, "historical_total": hist_n, "historical_due_total": len(hist_due)},
  "gaps_due": {c: gaps[c] for c in hist_due[:40]},
}
OUT.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
print(json.dumps({k: len(v) for k, v in payload["pools"].items()}, ensure_ascii=False))
print("sizes", json.dumps(payload["pool_sizes"], ensure_ascii=False))
print("canon", len(canon), "gapcodes", len(payload["gaps_due"]), "ctx", ctx_id)

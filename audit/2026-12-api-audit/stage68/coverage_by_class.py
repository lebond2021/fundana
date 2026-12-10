"""Stage 6.8 / F-60: 到期分母按类的构成（生产只读）。

用法（生产容器内，只读挂载）：
  docker exec -i fundana-api python - < audit/2026-12-api-audit/stage68/coverage_by_class.py
输出：coverage_by_class_result.json
"""
from __future__ import annotations

import json
import sqlite3

DB = "file:/app/var/db/fundana.db?mode=ro"


def main() -> None:
    conn = sqlite3.connect(DB, uri=True)
    conn.row_factory = sqlite3.Row
    row = conn.execute(
        "select context_id, business_date, pools_json from run_context_v2 "
        "order by created_at desc limit 1"
    ).fetchone()
    pools = json.loads(row["pools_json"])
    cp = pools["coverage_policy"]
    out = {
        "context_id": row["context_id"],
        "business_date": row["business_date"],
        "policy_version": cp.get("policy_version"),
        "due_universe_size": cp.get("due_universe_size"),
        "full_universe_size": cp.get("full_universe_size"),
        "due_pass": cp.get("due_pass"),
        "full_pass": cp.get("full_pass"),
        "legacy_coverage_90": cp.get("legacy_coverage_90"),
        "expected_disclosure_coverage": cp.get("expected_disclosure_coverage"),
        "by_class": cp.get("by_class"),
        "note": "weekly 全判 not_due，到期覆盖率不含周频（F-60）",
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

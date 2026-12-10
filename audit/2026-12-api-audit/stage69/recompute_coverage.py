"""Stage 6.9：用新版 coverage_policy（携带到期）重算真实日期的到期覆盖率。

只读：库以 mode=ro 打开，不写任何表。运行方式（宿主）：
  docker run --rm --entrypoint python -v fundana-var:/app/var:ro \
      -v C:/Users/nick/Documents/fund/fund:/repo:ro -w /repo fundana:1.0.7 \
      /repo/audit/2026-12-api-audit/stage69/recompute_coverage.py
"""
import json
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, "/repo")
from fundana import coverage_policy, universe  # noqa: E402
from fundana.config import load_config  # noqa: E402

cfg = load_config(Path("/repo"))
cfg.root = Path("/app")
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row

out = {}
for day in ("2026-12-09", "2026-12-04"):
    pools = universe.build_pools(conn, cfg, day)
    rows = coverage_policy.classify_funds(conn, cfg, day, day, pools=pools)
    summary = coverage_policy.summarize(rows, day, day)
    out[day] = {
        "full": summary["exact_date_coverage"],
        "due": {"num": summary["verified_due_covered"],
                "den": summary["due_universe_size"]},
        "due_pct": round(100.0 * summary["verified_due_covered"]
                         / summary["due_universe_size"], 2) if summary["due_universe_size"] else None,
        "due_basis_mix": summary["due_basis_mix"],
        "weekly_stale_over_30td": summary["weekly_stale_over_30td"],
        "by_class": summary["by_class"],
        "expected_disclosure": summary["expected_disclosure_coverage"],
        "blocked_by": summary["blocked_by"],
        "unknown_schedule_count": summary["unknown_schedule_count"],
        "no_series_count": summary["params"]["no_series_count"],
    }
    # 携带到期里到底是谁（最多列 40 只）
    carry = [r for r in rows if r.get("due_basis") == "carryover_missed"]
    out[day]["carryover"] = [
        {"fcode": r["fcode"], "class": r["schedule_class"],
         "cadence_wd": r["cadence_weekday"], "last_nav": r["last_nav_date"],
         "latest_expected": r["latest_expected"], "td_since": r["nav_td_since"]}
        for r in sorted(carry, key=lambda r: (r["schedule_class"], r["fcode"]))[:40]]
    out[day]["carryover_n"] = len(carry)

# 压力情景：固定分母 / 固定分子 两种口径
s = out["2026-12-09"]
covered = s["full"]["num"]
den = s["full"]["den"]
due_num = s["due"]["num"]
due_den = s["due"]["den"]
out["pressure"] = {
    "full_now": {"num": covered, "den": den, "pct": s["full"]["pct"]},
    "full_min_88_fixed_den": {"den": den, "min_num": -(-88 * den // 100),
                              "slack_funds": covered - (-(-88 * den // 100))},
    "full_min_88_fixed_num": {"num": covered, "max_den": covered * 100 // 88,
                              "slack_den": covered * 100 // 88 - den},
    "due_now": {"num": due_num, "den": due_den,
                "pct": round(100.0 * due_num / due_den, 2)},
    "due_plus_224": {"num": due_num, "den": due_den + 224,
                     "pct": round(100.0 * due_num / (due_den + 224), 2)},
    "due_plus_224_covered0": {"num": due_num, "den": due_den + 224,
                              "pct": round(100.0 * due_num / (due_den + 224), 2)},
}
print(json.dumps(out, ensure_ascii=False, indent=1, default=str))

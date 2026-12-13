"""F-110 影子回放：老口径（生产 1.0.28 代码）vs 新口径（工作树）在同一份生产库上的风险结论差异。

只读：mode=ro + uri=True。不写库、不迁移、不起副本。
输入：最近一次 screen_run 的 passed=1 基金（即"原本进榜"的基金）。
输出：ok->block / ok->unknown 变化清单与计数，落 stage617/shadow_scope.json。
"""
import json
import sqlite3
import sys

DB = "file:/app/var/db/fundana.db?mode=ro"

conn = sqlite3.connect(DB, uri=True)
conn.row_factory = sqlite3.Row

run = conn.execute("SELECT run_id, created_at FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()
run_id = run["run_id"] if run else None
codes = [r["fcode"] for r in conn.execute(
    "SELECT DISTINCT fcode FROM screen_decision WHERE run_id=? AND passed=1 ORDER BY fcode", (run_id,))]

old_gate = None
new_gate = None
sys.path.insert(0, "/app")   # 生产镜像内代码
import fundana.risk_gate as prod_gate            # noqa: E402  生产镜像代码
old_gate = prod_gate
sys.path.pop(0)
sys.path.insert(0, "/new")  # 工作树
for mod in [m for m in list(sys.modules) if m == "fundana" or m.startswith("fundana.")]:
    del sys.modules[mod]
import fundana.risk_gate as new_mod              # noqa: E402  工作树代码
new_gate = new_mod
print("prod", prod_gate.__file__, "new", new_mod.__file__)

out = {"run_id": run_id, "codes": len(codes), "changes": [], "counts": {}}
for code in codes:
    style = conn.execute("SELECT style_code FROM fund_style WHERE fcode=?", (code,)).fetchone()
    style = style["style_code"] if style else None
    a = old_gate.assess(conn, code, style, "2026-12-12")
    b = new_gate.assess(conn, code, style, "2026-12-12")
    sa, sb = a["summary"]["status"], b["summary"]["status"]
    key = "%s->%s" % (sa, sb)
    out["counts"][key] = out["counts"].get(key, 0) + 1
    out.setdefault("rows", []).append({
        "fcode": code, "status": key,
        "new_scope": b["summary"].get("holdings_scope"),
        "new_basis": b["summary"].get("holdings_basis"),
        "certified_absence": b["summary"].get("certified_absence"),
        "convertible_old": (a.get("holdings") or {}).get("convertible_pct"),
        "convertible_new": (b.get("holdings") or {}).get("convertible_pct"),
        "top10_old": (a.get("holdings") or {}).get("top10_pct"),
        "top10_new": (b.get("holdings") or {}).get("top10_pct"),
    })
    if sa != sb:
        out["changes"].append({
            "fcode": code, "status": key,
            "old_blocked": a["summary"]["blocked_flags"],
            "new_blocked": b["summary"]["blocked_flags"],
            "new_scope": b["summary"].get("holdings_scope"),
            "new_basis": b["summary"].get("holdings_basis"),
            "convertible_old": (a.get("holdings") or {}).get("convertible_pct"),
            "convertible_new": (b.get("holdings") or {}).get("convertible_pct"),
        })
out["n_changed"] = len(out["changes"])
print(json.dumps(out["counts"], ensure_ascii=False))
print(json.dumps(out["changes"][:20], ensure_ascii=False, indent=1))
print("changed", out["n_changed"])
with open("/out/shadow_scope.json", "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)

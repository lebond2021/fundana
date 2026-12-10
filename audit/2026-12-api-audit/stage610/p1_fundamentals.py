# -*- coding: utf-8 -*-
"""Stage 6.10 P1-1 / P1-2 只读取证：债券持仓集中度 + 家族/份额完整性。"""
import json
import re
import sqlite3
from collections import Counter, defaultdict

conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
q = lambda sql, args=(): conn.execute(sql, args).fetchall()

out = {}

# ---------- 持仓覆盖 ----------
cov = q("""SELECT COUNT(*) rows, COUNT(DISTINCT fcode) funds,
                  COUNT(DISTINCT report_period) periods,
                  MIN(report_period) min_p, MAX(report_period) max_p
             FROM fund_holding_bond""")[0]
out["holding_coverage"] = dict(cov)
out["holding_by_period"] = [dict(r) for r in q(
    """SELECT report_period, COUNT(*) rows, COUNT(DISTINCT fcode) funds
         FROM fund_holding_bond GROUP BY report_period ORDER BY report_period DESC LIMIT 8""")]
out["holding_bond_class"] = [dict(r) for r in q(
    """SELECT COALESCE(bond_class,'<null>') cls, COUNT(*) n FROM fund_holding_bond
        GROUP BY cls ORDER BY n DESC LIMIT 10""")]

# 最新报告期的每只基金 top10 集中度
latest = cov["max_p"]
rows = q("""SELECT fcode, bond_code, bond_name, pct_nav, bond_class FROM fund_holding_bond
             WHERE report_period = ?""", (latest,))
by_fund = defaultdict(list)
for r in rows:
    by_fund[r["fcode"]].append((r["bond_code"], r["bond_name"], float(r["pct_nav"] or 0.0), r["bond_class"]))

def issuer_of(name, code):
    """保守发行人解析：仅在名称尾部为数字/字母组合时剥离，否则 unknown。"""
    if not name:
        return "unknown"
    s = re.sub(r"[（(].*?[)）]", "", name).strip()
    m = re.match(r"^(\d{2})?(.*?)([0-9A-Za-z\u4e00-\u9fa5]{0,6})$", s)
    # 简化：去掉开头两位年份与尾部编号
    t = re.sub(r"^\d{2}", "", s)
    t = re.sub(r"[0-9]+$", "", t)
    t = re.sub(r"(国债|国开|农发|口行|进出|地方债|二级|永续|次级|\d+)$", "", t)
    return t or "unknown"

fund_rows = []
for fcode, items in by_fund.items():
    items.sort(key=lambda x: -x[2])
    tot = sum(x[2] for x in items)
    top1 = items[0][2] if items else 0.0
    top3 = sum(x[2] for x in items[:3])
    top10 = sum(x[2] for x in items[:10])
    iss = defaultdict(float)
    unknown_pct = 0.0
    for code, name, pct, cls in items:
        key = issuer_of(name, code)
        if key == "unknown":
            unknown_pct += pct
            continue
        iss[key] += pct
    iss_sorted = sorted(iss.values(), reverse=True)
    fund_rows.append({
        "fcode": fcode, "n_bonds": len(items), "sum_pct": round(tot, 4),
        "top1": round(top1, 4), "top3": round(top3, 4), "top10": round(top10, 4),
        "iss_top1": round(iss_sorted[0], 4) if iss_sorted else None,
        "iss_top3": round(sum(iss_sorted[:3]), 4) if iss_sorted else None,
        "unknown_issuer_pct": round(unknown_pct, 4),
    })

def dist(vals, cuts):
    n = len(vals)
    return {"n": n, **{f">={c}": sum(1 for v in vals if v >= c) for c in cuts}}

out["concentration_latest"] = {
    "report_period": latest,
    "funds": len(fund_rows),
    "top1": dist([f["top1"] for f in fund_rows], [5, 8, 10, 15, 20]),
    "top3": dist([f["top3"] for f in fund_rows], [10, 15, 20, 30]),
    "top10": dist([f["top10"] for f in fund_rows], [20, 30, 50, 80]),
    "sum_pct_median": sorted(f["sum_pct"] for f in fund_rows)[len(fund_rows)//2] if fund_rows else None,
    "unknown_issuer_pct_median": sorted(f["unknown_issuer_pct"] for f in fund_rows)[len(fund_rows)//2] if fund_rows else None,
    "sum_pct_above_100": sum(1 for f in fund_rows if f["sum_pct"] > 100.5),
    "top_examples": sorted(fund_rows, key=lambda f: -f["top1"])[:10],
}

# 持仓与监控池的关系
out["coverage_vs_pool"] = dict(q("""SELECT
    (SELECT COUNT(*) FROM fund WHERE fund_status='active') active_funds,
    (SELECT COUNT(DISTINCT fcode) FROM fund_holding_bond) holding_funds,
    (SELECT COUNT(*) FROM src_zqcc_holding) src_rows,
    (SELECT COUNT(DISTINCT code) FROM src_zqcc_holding) src_funds""")[0])

# ---------- P1-2 家族/份额完整性 ----------
fam = q("""SELECT COUNT(*) n, SUM(member_count) mc FROM fund_family""")[0]
share = q("""SELECT COUNT(*) n, COUNT(DISTINCT family_id) fams FROM fund_share_class""")[0]
out["family_tables"] = {"fund_family": dict(fam), "fund_share_class": dict(share)}
out["family_orphans"] = dict(q("""SELECT
  (SELECT COUNT(*) FROM fund_family f WHERE NOT EXISTS
     (SELECT 1 FROM fund_share_class s WHERE s.family_id=f.family_id)) families_without_members,
  (SELECT COUNT(*) FROM (SELECT DISTINCT family_id FROM fund_share_class) s WHERE NOT EXISTS
     (SELECT 1 FROM fund_family f WHERE f.family_id=s.family_id)) shareclass_families_missing,
  (SELECT COUNT(*) FROM fund_share_class) shareclass_rows,
  (SELECT COUNT(*) FROM fund_share_class s WHERE s.is_primary=1) primary_rows""")[0])
out["member_count_mismatch"] = dict(q("""SELECT
  (SELECT COUNT(*) FROM (
     SELECT f.family_id, f.member_count, COUNT(s.fcode) real_n FROM fund_family f
     LEFT JOIN fund_share_class s ON s.family_id=f.family_id
     GROUP BY f.family_id HAVING f.member_count <> real_n)) mismatched_families""")[0])
out["multi_primary_families"] = q("""SELECT family_id, COUNT(*) n FROM fund_share_class
    WHERE is_primary=1 GROUP BY family_id HAVING n>1 LIMIT 10""")
out["primary_missing_families"] = q("""SELECT COUNT(*) n FROM (
    SELECT family_id FROM fund_share_class GROUP BY family_id HAVING SUM(is_primary)=0)""")[0]["n"]
out["dup_fcode_shareclass"] = q("""SELECT COUNT(*) n FROM (
    SELECT fcode FROM fund_share_class GROUP BY fcode HAVING COUNT(*)>1)""")[0]["n"]
out["class_letter_dist"] = [dict(r) for r in q("""SELECT COALESCE(class_letter,'<null>') l, COUNT(*) n
    FROM fund_share_class GROUP BY l ORDER BY n DESC LIMIT 12""")]
out["family_size_dist"] = [dict(r) for r in q("""SELECT member_count, COUNT(*) fams FROM fund_family
    GROUP BY member_count ORDER BY member_count LIMIT 10""")]

print(json.dumps(out, ensure_ascii=False, indent=2, default=str))

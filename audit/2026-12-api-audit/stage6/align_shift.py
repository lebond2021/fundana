"""date_shift 样本逐条与 EID 证据对齐：数值证据 vs 仅日期证据。

读 eid_arbiter_shift_result.json 的 rows 与 eid_evidence_shift/*.html：
  有值且 date_a 同值  -> 官方数值支持本地数值属于 date_a（错位不成立）
  有值但 date_a 无值   -> 官方在该日无值，本地数值来源可疑
  只有日期且含 date_a  -> 官方证明该日披露过，数值不可证（suspected 保持）
  连日期都没有         -> EID 窗口内无披露（与缺口"未披露"一致）
"""
from __future__ import annotations
import json, pathlib, collections

BASE = pathlib.Path(__file__).resolve().parent
res = json.loads((BASE / "eid_arbiter_shift_result.json").read_text(encoding="utf-8"))
TOL = 5e-4
rows = []
for r in res["rows"]:
    code, d, v = r["fcode"], r["date_a"], r["value_a"]
    f = BASE / "eid_evidence_shift" / ("%s_%s.html" % (code, d))
    with_val, dates = {}, set()
    if f.exists():
        try:
            payload = json.loads(f.read_text(encoding="utf-8", errors="replace"))
        except ValueError:
            payload = {}
        for row in payload.get("aaData") or []:
            day = (row.get("valuationDate") or "").strip()
            if not day:
                continue
            dates.add(day)
            sv = (row.get("shareNetValue") or "").strip()
            if sv:
                try:
                    with_val[day] = float(sv)
                except ValueError:
                    pass
    if d in with_val and v is not None:
        verdict = ("eid_value_confirms_date_a"
                   if abs(with_val[d] - float(v)) <= TOL else "eid_value_differs")
    elif d in dates:
        verdict = "eid_date_only"
    elif dates:
        verdict = "eid_window_without_date_a"
    else:
        verdict = "eid_no_record"
    rows.append({"fcode": code, "date_a": d, "value_a": v, "date_b": r.get("date_b"),
                 "eid_dates": len(dates), "eid_value_dates": len(with_val),
                 "eid_value_on_date_a": with_val.get(d), "verdict": verdict})
cnt = collections.Counter(r["verdict"] for r in rows)
out = {"n": len(rows), "verdicts": dict(cnt), "rows": rows}
(BASE / "eid_shift_alignment.json").write_text(
    json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
for r in rows:
    print("%s %s v=%s eid_val=%s %-26s eid_dates=%d" % (
        r["fcode"], r["date_a"], r["value_a"], r["eid_value_on_date_a"],
        r["verdict"], r["eid_dates"]))
print(dict(cnt))

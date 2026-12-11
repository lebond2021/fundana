"""P0-2/P0-3 证据：用真实 pingzhongdata 验证
1) 供应商 unitMoney 标记的除息日与 Δacc−Δnav 推导金额是否一致；
2) 累计净值口径：acc_nav − unit_nav 是否等于「累计现金分红（不复利）」；
若成立 → 累计净值是「累计派现」口径，不是分红再投资收益，不能当总收益。
"""
import json, urllib.request, sqlite3
from fundana.fetch import parsers

codes = ["003155", "000003", "050027", "110027", "070009", "100018", "019500",
         "003547", "008721", "006896", "001785", "213907", "016662", "290009"]
rows_out = []
for code in codes:
    url = "https://fund.eastmoney.com/pingzhongdata/%s.js" % code
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0",
                                               "Referer": "https://fund.eastmoney.com/"})
    try:
        txt = urllib.request.urlopen(req, timeout=30).read().decode("utf-8", "ignore")
        parsed = parsers.parse_pzd(txt)
    except Exception as exc:
        rows_out.append({"code": code, "status": "fail", "err": str(exc)[:80]})
        continue
    nav_rows = parsers.pzd_nav_rows(parsed["nav"], parsed["acc"])
    evs = parsers.pzd_corporate_actions(nav_rows)
    divs = [e for e in evs if e["event_type"] == "dividend"]
    cash_sum = round(sum(e["cash_per_unit"] or 0 for e in divs), 6)
    last = nav_rows[-1] if nav_rows else {}
    gap = None
    if last.get("acc_nav") and last.get("unit_nav"):
        gap = round(float(last["acc_nav"]) - float(last["unit_nav"]), 6)
    rows_out.append({"code": code, "status": "ok", "nav_points": len(nav_rows),
                     "dividends": len(divs),
                     "cash_sum": cash_sum, "acc_minus_unit": gap,
                     "gap_minus_cash": (round(gap - cash_sum, 6) if gap is not None else None),
                     "consistent": sum(1 for e in divs if e["verification_status"] == "VENDOR_CONSISTENT"),
                     "conflict": sum(1 for e in divs if e["verification_status"] == "CONFLICT"),
                     "first_div": (divs[0]["ex_date"] if divs else None),
                     "last_div": (divs[-1]["ex_date"] if divs else None)})
print(json.dumps(rows_out, ensure_ascii=False, indent=1))

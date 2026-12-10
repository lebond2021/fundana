"""EID 裁判第二轮：对 date_shift（疑似日期错位）样本按各自 date_a 就近开窗重查。

第一轮把窗口固定成 2026-11-20..12-09，而 date_shift 样本的 date_a 分布在 2026-03..12，
于是全部落在窗口外被记成 no_data —— 这是窗口设置错误，不是"EID 无数据"。
本轮对每条样本用 date_a±10 天开窗，判定：

  eid_on_date_a == value_a  → 数值确实属于 date_a，"错位"只是别处出现同值（suspected 正确）
  eid_on_date_a 存在但不等   → 官方同日值与本地不一致（真冲突，需要单独升级）
  eid 该日无值               → 官方未披露该日净值，本地数值来源可疑
"""
from __future__ import annotations
import json, sys, time, urllib.parse, pathlib, datetime as dt
import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from fundana.source6.parsers6 import parse_eid_page, ParseError

BASE = pathlib.Path(__file__).resolve().parent
IN = BASE / "eid_arbiter_result.json"
OUT = BASE / "eid_arbiter_shift_result.json"
EVID = BASE / "eid_evidence_shift"
GAP = 6.0


def eid_url(code, start_date, end_date, length=40):
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", "0"), ("iDisplayLength", str(length))]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"), ("fundType", ""),
              ("fundCompanyShortName", ""), ("fundCode", code), ("fundName", ""),
              ("startDate", start_date), ("endDate", end_date)]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


def shift(d, days):
    x = dt.date.fromisoformat(d) + dt.timedelta(days=days)
    return x.isoformat()


def main():
    data = json.loads(IN.read_text(encoding="utf-8"))
    rows = data["groups"]["date_shift"]
    sess = requests.Session()
    sess.headers.update({"User-Agent": "fundana-eid-arbiter/1.0"})
    out = []
    t0 = time.time()
    for i, r in enumerate(rows):
        code, d = r["fcode"], r["date_a"]
        lo, hi = shift(d, -10), shift(d, 10)
        rec = {"fcode": code, "date_a": d, "value_a": r["value_a"],
               "date_b": r["date_b"], "window": [lo, hi]}
        try:
            resp = sess.get(eid_url(code, lo, hi), timeout=30)
            body = resp.content
            EVID.mkdir(exist_ok=True)
            (EVID / ("%s_%s.html" % (code, d))).write_bytes(body)
            obs = parse_eid_page(body, code=code, observed_at="2026-12-09T10:40:00+08:00")
            s = {o.nav_date: o.unit_nav for o in obs}
            rec["eid_rows"] = len(s)
            rec["eid_on_date_a"] = s.get(d)
            v = r["value_a"]
            if rec["eid_on_date_a"] is not None and v is not None:
                rec["eid_matches_value_a"] = abs(float(rec["eid_on_date_a"]) - float(v)) <= 5e-4
            if v is not None:
                rec["eid_dates_with_same_value"] = sorted(
                    dd for dd, vv in s.items() if abs(float(vv) - float(v)) <= 5e-4)
            print("%2d/%d %s %s rows=%d on_a=%s match=%s" % (
                i + 1, len(rows), code, d, len(s), rec.get("eid_on_date_a"),
                rec.get("eid_matches_value_a")), flush=True)
        except (requests.RequestException, ParseError, ValueError) as exc:
            rec["eid"] = "no_data"
            rec["error"] = "%s: %s" % (type(exc).__name__, exc)
            print("%2d/%d %s %s ERROR %s" % (i + 1, len(rows), code, d, rec["error"]), flush=True)
        out.append(rec)
        if i + 1 < len(rows):
            time.sleep(GAP)

    same = sum(1 for r in out if r.get("eid_matches_value_a") is True)
    diff = sum(1 for r in out if r.get("eid_matches_value_a") is False)
    absent = sum(1 for r in out if r.get("eid_on_date_a") is None)
    other = sum(1 for r in out if r.get("eid_dates_with_same_value"))
    res = {"generated_at": "2026-12-09T10:45:00+08:00", "source": "eid.csrc.gov.cn",
           "n": len(out), "eid_confirms_value_on_date_a": same,
           "eid_same_date_conflict": diff, "eid_no_value_on_date_a": absent,
           "eid_value_appears_on_other_dates": other,
           "elapsed_s": round(time.time() - t0, 1), "rows": out}
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print("SUMMARY n=%d confirms_date_a=%d conflict=%d no_value=%d appears_other_dates=%d" % (
        len(out), same, diff, absent, other))
    print("elapsed %.1fs -> %s" % (time.time() - t0, OUT))


if __name__ == "__main__":
    main()

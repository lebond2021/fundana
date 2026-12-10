"""EID（证监会基金信息披露）作为独立裁判源：核验同日净值与"日期错位"是否成立。

只读：读 arbiter_sample.json（生产 nav_cross_check 抽样），对每只基金请求一次
EID 公开接口（6 秒间隔），把 EID 的 (估值日 → 单位净值) 与本地记录比对：

  pass 行        → EID 在 date_a 同日同值？(独立证据是否支持"同日一致")
  date_shift 行  → EID 在 date_a 的值是否等于 value_a？(若等于，"错位"只是数值重复)
  undetermined   → EID 能否给出该日期的正式净值（补充证据）
  missing 行     → EID 是否有该日净值（备用源可行性）

输出 stage6/eid_arbiter_result.json。
"""
from __future__ import annotations
import json, sys, time, urllib.parse, pathlib
import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from fundana.source6.parsers6 import parse_eid_page, ParseError

BASE = pathlib.Path(__file__).resolve().parent
SAMPLE = BASE / "arbiter_sample.json"
OUT = BASE / "eid_arbiter_result.json"
EVID = BASE / "eid_evidence"
GAP = 6.0
START, END = "2026-11-20", "2026-12-09"


def eid_url(code, start=0, length=40):
    pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
             ("iDisplayStart", str(start)), ("iDisplayLength", str(length))]
    pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
    pairs += [("mDataProp_4", "valuationDate"), ("fundType", ""),
              ("fundCompanyShortName", ""), ("fundCode", code), ("fundName", ""),
              ("startDate", START), ("endDate", END)]
    ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


def fetch(code, sess):
    url = eid_url(code)
    r = sess.get(url, timeout=30)
    body = r.content
    EVID.mkdir(exist_ok=True)
    (EVID / ("%s.html" % code)).write_bytes(body)
    return r.status_code, body


def main():
    data = json.loads(SAMPLE.read_text(encoding="utf-8"))
    rows = []
    for group in ("pass", "date_shift", "undetermined", "missing"):
        for r in data.get(group) or []:
            r["group"] = group
            rows.append(r)
    codes = sorted({r["fcode"] for r in rows})
    sess = requests.Session()
    sess.headers.update({"User-Agent": "fundana-eid-arbiter/1.0"})
    series = {}
    errors = {}
    t0 = time.time()
    for i, code in enumerate(codes):
        try:
            status, body = fetch(code, sess)
            obs = parse_eid_page(body, code=code,
                                 observed_at="2026-12-09T10:20:00+08:00")
            series[code] = {o.nav_date: o.unit_nav for o in obs}
            print("%3d/%d %s status=%s rows=%d" % (i + 1, len(codes), code, status, len(series[code])), flush=True)
        except (requests.RequestException, ParseError, ValueError) as exc:
            errors[code] = "%s: %s" % (type(exc).__name__, exc)
            print("%3d/%d %s ERROR %s" % (i + 1, len(codes), code, errors[code]), flush=True)
        if i + 1 < len(codes):
            time.sleep(GAP)

    def verdict(r):
        s = series.get(r["fcode"])
        if s is None:
            return {"eid": "no_data", "error": errors.get(r["fcode"])}
        d = r.get("date_a")
        v = r.get("value_a")
        same = s.get(d) if d else None
        out = {"eid_rows": len(s), "eid_on_date_a": same}
        if same is not None and v is not None:
            out["eid_matches_value_a"] = abs(float(same) - float(v)) <= 5e-4
        # EID 上是否存在与 value_a 相同的其他日期（邻近窗口）
        if v is not None:
            hits = [dd for dd, vv in s.items() if abs(float(vv) - float(v)) <= 5e-4]
            out["eid_dates_with_same_value"] = sorted(hits)[-5:]
        return out

    result = {"generated_at": "2026-12-09T10:25:00+08:00", "window": [START, END],
              "source": "eid.csrc.gov.cn (official disclosure)", "gap_s": GAP,
              "codes": len(codes), "elapsed_s": round(time.time() - t0, 1),
              "errors": errors, "groups": {}}
    for group in ("pass", "date_shift", "undetermined", "missing"):
        rs = [r for r in rows if r["group"] == group]
        items = [dict(r, eid=verdict(r)) for r in rs]
        result["groups"][group] = items
    OUT.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    for group, items in result["groups"].items():
        same = sum(1 for i in items if i["eid"].get("eid_matches_value_a") is True)
        diff = sum(1 for i in items if i["eid"].get("eid_matches_value_a") is False)
        nod = sum(1 for i in items if i["eid"].get("eid") == "no_data")
        print("SUMMARY %-13s n=%2d eid_same_value=%2d differs=%2d no_data=%2d" % (group, len(items), same, diff, nod))
    print("elapsed %.1fs -> %s" % (time.time() - t0, OUT))


if __name__ == "__main__":
    main()

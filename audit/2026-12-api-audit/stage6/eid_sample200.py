"""EID 独立跨源抽样（199 只，分层）：按两个通道分开记账。

通道 A（带净值）：EID 在 business_date 给出 shareNetValue → 与 canonical 同日值比对，
                  这才是"独立跨源可比行"，pair_kind=independent_channel（EID 是官方披露渠道）。
通道 B（只有披露日期）：只能证明"该基金在该日披露过"，不能作为数值证据；
                  既不进 comparable，也不进 mismatch，单列 disclosure_date_evidence。
无记录：窗口内无披露 → 对当日缺口"未披露"提供旁证（不是渠道缺失证据）。
"""
from __future__ import annotations
import json, sys, time, urllib.parse, pathlib, datetime as dt
import requests

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[3]))
from fundana.source6.contracts import sha256_hex

BASE = pathlib.Path(__file__).resolve().parent
SAMPLE = BASE / "eid_sample200.json"
CANON = BASE / "canonical200.json"
OUT = BASE / "eid_independent_sample_result.json"
EVID = BASE / "eid_evidence200"
GAP = 6.0
BD = "2026-12-08"
TOL = 5e-4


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


def rows_of(body):
    """返回 (dates_with_value: dict[date]->float, dates_only: set, raw_sha)。"""
    d = json.loads(body.decode("utf-8", "replace"))
    with_val, dates = {}, set()
    for r in d.get("aaData") or []:
        day = (r.get("valuationDate") or "").strip()
        if not day:
            continue
        dates.add(day)
        v = (r.get("shareNetValue") or "").strip()
        if v:
            try:
                with_val[day] = float(v)
            except ValueError:
                pass
    return with_val, dates, sha256_hex(body)


def main():
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    canon = json.loads(CANON.read_text(encoding="utf-8"))
    on_date, last = canon["on_date"], canon["last_nav_date"]
    lo = (dt.date.fromisoformat(BD) - dt.timedelta(days=10)).isoformat()
    hi = (dt.date.fromisoformat(BD) + dt.timedelta(days=10)).isoformat()
    sess = requests.Session()
    sess.headers.update({"User-Agent": "fundana-eid-sample/1.0"})
    EVID.mkdir(exist_ok=True)
    items, errors = [], {}
    codes = []
    for name, spec in sample["strata"].items():
        for c in spec["codes"]:
            codes.append((name, c))
    t0 = time.time()
    for i, (stratum, code) in enumerate(codes):
        rec = {"stratum": stratum, "fcode": code, "window": [lo, hi],
               "canonical_on_bd": (on_date.get(code) or {}).get("unit_nav"),
               "canonical_source": (on_date.get(code) or {}).get("source"),
               "last_nav_date": last.get(code)}
        try:
            body = sess.get(eid_url(code, lo, hi), timeout=30).content
            (EVID / ("%s.html" % code)).write_bytes(body)
            with_val, dates, sha = rows_of(body)
            rec.update(eid_sha256=sha, eid_records=len(dates),
                       eid_value_on_bd=with_val.get(BD),
                       eid_disclosed_on_bd=BD in dates,
                       eid_value_dates=len(with_val))
            v, c = with_val.get(BD), rec["canonical_on_bd"]
            if v is not None and c is not None:
                rec["channel"] = "value"
                rec["comparable"] = True
                rec["match"] = abs(float(v) - float(c)) <= TOL
            elif v is not None:
                rec["channel"] = "value"
                rec["comparable"] = False
                rec["note"] = "eid_value_no_canonical"
            elif BD in dates:
                rec["channel"] = "date_only"
                rec["comparable"] = False
            else:
                rec["channel"] = "none"
                rec["comparable"] = False
            print("%3d/%d %-16s %s ch=%-9s cmp=%s match=%s" % (
                i + 1, len(codes), stratum, code, rec["channel"],
                rec.get("comparable"), rec.get("match")), flush=True)
        except (requests.RequestException, ValueError) as exc:
            rec["channel"] = "error"
            errors[code] = "%s: %s" % (type(exc).__name__, exc)
            print("%3d/%d %s ERROR %s" % (i + 1, len(codes), code, errors[code]), flush=True)
        items.append(rec)
        if i + 1 < len(codes):
            time.sleep(GAP)

    def agg(rows):
        comp = [r for r in rows if r.get("comparable")]
        return {"n": len(rows), "unique_funds": len({r["fcode"] for r in rows}),
                "value_channel": sum(1 for r in rows if r.get("channel") == "value"),
                "comparable": len(comp),
                "match": sum(1 for r in comp if r.get("match")),
                "mismatch": sum(1 for r in comp if r.get("match") is False),
                "date_only": sum(1 for r in rows if r.get("channel") == "date_only"),
                "no_record": sum(1 for r in rows if r.get("channel") == "none"),
                "errors": sum(1 for r in rows if r.get("channel") == "error")}

    res = {"generated_at": "2026-12-09T11:05:00+08:00", "business_date": BD,
           "window": [lo, hi], "gap_s": GAP, "tolerance": TOL,
           "source": "eid.csrc.gov.cn (official disclosure, independent channel)",
           "elapsed_s": round(time.time() - t0, 1),
           "overall": agg(items),
           "by_stratum": {k: agg([r for r in items if r["stratum"] == k])
                          for k in sample["strata"]},
           "errors": errors, "items": items}
    OUT.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print("OVERALL", json.dumps(res["overall"], ensure_ascii=False))
    for k, v in res["by_stratum"].items():
        print("  %-16s %s" % (k, json.dumps(v, ensure_ascii=False)))
    print("elapsed %.1fs -> %s" % (time.time() - t0, OUT))


if __name__ == "__main__":
    main()

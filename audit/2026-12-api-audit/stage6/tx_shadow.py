#!/usr/bin/env python3
"""TX-01 最新净值影子 + TX-03 长历史缺口回补（只读 canonical 快照，不发生产请求）。"""
from __future__ import annotations
import json, time, urllib.request
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from fundana.source6.parsers6 import parse_tx_jj, parse_tx_year_all, ParseError
from fundana.source6.store import ShadowStore
from fundana.source6.contracts import now_iso, sha256_hex

HERE = Path(__file__).resolve().parent
POOL = json.loads((HERE / "tx_pool.json").read_text(encoding="utf-8"))
STORE = ShadowStore(str(HERE / "shadow62.db"))
AS_OF = POOL["as_of"]
CANON = POOL["canonical"]
TOL = 0.0005
UA = {"User-Agent": "Mozilla/5.0 (compatible; fundana-stage6-shadow/1.0)"}


def get(url, timeout=15):
    t0 = time.time()
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        body = resp.read()
    return body, round(time.time() - t0, 3), len(body)


def classify(code, obs):
    c = CANON.get(code)
    if obs is None:
        return "missing_both" if not c else "shadow_missing"
    if not c:
        return "shadow_only"
    if obs.nav_date != AS_OF:
        if abs(float(obs.unit_nav) - float(c["unit"])) <= TOL:
            return "date_mismatch_value_equal"
        return "date_mismatch"
    if abs(float(obs.unit_nav) - float(c["unit"])) <= TOL:
        return "same_day_match"
    return "same_day_mismatch"


def tx01():
    codes = []
    for key in ("screening", "missing_on_as_of", "never_nav", "historical_gap"):
        for c in POOL["pools"][key]:
            if c not in codes:
                codes.append(c)
    run = "TX-01-" + now_iso().replace(":", "")
    STORE.begin_run(run, "shadow", planned=len(codes))
    out = {"run_id": run, "as_of": AS_OF, "pool_total": len(codes), "requests": 0,
           "bytes": 0, "latency_ms": [], "by_pool": {}, "verdicts": {}, "errors": [],
           "samples": []}
    obs_by_code = {}
    B = 40
    for i in range(0, len(codes), B):
        batch = codes[i:i + B]
        url = "https://qt.gtimg.cn/?q=" + ",".join("jj" + c for c in batch)
        try:
            body, dt, n = get(url)
        except Exception as exc:
            out["errors"].append({"batch": batch[:3], "error": str(exc)[:200]})
            time.sleep(1.0)
            continue
        out["requests"] += 1
        out["bytes"] += n
        out["latency_ms"].append(int(dt * 1000))
        STORE.put_raw(sha256_hex(body), source_id="tx_nav", vendor="tencent",
                      code=batch[0], url=url, body=body)
        try:
            obs_list = parse_tx_jj(body, observed_at=now_iso(), source_id="tx_nav")
        except ParseError as exc:
            out["errors"].append({"batch": batch[:3], "parse": str(exc)[:200]})
            continue
        for ob in obs_list:
            STORE.put_obs(ob)
            obs_by_code[ob.code] = ob
        time.sleep(0.4)
    STORE.finish_run(run, fetched=out["requests"], parsed=len(obs_by_code),
                     failed=len(out["errors"]), note=json.dumps({"requests": out["requests"]}))
    for key, arr in POOL["pools"].items():
        v = {}
        for c in arr:
            verdict = classify(c, obs_by_code.get(c))
            v[verdict] = v.get(verdict, 0) + 1
            if len(out["samples"]) < 25 and verdict in ("date_mismatch", "same_day_mismatch", "shadow_missing"):
                ob = obs_by_code.get(c)
                out["samples"].append({"code": c, "pool": key, "verdict": verdict,
                                       "tx_date": getattr(ob, "nav_date", None),
                                       "tx_unit": getattr(ob, "unit_nav", None),
                                       "canon_unit": (CANON.get(c) or {}).get("unit")})
        out["by_pool"][key] = {"n": len(arr), "verdicts": v}
        for k2, n2 in v.items():
            out["verdicts"][k2] = out["verdicts"].get(k2, 0) + n2
    lat = sorted(out["latency_ms"])
    out["latency_ms"] = {"n": len(lat), "p50": lat[len(lat) // 2] if lat else None,
                         "max": lat[-1] if lat else None}
    out["coverage"] = {"pool_total": len(codes), "observed": len(obs_by_code),
                       "observed_pct": round(100.0 * len(obs_by_code) / max(1, len(codes)), 2)}
    return out


def tx03():
    codes = list(POOL["gaps_due"].keys())
    extra = [c for c in POOL["pools"]["historical_gap"] if c not in codes][:20]
    targets = codes + extra
    out = {"as_of": AS_OF, "codes": len(targets), "real_gap_codes": len(codes),
           "requests": 0, "errors": [], "per_code": {}, "real_gap_fillable": 0,
           "real_gap_total": 0}
    for c in targets:
        url = "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/%s.js" % c
        try:
            body, dt, n = get(url, timeout=20)
        except Exception as exc:
            out["errors"].append({"code": c, "error": str(exc)[:160]})
            time.sleep(0.6)
            continue
        out["requests"] += 1
        STORE.put_raw(sha256_hex(body), source_id="tx_year_all", vendor="tencent",
                      code=c, url=url, body=body)
        try:
            obs = parse_tx_year_all(body, code=c, observed_at=now_iso())
        except ParseError as exc:
            out["errors"].append({"code": c, "parse": str(exc)[:160]})
            time.sleep(0.6)
            continue
        for ob in obs:
            STORE.put_obs(ob)
        dates = sorted(o.nav_date for o in obs)
        rec = {"rows": len(dates), "first": dates[0] if dates else None,
               "last": dates[-1] if dates else None, "latency_ms": int(dt * 1000)}
        if c in POOL["gaps_due"]:
            gaps = POOL["gaps_due"][c]
            hit = [g for g in gaps if g in dates]
            rec["gaps"] = gaps
            rec["gaps_filled"] = hit
            rec["fillable"] = len(hit)
            out["real_gap_total"] += len(gaps)
            out["real_gap_fillable"] += len(hit)
        out["per_code"][c] = rec
        time.sleep(0.6)
    out["real_gap_fillable_pct"] = round(100.0 * out["real_gap_fillable"] / max(1, out["real_gap_total"]), 2)
    return out


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "both"
    path = HERE / "tx_shadow_result.json"
    res = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    if mode in ("both", "tx01"):
        res["tx01"] = tx01()
        print(json.dumps({k: res["tx01"][k] for k in ("pool_total", "requests", "coverage", "verdicts", "latency_ms")}, ensure_ascii=False))
    if mode in ("both", "tx03"):
        res["tx03"] = tx03()
        print(json.dumps({k: res["tx03"][k] for k in ("codes", "requests", "real_gap_total", "real_gap_fillable", "real_gap_fillable_pct")}, ensure_ascii=False))
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")

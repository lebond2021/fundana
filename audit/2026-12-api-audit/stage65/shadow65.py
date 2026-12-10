#!/usr/bin/env python
"""Stage 6.5 影子比较（真实请求 + 持久化 compare/conflict）。

与 stage6/shadow_run.py 的差别：
  * 每个 (基金, 来源, 目标日) 都写一条 compare，不再只统计 accepted；
  * 目标日固定 as_of，缺失/日期不符/同日冲突分别落 verdict；
  * 冲突单独落 conflict 表，带仲裁源（EID）结论。
只读生产库，影子库写在 /tmp（容器内），跑完 docker cp 出来。
"""
from __future__ import annotations

import hashlib
import json
import os
import random
import sqlite3
import sys
import time
import urllib.parse
from datetime import datetime

sys.path.insert(0, "/app")

import requests

from fundana.source6 import parsers6
from fundana.source6.store import ShadowStore

SAMPLE = "/s/sample65.json"
SHADOW = "/s/shadow65.db"
EVID = "/s/evidence65"
AS_OF = "2026-12-08"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
_last = {}


def gap(host, sec):
    prev = _last.get(host)
    if prev and time.time() - prev < sec:
        time.sleep(sec - (time.time() - prev))
    _last[host] = time.time()


def ro(path):
    conn = sqlite3.connect("file:%s?mode=ro" % path, uri=True)
    conn.row_factory = sqlite3.Row
    return conn


def pick_codes_unused(conn, n_screen=35, n_gap=15, n_never=10, seed=20261210):
    rnd = random.Random(seed)
    screen = [r["fcode"] for r in conn.execute(
        "SELECT fcode FROM fund_nav_daily WHERE nav_date=? ORDER BY fcode", (AS_OF,))]
    rnd.shuffle(screen)
    screen = screen[:n_screen]
    gaps = [r["fcode"] for r in conn.execute(
        "SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason IN ('missing_on_as_of','historical_gap')"
        " ORDER BY fcode")]
    rnd.shuffle(gaps)
    gaps = gaps[:n_gap]
    never = [r["fcode"] for r in conn.execute(
        "SELECT DISTINCT fcode FROM nav_gap_queue WHERE reason='never_nav' ORDER BY fcode")]
    rnd.shuffle(never)
    never = never[:n_never]
    seen, out = set(), []
    for c in screen + gaps + never:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return {"screening": screen, "gap": gaps, "never": never, "all": out}


def canonical_rows(conn, codes):
    q = ("SELECT fcode, nav_date, unit_nav FROM fund_nav_daily WHERE fcode IN (%s)"
         " AND nav_date<=? ORDER BY fcode, nav_date DESC" % ",".join("?" * len(codes)))
    latest = {}
    for r in conn.execute(q, list(codes) + [AS_OF]):
        latest.setdefault(r["fcode"], {"nav_date": r["nav_date"], "unit_nav": r["unit_nav"]})
    return latest


class Live:
    def __init__(self, store):
        self.store = store
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
        self.stats = {}

    def get(self, source_id, vendor, code, url, headers, *, min_gap=1.5, timeout=25):
        host = urllib.parse.urlparse(url).netloc
        gap(host, 6.0 if "eid.csrc" in host else min_gap)
        t0 = time.time()
        try:
            resp = self.s.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        except Exception as exc:                # noqa: BLE001
            self._fail(source_id)
            raise RuntimeError("%s: %s" % (type(exc).__name__, exc)) from exc
        ms = int((time.time() - t0) * 1000)
        if resp.status_code != 200 or not resp.content:
            self._fail(source_id)
            raise RuntimeError("HTTP %d" % resp.status_code)
        body = resp.content
        sha = hashlib.sha256(body).hexdigest()
        d = os.path.join(EVID, source_id.replace("/", "-"))
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "%s_%s.body" % (code.replace(",", "_")[:60],
                                              datetime.now().strftime("%H%M%S")))
        with open(path, "wb") as fh:
            fh.write(body)
        self.store.put_raw(sha, source_id=source_id, vendor=vendor, code=code, url=url,
                           body=body, path=path)
        st = self.stats.setdefault(source_id, {"n": 0, "ms": 0, "bytes": 0, "fail": 0})
        st["n"] += 1
        st["ms"] += ms
        st["bytes"] += len(body)
        return body

    def _fail(self, sid):
        st = self.stats.setdefault(sid, {"n": 0, "ms": 0, "bytes": 0, "fail": 0})
        st["fail"] += 1


def _hist(pool):
    out = {}
    for o in pool.values():
        out[o.nav_date] = out.get(o.nav_date, 0) + 1
    return dict(sorted(out.items(), reverse=True)[:5])


def main():
    out = {"as_of": AS_OF, "started_at": datetime.now().astimezone().isoformat(timespec="seconds")}
    with open(SAMPLE, encoding="utf-8") as fh:
        sample = json.load(fh)
    codes = sample["sample"]
    canon = sample["canonical"]
    out["sample"] = {k: (len(v) if isinstance(v, list) else v) for k, v in codes.items()}
    out["canonical_coverage"] = {
        "codes": len(codes["all"]),
        "with_as_of": sum(1 for c in codes["all"] if canon.get(c, {}).get("nav_date") == AS_OF),
        "with_any": len(canon),
        "none": [c for c in codes["all"] if c not in canon],
    }
    if os.path.exists(SHADOW):
        os.remove(SHADOW)
    store = ShadowStore(SHADOW)
    run_id = "stage65-" + datetime.now().strftime("%Y%m%dT%H%M%S")
    store.begin_run(run_id, label="stage65 shadow compare", planned=len(codes["all"]))
    live = Live(store)
    batch = "stage65"
    detail = []
    errors = []

    # ---- TX-01 批量（40/批）
    tx_obs = {}
    for i in range(0, len(codes["all"]), 40):
        chunk = codes["all"][i:i + 40]
        url = "https://qt.gtimg.cn/?q=" + ",".join("jj%s" % c for c in chunk)
        try:
            body = live.get("TX-01", "tencent", ",".join(chunk), url,
                            {"Referer": "https://gu.qq.com/"}, min_gap=1.0)
            obs = parsers6.parse_tx_jj(body, observed_at=datetime.now().astimezone().isoformat(
                timespec="seconds"))
            for o in obs:
                store.put_obs(o)
                prev = tx_obs.get(o.code)
                if prev is None or o.nav_date > prev.nav_date:
                    tx_obs[o.code] = o
            errors.extend([] for _ in ())
        except Exception as exc:                # noqa: BLE001
            errors.append({"source": "TX-01", "chunk": chunk[:3], "error": str(exc)})

    # ---- DJ-03 分页
    dj_obs = {}
    for c in codes["all"]:
        try:
            for page in (1, 2, 3):
                url = ("https://danjuanapp.com/djapi/fund/nav/history/%s?page=%d&size=1000"
                       % (c, page))
                body = live.get("DJ-03", "danjuan", c, url,
                                {"Referer": "https://danjuanfunds.com/"}, min_gap=1.2)
                got = parsers6.parse_dj_history(body, code=c)
                if not got:
                    break
                for o in got:
                    store.put_obs(o)
                    prev = dj_obs.get(c)
                    if prev is None or o.nav_date > prev.nav_date:
                        dj_obs[c] = o
                if len(got) < 1000:
                    break
        except Exception as exc:                # noqa: BLE001
            errors.append({"source": "DJ-03", "code": c, "error": str(exc)})

    # ---- EID 仲裁（只对冲突候选 / canonical 缺失的少数几只）
    eid_targets = [c for c in codes["all"] if c not in canon][:6]
    eid_targets += [c for c in codes["all"] if c in canon and c not in tx_obs][:4]
    eid = {}
    for c in eid_targets:
        # 与 stage6/eid_arbiter.py 实测可用的 aoData 结构一致（缺项会得 HTTP 500）
        pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
                 ("iDisplayStart", "0"), ("iDisplayLength", "40")]
        pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
        pairs += [("mDataProp_4", "valuationDate"), ("fundType", ""),
                  ("fundCompanyShortName", ""), ("fundCode", c), ("fundName", ""),
                  ("startDate", AS_OF), ("endDate", AS_OF)]
        ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
        url = ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
               + urllib.parse.quote(ao))
        try:
            body = live.get("EID-01", "eid", c, url,
                            {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html"},
                            min_gap=6.0)
            obs = parsers6.parse_eid_page(body, code=c,
                                          observed_at=datetime.now().astimezone().isoformat(
                                              timespec="seconds"))
            store.put_eid(code=c, window_start=AS_OF, window_end=AS_OF,
                          observed_at=datetime.now().astimezone().isoformat(timespec="seconds"),
                          body=body, obs=obs)
            for o in obs:
                store.put_obs(o)
                eid[c] = o
        except Exception as exc:                # noqa: BLE001
            errors.append({"source": "EID-01", "code": c, "error": str(exc)})

    def _direction(c_row, shadow):
        if not c_row or not shadow:
            return None
        a = str(c_row.get("nav_date") or "")[:10]
        b = str(shadow.get("nav_date") or "")[:10]
        if a == b:
            return "same_date"
        return "shadow_newer" if b > a else "shadow_older"

    # ---- 逐只 x 逐源 比对
    counts = {}
    for c in codes["all"]:
        c_row = canon.get(c)
        for vendor, pool in (("tencent", tx_obs), ("danjuan", dj_obs), ("eid", eid)):
            sh = pool.get(c)
            shadow = None
            if sh is not None:
                shadow = {"nav_date": sh.nav_date, "unit_nav": sh.unit_nav,
                          "vendor": sh.vendor}
            verdict = store.put_compare(batch, c, c_row, shadow)
            counts[vendor] = counts.get(vendor, {})
            counts[vendor][verdict] = counts[vendor].get(verdict, 0) + 1
            detail.append({"code": c, "vendor": vendor, "verdict": verdict,
                           "canonical_date": (c_row or {}).get("nav_date"),
                           "canonical_nav": (c_row or {}).get("unit_nav"),
                           "shadow_date": (shadow or {}).get("nav_date"),
                           "shadow_nav": (shadow or {}).get("unit_nav"),
                           # 方向：谁更新。date_mismatch 里绝大多数是影子已披露
                           # AS_OF 而后台 canonical 还停在上一日，不是数据错误。
                           "direction": _direction(c_row, shadow)})
    # ---- 同日冲突落 conflict（含 EID 仲裁）
    conflicts = []
    for c in codes["all"]:
        c_row = canon.get(c)
        if not c_row or c_row["nav_date"] != AS_OF:
            continue
        for vendor, pool in (("tencent", tx_obs), ("danjuan", dj_obs), ("eid", eid)):
            sh = pool.get(c)
            if sh is None:
                continue
            # 只有**同一净值日**的不同数值才算冲突。canonical 12-08 vs 影子 12-09
            # 是两个日期各自的正式值，不是冲突（Stage 6.4 的 48 条 unresolved 全是这类）。
            if str(sh.nav_date)[:10] != AS_OF:
                continue
            if abs(float(sh.unit_nav) - float(c_row["unit_nav"])) > 1e-4:
                arb = eid.get(c)
                verdict = ("arbiter_confirms_shadow" if arb and
                           abs(arb.unit_nav - sh.unit_nav) <= 1e-4 else
                           "arbiter_confirms_canonical" if arb and
                           abs(arb.unit_nav - c_row["unit_nav"]) <= 1e-4 else
                           "unresolved")
                store.put_conflict(batch, c, AS_OF,
                                   {"vendor": "em_pzd", "value": c_row["unit_nav"],
                                    "raw_sha256": None},
                                   {"vendor": sh.vendor, "value": sh.unit_nav,
                                    "raw_sha256": sh.raw_sha256},
                                   ({"vendor": "eid", "value": arb.unit_nav,
                                     "raw_sha256": arb.raw_sha256,
                                     "nav_date": arb.nav_date} if arb else None), verdict)
                conflicts.append({"code": c, "vendor": vendor, "verdict": verdict})

    store.finish_run(run_id, fetched=sum(v["n"] for v in live.stats.values()),
                     parsed=sum(v["n"] for v in live.stats.values()), failed=len(errors),
                     note="stage65 compare")
    out.update({
        "run_id": run_id,
        "compare_counts": counts,
        "conflicts": conflicts,
        "live": live.stats,
        "errors": errors,
        "shadow_stats": store.stats(),
        "detail": detail,
        "coverage": {
            "tx_obs": len(tx_obs), "dj_obs": len(dj_obs), "eid_obs": len(eid),
            "tx_latest_dates": {},
            "both_shadow": len(set(tx_obs) & set(dj_obs)),
            "shadow_only": len([c for c in codes["all"]
                                if c not in canon and (c in tx_obs or c in dj_obs)]),
            "canonical_only": len([c for c in codes["all"] if c in canon
                                   and c not in tx_obs and c not in dj_obs]),
        },
        "finished_at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "shadow_date_hist": {vendor: _hist(pool) for vendor, pool in
                             (("tencent", tx_obs), ("danjuan", dj_obs), ("eid", eid))},
    })
    store.close()
    with open("/s/shadow65_result.json", "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("run_id", "compare_counts", "live", "coverage",
                                           "conflicts")}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()

#!/usr/bin/env python
"""Stage 6 影子运行：真实拉取 TX-01/02/03、DJ-03，冲突时按需 EID-01，落影子库并比对生产。

只读生产（prod_facts.json 由 export_prod.py 导出），不写生产库、不改配置。
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import time
import urllib.parse
from datetime import datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(HERE))))  # 仓库根

from fundana.source6 import parsers6                                    # noqa: E402
from fundana.source6.chain import (ControlledSkip, FailoverChain, RateLimited,  # noqa: E402
                                   Source, SourceDown)
from fundana.source6.store import ShadowStore                            # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
EVID = os.path.join(HERE, "evidence")
SHADOW = os.path.join(HERE, "shadow.db")
_last = {}


def gap(host, sec):
    prev = _last.get(host)
    if prev and time.time() - prev < sec:
        time.sleep(sec - (time.time() - prev))
    _last[host] = time.time()


class Live:
    def __init__(self, store: ShadowStore, run_id: str):
        self.store = store
        self.run_id = run_id
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
        self.stats = {}

    def get(self, source_id, vendor, code, url, headers, *, min_gap=2.0, timeout=25,
            allow_redirects=True):
        host = urllib.parse.urlparse(url).netloc
        gap(host, 6.0 if "eid.csrc" in host else min_gap)
        t0 = time.time()
        try:
            resp = self.session.get(url, headers=headers, timeout=timeout,
                                    allow_redirects=allow_redirects)
        except Exception as exc:  # noqa: BLE001
            raise SourceDown("%s: %s" % (type(exc).__name__, exc)) from exc
        ms = int((time.time() - t0) * 1000)
        if resp.status_code in (429, 403):
            raise RateLimited("HTTP %d" % resp.status_code)
        if resp.status_code >= 500 or resp.status_code == 404:
            raise SourceDown("HTTP %d" % resp.status_code)
        if resp.status_code != 200 or not resp.content:
            raise SourceDown("HTTP %d len=%d" % (resp.status_code, len(resp.content)))
        body = resp.content
        sha = hashlib.sha256(body).hexdigest()
        safe = source_id.replace("/", "-")
        d = os.path.join(EVID, safe)
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "%s_%s_%s.body" % (safe, code.replace(",", "_")[:60],
                                                 datetime.now().strftime("%H%M%S")))
        with open(path, "wb") as fh:
            fh.write(body)
        self.store.put_raw(sha, source_id=source_id, vendor=vendor, code=code, url=url,
                           body=body, path=os.path.relpath(path, HERE))
        st = self.stats.setdefault(source_id, {"n": 0, "ms": 0, "bytes": 0, "fail": 0})
        st["n"] += 1
        st["ms"] += ms
        st["bytes"] += len(body)
        return body, sha, ms


def build_sources(live: Live, allowed_dj: set, tx_override_url: str | None = None,
                  store_obs=None):
    store_obs = store_obs or (lambda o: None)

    def tx_fetch(codes):
        out = []
        for i in range(0, len(codes), 40):
            chunk = codes[i:i + 40]
            url = tx_override_url or ("https://qt.gtimg.cn/?q=" + ",".join("jj%s" % c for c in chunk))
            try:
                body, sha, _ = live.get("TX-01/TX-02", "tencent", ",".join(chunk), url,
                                        {"Referer": "https://gu.qq.com/"}, min_gap=1.0)
                batch_obs = parsers6.parse_tx_jj(
                    body, observed_at=datetime.now().astimezone().isoformat(timespec="seconds"))
                for o in batch_obs:
                    store_obs(o)
                out.extend(batch_obs)
            except Exception as exc:  # noqa: BLE001 - 单批失败不能让整源丢结果
                live.partial = getattr(live, "partial", [])
                live.partial.append("%s: %s" % (type(exc).__name__, exc))
                continue
        if not out:
            raise SourceDown("腾讯批量全部批次失败：%s" % getattr(live, "partial", []))
        return out

    def dj_fetch(codes):
        out = []
        for c in codes:
            if c not in allowed_dj:
                continue
            url = "https://danjuanapp.com/djapi/fund/nav/history/%s?page=1&size=1000" % c
            body, sha, _ = live.get("DJ-03", "danjuan", c, url,
                                    {"Referer": "https://danjuanfunds.com/"}, min_gap=1.0)
            got = parsers6.parse_dj_history(body, code=c)
            for o in got:
                store_obs(o)
            out.extend(got)
        return out

    return (Source(source_id="tx_jj", vendor="tencent", fetch_many=tx_fetch),
            Source(source_id="dj_nav", vendor="danjuan", fetch_many=dj_fetch))


def eid_source(live: Live, nav_as_of: str):
    import json as _json

    def fetch(codes):
        out = []
        for c in codes:
            pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
                     ("iDisplayStart", "0"), ("iDisplayLength", "10")]
            pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
            pairs += [("mDataProp_4", "valuationDate"), ("fundType", ""),
                      ("fundCompanyShortName", ""), ("fundCode", c), ("fundName", ""),
                      ("startDate", nav_as_of), ("endDate", nav_as_of)]
            ao = _json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
            url = ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
                   + urllib.parse.quote(ao))
            body, sha, _ = live.get("EID-01", "csrc", c, url,
                                    {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html"},
                                    min_gap=1.0, allow_redirects=False)
            got = parsers6.parse_eid_page(body, code=c)
            for o in got:
                store.put_obs(o, run_id)
            out.extend(got)
        return out

    return Source(source_id="eid_fund", vendor="csrc", fetch_many=fetch, is_official=True,
                  is_arbiter=True)


def tx_history(live: Live, codes):
    out = {}
    for c in codes:
        url = "https://stockjs.finance.qq.com/fundUnitNavAll/data/year_all/%s.js" % c
        try:
            body, sha, _ = live.get("TX-03", "tencent", c, url, {"Referer": "https://gu.qq.com/"},
                                    min_gap=1.0, timeout=30)
            out[c] = parsers6.parse_tx_year_all(body, code=c)
        except Exception as exc:  # noqa: BLE001
            out[c] = exc
    return out


def main():
    facts = json.load(open(os.path.join(HERE, "prod_facts.json"), encoding="utf-8"))
    nav_as_of = facts["nav_as_of"]
    codes = facts["codes"]
    canon = facts["canonical"]
    gaps = facts["gaps"]
    run_id = "stage6-" + datetime.now().strftime("%Y%m%dT%H%M%S")
    store = ShadowStore(SHADOW)
    store.begin_run(run_id, "shadow-live", planned=len(codes))
    live = Live(store, run_id)
    report = {"run_id": run_id, "business_date": facts["business_date"],
              "nav_as_of": nav_as_of, "codes": len(codes)}

    # 1) 最新净值：腾讯批量为主，蛋卷为独立抽样源（仅 screening 样本 25 只）
    dj_codes = {r["fcode"] for r in facts["sample"]["screening"]}
    tx_src, dj_src = build_sources(live, dj_codes, store_obs=lambda o: store.put_obs(o, run_id))
    chain = FailoverChain([tx_src, dj_src], arbiter=eid_source(live, nav_as_of), tolerance=5e-4)
    res = chain.latest(codes, expected_date=nav_as_of, cross_check=sorted(dj_codes))
    for code, obs in list(res.accepted.items()) + list(res.stale.items()):
        store.put_obs(obs, run_id)
    report["chain"] = res.as_dict()

    # 2) 冲突：落库 + 裁判结果
    for cf in res.conflicts:
        store.put_conflict(run_id, cf["code"], cf["nav_date"], cf["a"], cf["b"],
                           cf["arbiter"], cf["verdict"])

    # 3) 历史回补：TX-03 覆盖缺口日期与 never_nav
    hist_codes = sorted({g["fcode"] for g in gaps} |
                        {r["fcode"] for r in facts["sample"]["never_nav"]} |
                        {r["fcode"] for r in facts["sample"]["historical_gap"]})
    hist = tx_history(live, hist_codes)
    hist_report = {}
    for code, obs in hist.items():
        if isinstance(obs, Exception):
            hist_report[code] = {"error": "%s: %s" % (type(obs).__name__, obs)}
            continue
        for o in obs:
            store.put_obs(o, run_id)
        hist_report[code] = {"rows": len(obs), "first": obs[0].nav_date,
                             "last": obs[-1].nav_date, "sha": obs[-1].raw_sha256[:12]}
    report["tx_history"] = hist_report

    # 4) 比对：canonical vs 腾讯最新 / vs 蛋卷最新
    def shadow_latest(vendor, code):
        r = store.latest_obs(vendor, code)
        return dict(r) if r else None

    for vendor in ("tencent", "danjuan"):
        for code in codes:
            s = shadow_latest(vendor, code)
            c = canon.get(code)
            store.put_compare(run_id, code, c, s)
    # 5) 缺口回补分析
    fill = []
    for g in gaps:
        code, gdate = g["fcode"], g["gap_date"]
        obs = hist.get(code)
        row = {"code": code, "gap_date": gdate, "reason": g["reason"],
               "canonical_nav": (canon.get(code) or {}).get("unit_nav")}
        if isinstance(obs, Exception):
            row["tx"] = "error"
        else:
            hit = next((o for o in obs if o.nav_date == gdate), None)
            row["tx_has_date"] = bool(hit)
            row["tx_unit_nav"] = hit.unit_nav if hit else None
            row["tx_first"] = obs[0].nav_date
            row["tx_rows"] = len(obs)
        fill.append(row)
    report["gap_backfill"] = fill

    store.finish_run(run_id, fetched=sum(s["n"] for s in live.stats.values()),
                     parsed=len(res.accepted) + len(res.stale),
                     failed=len(res.errors), note="shadow-live")
    report["live_stats"] = live.stats
    report["store"] = store.stats()
    out = os.path.join(HERE, "shadow_run_result.json")
    with open(out, "w", encoding="utf-8") as fh:
        json.dump(report, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"run_id": run_id, "chain": report["chain"], "live": live.stats,
                      "compare": report["store"]["compare"],
                      "conflicts": len(res.conflicts)}, ensure_ascii=False, indent=1))
    store.close()


if __name__ == "__main__":
    main()

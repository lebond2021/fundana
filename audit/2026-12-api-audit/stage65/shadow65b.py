#!/usr/bin/env python
"""Stage 6.5 §10.5：双目标日影子比较（真实请求 → 持久化 compare/conflict）。

解决上一版两个问题：
  1. compare 只按"canonical 最新日"比，导致影子 12-09 vs canonical 12-08 全记 date_mismatch；
     这里按**两个目标日**分别比：12-08（已发布日）与 12-09（库内最新但未正式发布）。
  2. conflict 没有同日前置，把"日期不同"当成数值冲突；现在只有同日不同值才落 conflict。
"""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.parse
from datetime import datetime

import requests

import sys
sys.path.insert(0, "/app")
from fundana.source6 import parsers6, store as store_mod  # noqa: E402

SAMPLE = "/out/sample65b.json"
SHADOW = "/out/shadow65b.db"
EVID = "/out/evidence65b"
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")
TOL = 5e-4
_last = {}


def gap(host, sec):
    prev = _last.get(host)
    if prev and time.time() - prev < sec:
        time.sleep(sec - (time.time() - prev))
    _last[host] = time.time()


class Live:
    def __init__(self, store):
        self.store = store
        self.s = requests.Session()
        self.s.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
        self.stats = {}

    def get(self, sid, vendor, code, url, headers, *, min_gap=1.2, timeout=25):
        host = urllib.parse.urlparse(url).netloc
        gap(host, 6.0 if "eid.csrc" in host else min_gap)
        t0 = time.time()
        st = self.stats.setdefault(sid, {"n": 0, "ms": 0, "bytes": 0, "fail": 0})
        try:
            resp = self.s.get(url, headers=headers, timeout=timeout, allow_redirects=True)
        except Exception:                    # noqa: BLE001
            st["fail"] += 1
            raise
        if resp.status_code != 200 or not resp.content:
            st["fail"] += 1
            raise RuntimeError("HTTP %d" % resp.status_code)
        body = resp.content
        sha = hashlib.sha256(body).hexdigest()
        d = os.path.join(EVID, sid.replace("/", "-"))
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "%s_%s.body" % (code.replace(",", "_")[:60],
                                              datetime.now().strftime("%H%M%S")))
        with open(path, "wb") as fh:
            fh.write(body)
        self.store.put_raw(sha, source_id=sid, vendor=vendor, code=code, url=url,
                           body=body, path=path)
        st["n"] += 1
        st["ms"] += int((time.time() - t0) * 1000)
        st["bytes"] += len(body)
        return body


def eid_url(code, day):
    ao = json.dumps([{"name": "sEcho", "value": "1"},
                     {"name": "iColumns", "value": "4"},
                     {"name": "iDisplayStart", "value": "0"},
                     {"name": "iDisplayLength", "value": "50"},
                     {"name": "mDataProp_0", "value": "fundCode"},
                     {"name": "mDataProp_1", "value": "fundName"},
                     {"name": "mDataProp_2", "value": "shareNetValue"},
                     {"name": "mDataProp_3", "value": "totalNetValue"},
                     {"name": "mDataProp_4", "value": "valuationDate"},
                     {"name": "fundType", "value": "1"},
                     {"name": "fundCompanyShortName", "value": ""},
                     {"name": "fundCode", "value": code},
                     {"name": "fundName", "value": ""},
                     {"name": "startDate", "value": day},
                     {"name": "endDate", "value": day}], separators=(",", ":"))
    return ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
            + urllib.parse.quote(ao))


def main() -> int:
    out = {"started_at": datetime.now().astimezone().isoformat(timespec="seconds")}
    with open(SAMPLE, encoding="utf-8") as fh:
        sample = json.load(fh)
    codes = sample["sample"]["all"]
    canon = sample["canonical_by_date"]
    out["sample"] = {k: len(v) for k, v in sample["sample"].items()}
    out["canonical"] = {d: len(m) for d, m in canon.items()}
    store = store_mod.ShadowStore(SHADOW)
    live = Live(store)
    run = "stage65b-" + datetime.now().strftime("%Y%m%dT%H%M%S")
    run = store.begin_run(run, label="dual-date compare")
    result = {"run_id": run, "dates": {}, "errors": [], "live": {},
              "conflicts": [], "detail": []}

    # ---- 抓取（每个来源一次批量/逐只），抓完再按两个日期分别比较
    tx, dj, eid = {}, {}, {}
    BATCH = 40
    for i in range(0, len(codes), BATCH):
        chunk = codes[i:i + BATCH]
        url = "https://qt.gtimg.cn/?q=" + ",".join("jj" + c for c in chunk)
        try:
            body = live.get("TX-01", "tencent", ",".join(chunk), url,
                            {"Referer": "https://gu.qq.com/"})
            for o in parsers6.parse_tx_jj(body):
                tx[o.code] = o
        except Exception as exc:              # noqa: BLE001
            result["errors"].append({"source": "TX-01", "codes": chunk, "error": str(exc)})
    for c in codes:
        url = "https://danjuanapp.com/djapi/fund/nav/history/%s?page=1&size=1000" % c
        try:
            body = live.get("DJ-03", "danjuan", c, url,
                            {"Referer": "https://danjuanfunds.com/"})
            obs = parsers6.parse_dj_history(body, code=c)
            if obs:
                dj[c] = obs[0]           # 倒序首行 = 最新
        except Exception as exc:          # noqa: BLE001
            result["errors"].append({"source": "DJ-03", "code": c, "error": str(exc)})
    for c in codes[:12]:
        day = sample["dates"][-1]
        try:
            body = live.get("EID-01", "eid", c, eid_url(c, day),
                            {"Referer": "http://eid.csrc.gov.cn/"}, min_gap=6.0)
            for o in parsers6.parse_eid_page(body, code=c):
                if o.nav_date == day:
                    eid[c] = o
                    break
        except Exception as exc:          # noqa: BLE001
            result["errors"].append({"source": "EID-01", "code": c, "error": str(exc)})

    # ---- 逐日期比较
    for day in sample["dates"]:
        batch = "cmp-%s-%s" % (day, run)
        counts = {}
        for c in codes:
            c_row = (canon[day] or {}).get(c)
            for vendor, pool in (("tencent", tx), ("danjuan", dj), ("eid", eid)):
                o = pool.get(c)
                sh = ({"nav_date": o.nav_date, "unit_nav": o.unit_nav,
                       "vendor": o.vendor, "raw_sha256": o.raw_sha256} if o else None)
                verdict = store.put_compare(batch, c, c_row, sh, tolerance=TOL)
                counts.setdefault(vendor, {})
                counts[vendor][verdict] = counts[vendor].get(verdict, 0) + 1
                direction = None
                if c_row and sh:
                    a, b = str(c_row.get("nav_date"))[:10], str(sh["nav_date"])[:10]
                    direction = ("same_date" if a == b else
                                 ("shadow_newer" if b > a else "shadow_older"))
                result["detail"].append({"target_date": day, "code": c, "vendor": vendor,
                                         "verdict": verdict, "direction": direction,
                                         "canonical_date": (c_row or {}).get("nav_date"),
                                         "canonical_nav": (c_row or {}).get("unit_nav"),
                                         "shadow_date": (sh or {}).get("nav_date"),
                                         "shadow_nav": (sh or {}).get("unit_nav")})
                if sh and c_row and str(sh["nav_date"])[:10] == day \
                        and abs(float(sh["unit_nav"]) - float(c_row["unit_nav"])) > TOL:
                    store.put_conflict(batch, c, day,
                                       {"vendor": "em_pzd", "value": c_row["unit_nav"],
                                        "raw_sha256": None},
                                       {"vendor": sh["vendor"], "value": sh["unit_nav"],
                                        "raw_sha256": sh.get("raw_sha256")},
                                       None, "unresolved")
                    result["conflicts"].append({"target_date": day, "code": c,
                                                "vendor": vendor,
                                                "canonical": c_row["unit_nav"],
                                                "shadow": sh["unit_nav"]})
        result["dates"][day] = {"counts": counts,
                                "canonical_with_date": len(canon[day] or {})}
    store.finish_run(run, fetched=sum(v["n"] for v in live.stats.values()),
                     parsed=len(tx) + len(dj) + len(eid), failed=len(result["errors"]),
                     note="stage65b dual-date compare")
    result["live"] = live.stats
    result["shadow_stats"] = store.stats()
    result["finished_at"] = datetime.now().astimezone().isoformat(timespec="seconds")
    with open("/out/shadow65b_result.json", "w", encoding="utf-8") as fh:
        json.dump(result, fh, ensure_ascii=False, indent=1)
    print(json.dumps({"dates": {d: v["counts"] for d, v in result["dates"].items()},
                      "conflicts": len(result["conflicts"]),
                      "errors": len(result["errors"]), "live": result["live"],
                      "shadow": result["shadow_stats"]}, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

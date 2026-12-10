#!/usr/bin/env python
"""Stage 6.3 §十二：真实影子采集（TX-01 容灾 / DJ-03 分页 / EID 轮换）+ 落库 + 比对。

只读生产快照（prod63.json 由 export63.py 从生产只读导出），不写生产库。
影子库 shadow63.db 用 obslog（只追加）+ shadow store（raw by sha256）。
"""
from __future__ import annotations

import hashlib
import json
import os
import statistics
import sys
import time
import urllib.parse
from datetime import datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from fundana.source6 import parsers6, obslog, sampling, dj as dj_mod  # noqa: E402
from fundana.source6.store import ShadowStore                            # noqa: E402

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/131.0 Safari/537.36"
EVID = os.path.join(HERE, "evidence63")
DB = os.path.join(HERE, "shadow63.db")
_last = {}


def gap(host, sec):
    prev = _last.get(host)
    if prev and time.time() - prev < sec:
        time.sleep(sec - (time.time() - prev))
    _last[host] = time.time()


class Live:
    def __init__(self, store, log, run_id):
        self.store, self.log, self.run_id = store, log, run_id
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
        self.stats = {}

    def get(self, source_id, vendor, code, url, headers, *, kind, min_gap=2.0,
            timeout=25, allow_redirects=True):
        host = urllib.parse.urlparse(url).netloc
        gap(host, 6.0 if "eid.csrc" in host else min_gap)
        t0 = time.time()
        try:
            resp = self.session.get(url, headers=headers, timeout=timeout,
                                    allow_redirects=allow_redirects)
        except Exception as exc:
            self.log.record_fetch(source_id=source_id, code=code, url=url,
                                  outcome="error", note="%s: %s" % (type(exc).__name__, exc),
                                  run_id=self.run_id)
            raise
        ms = int((time.time() - t0) * 1000)
        body = resp.content or b""
        sha = hashlib.sha256(body).hexdigest()
        d = os.path.join(EVID, source_id.replace("/", "-"))
        os.makedirs(d, exist_ok=True)
        path = os.path.join(d, "%s_%s_%s.body" % (source_id.replace("/", "-"),
                                                  str(code).replace(",", "_")[:60],
                                                  datetime.now().strftime("%H%M%S%f")[:12]))
        with open(path, "wb") as fh:
            fh.write(body)
        if body:
            self.store.put_raw(sha, source_id=source_id, vendor=vendor, code=str(code),
                               url=url, body=body, path=os.path.relpath(path, HERE))
        self.log.record_fetch(source_id=source_id, code=str(code), url=url,
                              http_status=resp.status_code, nbytes=len(body),
                              raw_sha256=sha if body else None,
                              outcome="ok" if resp.status_code == 200 and body else "http_%d" % resp.status_code,
                              run_id=self.run_id)
        st = self.stats.setdefault(source_id, {"requests": 0, "ms": [], "bytes": 0, "errors": 0})
        st["requests"] += 1
        st["ms"].append(ms)
        st["bytes"] += len(body)
        if resp.status_code != 200 or not body:
            st["errors"] += 1
        if resp.status_code in (429, 403):
            raise RuntimeError("rate_limited_%d" % resp.status_code)
        if resp.status_code >= 500:
            raise RuntimeError("http_%d" % resp.status_code)
        return body, sha, ms


def main():
    facts = json.load(open(os.path.join(HERE, "prod63.json"), encoding="utf-8"))
    nav_as_of = facts["nav_as_of"]
    codes = sorted({c for v in facts["codes"].values() for c in v})
    targets = list(facts["dj_targets"].keys())
    sample_dj = sorted(set(targets + codes[:30] + ["000003"]))
    run_id = "stage63-" + datetime.now().strftime("%Y%m%dT%H%M%S")
    conn = __import__("sqlite3").connect(DB)
    store = ShadowStore(DB)
    log = obslog.ObsLog(store.conn)
    live = Live(store, log, run_id)
    out = {"run_id": run_id, "nav_as_of": nav_as_of, "started_at": datetime.now().isoformat(timespec="seconds"),
           "codes": len(codes), "dj_codes": len(sample_dj), "targets": targets}
    errors = []

    # ---- TX-01 腾讯最新净值（批量，真实请求）
    tx_obs = []
    for i in range(0, len(codes), 40):
        chunk = codes[i:i + 40]
        url = "https://qt.gtimg.cn/?q=" + ",".join("jj%s" % c for c in chunk)
        try:
            body, sha, ms = live.get("TX-01", "tencent", ",".join(chunk), url,
                                     {"Referer": "https://gu.qq.com/"}, kind="latest",
                                     min_gap=1.0)
            got = parsers6.parse_tx_jj(body, observed_at=datetime.now().astimezone().isoformat(timespec="seconds"))
            for o in got:
                log.append(o, run_id=run_id)
            tx_obs.extend(got)
        except Exception as exc:
            errors.append({"source": "TX-01", "chunk": chunk[:3], "error": "%s: %s" % (type(exc).__name__, exc)})
    out["tx"] = {"obs": len(tx_obs), "codes": len({o.code for o in tx_obs})}

    # ---- DJ-03 分页（真实请求）：5 只目标基金 + 1 只长历史校验 + 30 只抽样第一页
    dj_rows = []
    paging = {}
    for c in sample_dj:
        deep = c in targets or c == "000003"
        size = 1000
        max_pages = 40 if deep else 1

        def fetch_page(code, page, sz, _c=c):
            url = ("https://danjuanapp.com/djapi/fund/nav/history/%s?page=%d&size=%d"
                   % (code, page, sz))
            body, sha, _ = live.get("DJ-03", "danjuan", "%s#p%d" % (code, page), url,
                                    {"Referer": "https://danjuanfunds.com/"},
                                    kind="paged", min_gap=1.0)
            data = json.loads(body.decode("utf-8", "ignore"))
            items = (data.get("data") or {}).get("items") or []
            total = (data.get("data") or {}).get("total") or data.get("total")
            # 真实响应原样解析（保留 raw sha 身份），不构造合成 body
            try:
                for obs in parsers6.parse_dj_history(body, code=code):
                    log.append(obs, run_id=run_id)
                    dj_rows.append(obs)
            except parsers6.ParseError as exc:
                errors.append({"source": "DJ-03", "code": code, "page": page, "error": str(exc)})
            return {"items": items, "total_items": total}

        try:
            items, meta = dj_mod.fetch_paged(fetch_page, c, page_size=size, max_pages=max_pages)
            if deep:
                paging[c] = meta.as_dict()
            if c == "000003" and meta.rows <= 0:
                errors.append({"source": "DJ-03", "code": c, "error": "empty"})
        except Exception as exc:
            errors.append({"source": "DJ-03", "code": c, "error": "%s: %s" % (type(exc).__name__, exc)})
    out["dj"] = {"obs": len(dj_rows), "codes": len({o.code for o in dj_rows}), "paging": paging}

    # ---- EID 轮换抽样（预算 20，6s 间隔，证据只追加）
    picked = sampling.rotation_slice(codes, 20, round_index=0, seed="stage63-eid")
    eid = {"requested": len(picked), "value": 0, "date_only": 0, "no_record": 0,
           "errors": 0, "codes": picked}
    for c in picked:
        pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
                 ("iDisplayStart", "0"), ("iDisplayLength", "10")]
        pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
        pairs += [("mDataProp_4", "valuationDate"), ("fundType", ""),
                  ("fundCompanyShortName", ""), ("fundCode", c), ("fundName", ""),
                  ("startDate", nav_as_of), ("endDate", nav_as_of)]
        ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
        url = ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
               + urllib.parse.quote(ao))
        try:
            body, sha, _ = live.get("EID-01", "csrc", c, url,
                                    {"Referer": "http://eid.csrc.gov.cn/fund/disclose/index.html"},
                                    kind="arbiter", min_gap=1.0, allow_redirects=False)
            try:
                got = parsers6.parse_eid_page(body, code=c)
            except parsers6.ParseError:
                got = []
            if not got:
                eid["no_record"] += 1
            for o in got:
                log.append(o, run_id=run_id)
                if o.nav_kind == "unit_nav" and o.unit_nav:
                    eid["value"] += 1
                else:
                    eid["date_only"] += 1
        except Exception as exc:
            eid["errors"] += 1
            errors.append({"source": "EID-01", "code": c, "error": "%s: %s" % (type(exc).__name__, exc)})
    out["eid"] = eid

    # ---- 比对：与生产 canonical（nav_as_of 当天 + 近 7 日）逐条对照
    canon = facts["canonical"]
    hist = facts["canonical_hist"]
    comparisons = {"same_day_match": 0, "same_day_mismatch": 0, "date_mismatch": 0,
                   "shadow_only": 0, "not_comparable": 0, "by_source": {}}
    examples = []

    def note(src, verdict, code, nav_date=None, detail=None):
        comparisons[verdict] += 1
        b = comparisons["by_source"].setdefault(src, {"same_day_match": 0, "same_day_mismatch": 0,
                                                      "date_mismatch": 0, "shadow_only": 0,
                                                      "not_comparable": 0})
        b[verdict] += 1
        if len(examples) < 12 and verdict != "same_day_match":
            examples.append({"source": src, "code": code, "nav_date": nav_date,
                             "verdict": verdict, "detail": detail})

    uniq = {}
    for o in tx_obs + dj_rows:
        uniq[(o.source_id, o.code, o.nav_date)] = o
    out["obs_unique"] = {"tx": len({(o.code, o.nav_date) for o in tx_obs}),
                         "dj": len({(o.code, o.nav_date) for o in dj_rows}),
                         "total": len(uniq)}
    for o in uniq.values():
        if o.nav_date != nav_as_of or not o.unit_nav:
            continue
        base = canon.get(o.code)
        src = o.source_id
        if not base or base.get("unit_nav") in (None, ""):
            note(src, "shadow_only", o.code, o.nav_date)
            continue
        if abs(float(o.unit_nav) - float(base["unit_nav"])) <= 5e-4:
            note(src, "same_day_match", o.code, o.nav_date)
        else:
            other = (hist.get(o.code) or {}).get(nav_as_of)
            if other and abs(float(o.unit_nav) - float(other)) <= 5e-4:
                note(src, "date_mismatch", o.code, o.nav_date,
                     {"value": str(o.unit_nav), "canonical": base["unit_nav"]})
            else:
                note(src, "same_day_mismatch", o.code, o.nav_date,
                     {"value": str(o.unit_nav), "canonical": base["unit_nav"]})
    out["comparisons"] = comparisons
    out["examples"] = examples

    # ---- 每源健康
    health = {}
    for sid, st in live.stats.items():
        ms = sorted(st["ms"])
        health[sid] = {"requests": st["requests"], "errors": st["errors"],
                       "bytes": st["bytes"],
                       "p50_ms": ms[len(ms)//2] if ms else None,
                       "p95_ms": ms[min(len(ms)-1, int(len(ms)*0.95))] if ms else None}
    out["health"] = health
    out["errors"] = errors
    out["finished_at"] = datetime.now().isoformat(timespec="seconds")

    cur = store.conn.execute("SELECT COUNT(*) FROM nav_obs_v2").fetchone()[0]
    fetches = store.conn.execute("SELECT COUNT(*) FROM fetch_event").fetchone()[0]
    out["store"] = {"nav_obs_v2": cur, "fetch_event": fetches,
                    "raw": store.conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0]}
    with open(os.path.join(HERE, "shadow63_result.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=2)
    print(json.dumps({k: out[k] for k in ("run_id", "codes", "tx", "dj", "eid", "comparisons", "health", "store")},
                     ensure_ascii=False, indent=2))
    if errors:
        print("ERRORS", json.dumps(errors[:6], ensure_ascii=False))


if __name__ == "__main__":
    main()

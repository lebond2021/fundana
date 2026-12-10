#!/usr/bin/env python
"""Stage 6.4 §15.1：可重复运行、状态可追溯、失败可恢复的影子采集任务。

和 stage6.3 的 shadow63.py 的区别（那是一次性脚本）：

* **任务身份**：run_id = shadow6-<slot>，slot 默认取业务日；同一 slot 已成功
  跑过就直接返回 duplicate_task（不重复打接口、不重复写观测）。
* **断点恢复**：按 run_id 查 nav_obs_v2，已经落过的 code 不再请求。
* **请求预算**：每源有 codes/requests 上限，EID 6s 间隔；429/5xx 触发指数退避，
  连续失败到上限就降级（记 degraded，不假装成功）。
* **幂等**：raw 以 sha256 为身份、观测以 (code,vendor,nav_date) 为身份、
  证据以 evidence_id 为身份，重复运行不会产生重复事实。
* **可追溯**：source_run 一行记 planned/fetched/parsed/failed/note；台账
  shadow_ledger.json 记每个 slot 的交易日状态。

用法：
  python shadow_task.py --slot 2026-12-09 [--force] [--max-codes 60]
                        [--eid-budget 20] [--db shadow63.db] [--prod prod63.json]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import urllib.parse
from datetime import datetime

import requests

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, ROOT)

from fundana.source6 import parsers6, obslog, sampling, dj as dj_mod  # noqa: E402
from fundana.source6.contracts import PARSER_VERSION  # noqa: E402
from fundana.source6.store import ShadowStore                            # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "Chrome/131.0 Safari/537.36")
EVID = os.path.join(HERE, "evidence64")
LEDGER = os.path.join(HERE, "shadow_ledger.json")
_last = {}


def gap(host, sec):
    prev = _last.get(host)
    if prev and time.time() - prev < sec:
        time.sleep(sec - (time.time() - prev))
    _last[host] = time.time()


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


class Live:
    """带预算、退避与事件记录的取数器。"""

    def __init__(self, store, log, run_id, *, retries=2, backoff=3.0):
        self.store, self.log, self.run_id = store, log, run_id
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": UA, "Accept-Encoding": "gzip, deflate"})
        self.stats = {}
        self.retries, self.backoff = retries, backoff

    def _once(self, source_id, vendor, code, url, headers, timeout, allow_redirects):
        host = urllib.parse.urlparse(url).netloc
        gap(host, 6.0 if "eid.csrc" in host else 1.0)
        t0 = time.time()
        resp = self.session.get(url, headers=headers, timeout=timeout,
                                allow_redirects=allow_redirects)
        ms = int((time.time() - t0) * 1000)
        body = resp.content or b""
        sha = hashlib.sha256(body).hexdigest()
        if body:
            d = os.path.join(EVID, source_id.replace("/", "-"))
            os.makedirs(d, exist_ok=True)
            path = os.path.join(d, "%s_%s_%s.body" % (
                source_id.replace("/", "-"), str(code).replace(",", "_")[:60],
                datetime.now().strftime("%H%M%S%f")[:12]))
            with open(path, "wb") as fh:
                fh.write(body)
            self.store.put_raw(sha, source_id=source_id, vendor=vendor, code=str(code),
                               url=url, body=body, path=os.path.relpath(path, HERE))
        self.log.record_fetch(source_id=source_id, code=str(code), url=url,
                              http_status=resp.status_code, nbytes=len(body),
                              raw_sha256=sha if body else None,
                              outcome=("ok" if resp.status_code == 200 and body
                                       else "http_%d" % resp.status_code),
                              run_id=self.run_id)
        st = self.stats.setdefault(source_id, {"requests": 0, "ms": [], "bytes": 0,
                                              "errors": 0, "retries": 0})
        st["requests"] += 1
        st["ms"].append(ms)
        st["bytes"] += len(body)
        if resp.status_code != 200 or not body:
            st["errors"] += 1
        return resp.status_code, body, sha, ms

    def get(self, source_id, vendor, code, url, headers, *, timeout=25,
            allow_redirects=True):
        last = None
        for attempt in range(self.retries + 1):
            try:
                status, body, sha, ms = self._once(source_id, vendor, code, url,
                                                   headers, timeout, allow_redirects)
            except Exception as exc:                       # 网络层失败也重试
                last = "%s: %s" % (type(exc).__name__, exc)
                self.stats.setdefault(source_id, {"requests": 0, "ms": [], "bytes": 0,
                                                  "errors": 0, "retries": 0})["errors"] += 1
            else:
                if status in (429, 403, 500, 502, 503, 504):
                    last = "http_%d" % status
                elif status != 200 or not body:
                    last = "empty_%d" % status
                else:
                    return body, sha, ms
            if attempt < self.retries:
                self.stats[source_id]["retries"] += 1
                time.sleep(self.backoff * (2 ** attempt))
        raise RuntimeError(last or "unknown")


def _done_codes(conn, run_id):
    try:
        rows = conn.execute("SELECT DISTINCT code FROM nav_obs_v2 WHERE run_id=?",
                            (run_id,)).fetchall()
    except Exception:
        return set()
    return {r[0] for r in rows}


def _load_ledger():
    if os.path.isfile(LEDGER):
        try:
            return json.load(open(LEDGER, encoding="utf-8"))
        except ValueError:
            pass
    return {"slots": {}}


def _save_ledger(led):
    tmp = LEDGER + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(led, fh, ensure_ascii=False, indent=1, sort_keys=True)
    os.replace(tmp, LEDGER)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", default=None, help="业务日 YYYY-MM-DD，默认取生产 nav_as_of")
    ap.add_argument("--force", action="store_true", help="忽略同日已完成，强制重跑")
    ap.add_argument("--resume", action="store_true", help="接续 partial：只补没落库的 code")
    ap.add_argument("--max-codes", type=int, default=60, help="TX 批量覆盖的基金数上限")
    ap.add_argument("--eid-budget", type=int, default=20, help="EID 请求预算")
    ap.add_argument("--db", default=os.path.join(HERE, "shadow63.db"))
    ap.add_argument("--prod", default=os.path.join(HERE, "prod63.json"))
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    facts = json.load(open(args.prod, encoding="utf-8"))
    slot = args.slot or facts["nav_as_of"]
    run_id = "shadow6-%s" % slot

    store = ShadowStore(args.db)
    conn = store.conn
    log = obslog.ObsLog(conn)
    led = _load_ledger()
    prev = led["slots"].get(slot) or {}

    # 同一 slot 已经跑过（ok 或 partial）就不再打接口：重复任务保护。partial
    # 想接着补就跑 --resume（只补本轮没落库的 code），想整体重来跑 --force。
    if prev.get("status") in ("ok", "partial") and not (args.force or args.resume):
        print(json.dumps({"run_id": run_id, "status": "duplicate_task",
                          "slot": slot, "previous": prev}, ensure_ascii=False, indent=1))
        return 0
    if args.dry_run:
        print(json.dumps({"run_id": run_id, "slot": slot, "would_run": True,
                          "prev": prev}, ensure_ascii=False, indent=1))
        return 0

    store.begin_run(run_id, label="shadow6 slot=%s" % slot, planned=args.max_codes)
    started = now_iso()
    live = Live(store, log, run_id)
    done = _done_codes(conn, run_id)          # 断点恢复：本轮已落库的不再请求
    out = {"run_id": run_id, "slot": slot, "started_at": started,
           "nav_as_of": facts["nav_as_of"], "resumed_codes": len(done)}
    errors = []

    codes = sorted({c for v in facts["codes"].values() for c in v})
    todo = [c for c in codes if c not in done][:max(0, args.max_codes)]
    out["tx_planned"] = len(todo)

    tx_obs = []
    for i in range(0, len(todo), 40):
        chunk = todo[i:i + 40]
        url = "https://qt.gtimg.cn/?q=" + ",".join("jj%s" % c for c in chunk)
        try:
            body, sha, ms = live.get("TX-01", "tencent", ",".join(chunk), url,
                                     {"Referer": "https://gu.qq.com/"})
            got = parsers6.parse_tx_jj(body, observed_at=now_iso())
            for o in got:
                log.append(o, run_id=run_id)
            tx_obs.extend(got)
        except Exception as exc:
            errors.append({"source": "TX-01", "chunk": chunk[:3],
                           "error": "%s: %s" % (type(exc).__name__, exc)})
    out["tx"] = {"obs": len(tx_obs), "codes": len({o.code for o in tx_obs})}

    # DJ-03：分页取当日（deep 只对 000003 与目标池）
    dj_rows = []
    dj_codes = sorted(set(list(facts.get("dj_targets", {}).keys()) + ["000003"]))
    for c in dj_codes[:12]:
        def fetch_page(code, page, sz, _c=c):
            url = ("https://danjuanapp.com/djapi/fund/nav/history/%s?page=%d&size=%d"
                   % (code, page, sz))
            body, sha, _ = live.get("DJ-03", "danjuan", "%s#p%d" % (code, page), url,
                                    {"Referer": "https://danjuanfunds.com/"})
            data = json.loads(body.decode("utf-8", "ignore"))
            items = (data.get("data") or {}).get("items") or []
            if not items:
                # 空页 = 分页到底，不是错误。解析器对空 items 会抛 ParseError，
                # 早先把它记成 source error，导致每轮都"有 5 个失败"。
                return {"items": [], "total_items":
                        (data.get("data") or {}).get("total") or data.get("total")}
            try:
                for obs in parsers6.parse_dj_history(body, code=code):
                    log.append(obs, run_id=run_id)
                    dj_rows.append(obs)
            except parsers6.ParseError as exc:
                errors.append({"source": "DJ-03", "code": code, "page": page,
                               "error": str(exc)})
            return {"items": items,
                    "total_items": (data.get("data") or {}).get("total") or data.get("total")}
        try:
            dj_mod.fetch_paged(fetch_page, c, page_size=1000,
                               max_pages=6 if c in facts.get("dj_targets", {}) else 1)
        except Exception as exc:
            errors.append({"source": "DJ-03", "code": c,
                           "error": "%s: %s" % (type(exc).__name__, exc)})
    out["dj"] = {"obs": len(dj_rows), "codes": len({o.code for o in dj_rows})}

    # EID 轮换（预算 + 6s），按 slot 序号轮换，不重复打同一批
    round_index = int(datetime.fromisoformat(slot).toordinal() % 37)
    picked = sampling.rotation_slice(codes, args.eid_budget, round_index=round_index,
                                     seed="shadow6")
    eid = {"requested": len(picked), "value": 0, "date_only": 0, "no_record": 0,
           "errors": 0, "codes": picked}
    for c in picked:
        pairs = [("sEcho", "1"), ("iColumns", "5"), ("sColumns", ""),
                 ("iDisplayStart", "0"), ("iDisplayLength", "10")]
        pairs += [("mDataProp_%d" % i, "fund1") for i in range(4)]
        pairs += [("mDataProp_4", "valuationDate"), ("fundType", ""),
                  ("fundCompanyShortName", ""), ("fundCode", c), ("fundName", ""),
                  ("startDate", slot), ("endDate", slot)]
        ao = json.dumps([{"name": k, "value": v} for k, v in pairs], ensure_ascii=False)
        url = ("http://eid.csrc.gov.cn/fund/disclose/getPublicFundJZInfoMore.do?aoData="
               + urllib.parse.quote(ao))
        try:
            body, sha, _ = live.get("EID-01", "csrc", c, url,
                                    {"Referer":
                                     "http://eid.csrc.gov.cn/fund/disclose/index.html"},
                                    allow_redirects=False)
            try:
                got = parsers6.parse_eid_page(body, code=c, observed_at=now_iso())
            except parsers6.ParseError:
                got = []
            if not got:
                eid["no_record"] += 1
            # 证据只追加：同一 (code,窗口,采集时刻) 不会覆盖上一次响应身份
            try:
                store.put_eid(code=c, window_start=slot, window_end=slot,
                              observed_at=now_iso(), raw_sha256=sha,
                              rows=[{"nav_date": o.nav_date, "unit_nav": o.unit_nav}
                                    for o in got if o.unit_nav],
                              channel=("value" if any(o.unit_nav for o in got)
                                       else ("date_only" if got else "no_record")),
                              has_value=any(bool(o.unit_nav) for o in got),
                              parser_version=PARSER_VERSION,
                              note="shadow6|%s" % slot)
            except Exception as exc:                  # 证据写失败不阻断采集
                errors.append({"source": "EID-01", "code": c,
                               "error": "put_eid: %s" % exc})
            for o in got:
                log.append(o, run_id=run_id)
                if o.nav_kind == "unit_nav" and o.unit_nav:
                    eid["value"] += 1
                else:
                    eid["date_only"] += 1
        except Exception as exc:
            eid["errors"] += 1
            errors.append({"source": "EID-01", "code": c,
                           "error": "%s: %s" % (type(exc).__name__, exc)})
    out["eid"] = eid

    health = {}
    for sid, st in live.stats.items():
        ms = sorted(st["ms"])
        health[sid] = {"requests": st["requests"], "errors": st["errors"],
                       "retries": st["retries"], "bytes": st["bytes"],
                       "p50_ms": ms[len(ms) // 2] if ms else None,
                       "p95_ms": ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else None}
    out["health"] = health
    out["errors"] = errors
    out["finished_at"] = now_iso()

    parsed = out["tx"]["obs"] + out["dj"]["obs"]
    failed = sum(h["errors"] for h in health.values())
    status = "ok" if not errors else ("partial" if parsed else "failed")
    store.finish_run(run_id, fetched=sum(h["requests"] for h in health.values()),
                     parsed=parsed, failed=failed,
                     note="status=%s|tx=%d|dj=%d|eid_value=%d"
                          % (status, out["tx"]["codes"], out["dj"]["codes"],
                             eid["value"]))
    out["status"] = status
    out["store"] = {"nav_obs_v2": conn.execute(
        "SELECT COUNT(*) FROM nav_obs_v2").fetchone()[0],
        "fetch_event": conn.execute("SELECT COUNT(*) FROM fetch_event").fetchone()[0],
        "raw": conn.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0],
        "eid_evidence": conn.execute("SELECT COUNT(*) FROM eid_evidence").fetchone()[0]}

    led["slots"][slot] = {"run_id": run_id, "status": status, "started_at": started,
                          "finished_at": out["finished_at"],
                          "tx_codes": out["tx"]["codes"], "dj_codes": out["dj"]["codes"],
                          "eid_value": eid["value"], "errors": len(errors)}
    _save_ledger(led)
    with open(os.path.join(HERE, "shadow_task_%s.json" % slot), "w",
              encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
    print(json.dumps({k: out[k] for k in ("run_id", "slot", "status", "resumed_codes",
                                          "tx", "dj", "eid", "health", "store")},
                     ensure_ascii=False, indent=1))
    return 0 if status == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())

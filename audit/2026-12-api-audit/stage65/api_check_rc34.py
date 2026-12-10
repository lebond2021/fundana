#!/usr/bin/env python
"""Stage 6.5 §12：用最终候选镜像从"恢复卷"启动 API，抽查关键接口的真实内容。

不能只看 healthz：镜像里 /app/var 是真实目录，若只用 ln -sfn 覆盖，serve 会在镜像层
新建空库并把 55 个迁移全跑一遍 —— healthz 仍 200（tables=76），但 fund=0、
publications/current 报 publication_unavailable。因此必须先 rm -rf 再建符号链接，
并且核对 publication_id / run_id / rankings 行数这些"内容级"字段。
"""
from __future__ import annotations
import json, os, sys, time, urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:%s/api/v1" % (sys.argv[1] if len(sys.argv) > 1 else "18095")
RES = os.environ.get("RES") or "/out/restore_api_check_rc34.json"
PATHS = ["/healthz", "/health/daily", "/funds/000003", "/publications/current",
         "/report/current", "/rankings?limit=50", "/universe/coverage", "/operations/status"]


def get(path):
    url = BASE + path
    t = time.time()
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            body = r.read()
            code = r.status
    except urllib.error.HTTPError as exc:  # 4xx/5xx 也要留证
        body = exc.read()
        code = exc.code
    except Exception as exc:
        return {"path": path, "error": "%s: %s" % (type(exc).__name__, exc)}
    out = {"path": path, "http": code, "bytes": len(body),
           "elapsed_ms": round((time.time() - t) * 1000)}
    try:
        data = json.loads(body.decode("utf-8"))
    except Exception:
        out["body_head"] = body[:200].decode("utf-8", "replace")
        return out
    payload = data.get("data") if isinstance(data, dict) else None
    if isinstance(payload, dict):
        for k in ("tables", "publication_id", "run_id", "generation",
                  "nav_as_of", "bond_funds", "gate_status"):
            if k in payload:
                out[k] = payload[k]
        if "status" in payload:
            out["payload_status"] = payload["status"]
        if isinstance(payload.get("rows"), list):
            out["rows"] = len(payload["rows"])
        if isinstance(payload.get("rankings"), list):
            out["rows"] = len(payload["rankings"])
        if isinstance(payload.get("items"), list):
            out["rows"] = len(payload["items"])
        if isinstance(payload.get("checks"), dict):
            out["checks"] = sorted(payload["checks"].keys())
    elif isinstance(payload, list):
        out["rows"] = len(payload)
    return out


def main():
    res = {"base": BASE, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "endpoints": []}
    for p in PATHS:
        res["endpoints"].append(get(p))
    res["all_ok"] = all(e.get("http") == 200 for e in res["endpoints"])
    Path(RES).write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(res, ensure_ascii=False, indent=1)[:4000])


if __name__ == "__main__":
    main()

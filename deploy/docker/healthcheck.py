"""容器健康检查：GET /api/v1/healthz 必须 200 且 data.status=ok。

标准库实现，镜像里不需要 curl/wget（python:slim 默认都没有）。
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request


def main() -> int:
    port = os.environ.get("FUNDANA_PORT", "8091")
    url = "http://127.0.0.1:%s/api/v1/healthz" % port
    try:
        with urllib.request.urlopen(url, timeout=5) as resp:
            body = resp.read().decode("utf-8", "replace")
    except (urllib.error.URLError, OSError) as exc:
        print("unhealthy: %s (%s)" % (url, exc))
        return 1

    try:
        payload = json.loads(body)
    except json.JSONDecodeError:
        print("unhealthy: 响应不是 JSON: %r" % body[:120])
        return 1

    data = payload.get("data") if isinstance(payload, dict) else None
    if not payload.get("ok") or not isinstance(data, dict) or data.get("status") != "ok":
        print("unhealthy: %r" % body[:200])
        return 1

    print("ok: tables=%s code_version=%s" % (data.get("tables"), data.get("code_version")))
    return 0


if __name__ == "__main__":
    sys.exit(main())

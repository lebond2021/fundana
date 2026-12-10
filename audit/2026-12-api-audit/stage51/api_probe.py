"""G2：隔离 API 容器的真实 HTTP 验证（不依赖宿主 python，容器内跑）。"""
import json
import sys
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8091"
PATHS = [
    "/api/v1/healthz",
    "/api/v1/health/daily",
    "/api/v1/publications/current",
    "/api/v1/publications/summary",
    "/api/v1/rankings",
    "/api/v1/universe/coverage",
    "/api/v1/search?q=000003",
    "/api/v1/schema",
]


def get(path):
    url = BASE.rstrip("/") + path
    try:
        with urllib.request.urlopen(url, timeout=30) as r:
            body = r.read()
            return r.status, body
    except Exception as exc:  # noqa: BLE001
        return None, ("%s: %s" % (type(exc).__name__, exc)).encode()


def summarize(path, body):
    try:
        data = json.loads(body)
    except Exception:  # noqa: BLE001
        return {"raw": body[:160].decode("utf-8", "replace")}
    out = {"ok": data.get("ok")}
    d = data.get("data")
    if isinstance(d, dict):
        keys = list(d.keys())[:8]
        out["keys"] = keys
        for k in ("status", "tables", "generation", "publication_id", "nav_as_of",
                  "rows", "total", "board", "count", "coverage_pct"):
            if k in d:
                out[k] = d[k]
    elif isinstance(d, list):
        out["len"] = len(d)
    if data.get("error"):
        out["error"] = data["error"]
    return out


rows = []
for p in PATHS:
    code, body = get(p)
    rows.append({"path": p, "http": code, **summarize(p, body)})
print(json.dumps(rows, ensure_ascii=False, indent=1))

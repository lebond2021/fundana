import json, urllib.request, sys
BASE = "http://127.0.0.1:8092"
def get(path):
    with urllib.request.urlopen(BASE + path, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))
out = {"base": BASE, "checks": {}, "ok": True}
def chk(name, cond, detail):
    out["checks"][name] = {"ok": bool(cond), "detail": detail}
    if not cond:
        out["ok"] = False
try:
    h = get("/api/v1/healthz")
    chk("healthz", h.get("ok") is True, h.get("data"))
except Exception as e:
    chk("healthz", False, repr(e))
try:
    c = get("/api/v1/coverage/status")["data"]
    chk("coverage_status", c.get("generation") == 100 and c.get("nav_as_of") == "2026-12-10"
        and c.get("publication_id", "").startswith("19d13f5a"),
        {k: c.get(k) for k in ("generation","nav_as_of","status","qualified","publication_id","blocked_by","note")})
except Exception as e:
    chk("coverage_status", False, repr(e))
try:
    d = get("/api/v1/meta/datasets")["data"]
    pub = d.get("publication") or {}
    ds = {x["dataset"]: x for x in d.get("datasets", [])}
    chk("datasets", pub.get("nav_as_of") == "2026-12-10" and pub.get("metric_as_of") == "2026-12-10"
        and len(ds) == 10 and ds["metric"]["as_of"] == "2026-12-10",
        {"publication": pub, "n": len(ds), "metric_as_of": ds.get("metric", {}).get("as_of"),
         "coverage_status": ds.get("coverage", {}).get("status")})
except Exception as e:
    chk("datasets", False, repr(e))
try:
    p = get("/api/v1/publications/current")
    data = p.get("data") or {}
    meta = p.get("meta") or {}
    pub_id = (data.get("publication_id") or meta.get("publication_id")
              or (meta.get("coverage") or {}).get("publication_id"))
    chk("publication_current", str(pub_id or "").startswith("19d13f5a"),
        {"publication_id": pub_id, "files": (data.get("files") or {}).get("count") if isinstance(data.get("files"), dict) else None,
         "keys": sorted(list(data.keys()))[:8]})
except Exception as e:
    chk("publication_current", False, repr(e))
try:
    r = get("/api/v1/rankings?board=bond_stable&limit=5")
    rows = r.get("data") or []
    meta = r.get("meta") or {}
    labels = [x.get("buyable_label") for x in rows]
    chk("rankings", meta.get("total") == 33 and meta.get("nav_as_of") == "2026-12-10"
        and len(rows) == 5 and any(l and l != "\u672a\u63d0\u4f9b" for l in labels),
        {"total": meta.get("total"), "nav_as_of": meta.get("nav_as_of"),
         "first": rows[0].get("fcode") if rows else None,
         "buyable_labels": labels})
except Exception as e:
    chk("rankings", False, repr(e))
try:
    f = get("/api/v1/funds/472007")
    data = f.get("data") or {}
    raw_metrics = data.get("metrics")
    m365 = {}
    if isinstance(raw_metrics, dict):
        m365 = raw_metrics.get("365") or raw_metrics.get("365d") or {}
    elif isinstance(raw_metrics, list):
        for row in raw_metrics:
            if str(row.get("period_days") or row.get("window") or "") in ("365", "365d"):
                m365 = row
                break
    fund = data.get("fund") or {}
    annual = m365.get("annual_dec", m365.get("annual"))
    # annual_dec 是小数（0.0291），不是百分数；生产同一只基金为 +2.91%
    chk("fund_detail", fund.get("fcode") == "472007" and annual is not None
        and abs(float(annual) * 100 - 2.91) < 0.05,
        {"name": fund.get("name"), "annual_dec": annual,
         "mdd_dec": m365.get("mdd_dec", m365.get("mdd")),
         "buyable": (data.get("buyable") or {}).get("buyable_state"),
         "metrics_type": type(raw_metrics).__name__})
except Exception as e:
    chk("fund_detail", False, repr(e))
print(json.dumps(out, ensure_ascii=False, indent=1))

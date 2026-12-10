
"""Stage 6.2 §七.1：DJ-03 分页实测 + 五只增量份额逐只核验（只读真实请求）。"""
import hashlib
import io
import json
import os
import sys
import time

import requests

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..")))
from fundana.source6.dj import fetch_paged, merge_dj_items  # noqa: E402

BASE = "https://danjuanapp.com/djapi/fund/nav/history/%s?page=%d&size=%d"
CODES = ["028480", "028481", "029576", "029577", "213907"]
AS_OF = "2026-12-08"
OUT = os.path.dirname(os.path.abspath(__file__))
EVID = os.path.join(OUT, "dj_pagination_evidence")
os.makedirs(EVID, exist_ok=True)

S = requests.Session()
S.headers.update({"User-Agent": "Mozilla/5.0 stage6-audit", "Accept": "application/json"})


def fetch_page(code, page, size):
    url = BASE % (code, page, size)
    t0 = time.time()
    r = S.get(url, timeout=20)
    body = r.content
    tag = "%s_p%d_s%d" % (code, page, size)
    with open(os.path.join(EVID, tag + ".json"), "wb") as fh:
        fh.write(body)
    meta = {"code": code, "page": page, "size": size, "status": r.status_code,
            "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest(),
            "ms": int((time.time() - t0) * 1000)}
    time.sleep(0.8)
    if r.status_code != 200:
        raise RuntimeError("HTTP %s" % r.status_code)
    data = r.json().get("data") or {}
    items = data.get("items") or []
    meta["rows"] = len(items)
    meta["total_items"] = data.get("total_items")
    meta["first"] = items[0].get("date") if items else None
    meta["last"] = items[-1].get("date") if items else None
    meta["page_meta"] = meta.pop("rows")
    CALLS.append(meta)
    return {"items": items, "total_items": data.get("total_items"), "raw": body}


CALLS = []
out = {"as_of": AS_OF, "endpoint": BASE, "codes": {}, "calls": CALLS}


def value_on(items, date):
    for it in items:
        if str(it.get("date")) == date:
            return {"nav": it.get("nav"), "value": it.get("value"),
                    "percentage": it.get("percentage")}
    return None


for code in CODES:
    rec = {}
    # A) 单页 size=1000
    got = fetch_page(code, 1, 1000)
    one = got["items"]
    rec["single_page"] = {"rows": len(one), "total_items": got["total_items"],
                          "first": one[-1].get("date") if one else None,
                          "last": one[0].get("date") if one else None,
                          "value_on_as_of": value_on(one, AS_OF)}
    # B) 分页 size=100（对 213907 强制多页）
    items, meta = fetch_paged(lambda c, p, s: fetch_page(c, p, s), code,
                              page_size=100, max_pages=12)
    rec["paged"] = meta.as_dict()
    rec["paged_rows"] = len(items)
    rec["paged_first"] = items[0]["date"] if items else None
    rec["paged_last"] = items[-1]["date"] if items else None
    rec["paged_value_on_as_of"] = value_on(items, AS_OF)
    # C) 单页 vs 分页 合并结果是否等价
    a = {str(i.get("date")): str(i.get("nav")) for i in one}
    b = {str(i.get("date")): str(i.get("nav")) for i in items}
    rec["equal_single_vs_paged"] = a == b
    rec["only_in_single"] = sorted(set(a) - set(b))[:5]
    rec["only_in_paged"] = sorted(set(b) - set(a))[:5]
    # D) 值分布：全是 1.0 → 认购期/占位，不能当正式净值
    vals = [str(i.get("nav")) for i in items]
    rec["distinct_values"] = len(set(vals))
    rec["all_one"] = bool(vals) and set(vals) == {"1.0"}
    rec["sample_values"] = vals[:3]
    # E) 越界页行为（total_items 只在合法页可信）
    over = fetch_page(code, 99, 100)
    rec["page_99"] = {"rows": len(over["items"]), "total_items": over["total_items"]}
    out["codes"][code] = rec

with io.open(os.path.join(OUT, "dj_pagination_result.json"), "w", encoding="utf-8") as fh:
    json.dump(out, fh, ensure_ascii=False, indent=1)
print(json.dumps({c: {"single": r["single_page"], "paged": r["paged"],
                      "equal": r["equal_single_vs_paged"], "all_one": r["all_one"],
                      "distinct_values": r["distinct_values"],
                      "page_99": r["page_99"]} for c, r in out["codes"].items()},
                 ensure_ascii=False, indent=1))

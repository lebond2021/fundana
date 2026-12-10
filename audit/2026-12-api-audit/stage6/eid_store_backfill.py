
"""把已采集的 EID 证据文件落进影子库 eid_evidence（只追加，不再发请求）。

关键：EID 有两种"没数值"的情形，必须分开记——
  date_only  官方披露了 valuationDate，但没给 shareNetValue（只能做日期证据）
  no_record  窗口内一条记录都没有（**不等于已证明未披露**，只说明该窗口查不到）
旧版把两者都记成 no_record，会让"官方没给值"看起来像"官方没披露"。
"""
import hashlib
import io
import json
import os
import sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))
from fundana.source6.parsers6 import parse_eid_page  # noqa: E402
from fundana.source6.store import ShadowStore  # noqa: E402

DB = os.path.join(HERE, "shadow62.db")
store = ShadowStore(DB)

res = json.load(io.open(os.path.join(HERE, "eid_arbiter_result.json"), encoding="utf-8"))
w0, w1 = res["window"]

jobs = []
for fn in sorted(os.listdir(os.path.join(HERE, "eid_evidence"))):
    if fn.endswith(".html"):
        jobs.append((fn[:-5], w0, w1, os.path.join(HERE, "eid_evidence", fn),
                     "2026-12-09T10:25:00+08:00"))
shift_dir = os.path.join(HERE, "eid_evidence_shift")
if os.path.isdir(shift_dir):
    for fn in sorted(os.listdir(shift_dir)):
        if not fn.endswith(".html"):
            continue
        parts = fn[:-5].split("_")
        code, d = parts[0], parts[1]
        dt = date.fromisoformat(d)
        jobs.append((code, (dt - timedelta(days=10)).isoformat(),
                     (dt + timedelta(days=10)).isoformat(),
                     os.path.join(shift_dir, fn), "2026-12-09T11:05:00+08:00"))


def scan(body):
    """返回 (date_rows, value_rows, values)。只认 valuationDate 非空的行。"""
    try:
        d = json.loads(body.decode("utf-8", "ignore"))
    except ValueError:
        return 0, 0, []
    date_rows, values = 0, []
    for r in d.get("aaData") or []:
        if not isinstance(r, dict):
            continue
        vd = str(r.get("valuationDate") or "").strip()
        if not vd:
            continue
        date_rows += 1
        snv = str(r.get("shareNetValue") or "").strip()
        if snv and float(snv) > 0:
            values.append({"nav_date": vd, "unit_nav": float(snv),
                           "acc_nav": (float(r["totalNetValue"])
                                       if str(r.get("totalNetValue") or "").strip() else None)})
    return date_rows, len(values), values


counts = {"value": 0, "date_only": 0, "no_record": 0}
new = 0
for code, ws, we, path, observed in jobs:
    body = open(path, "rb").read()
    sha = hashlib.sha256(body).hexdigest()
    date_rows, value_rows, values = scan(body)
    if value_rows:
        channel = "value"
    elif date_rows:
        channel = "date_only"
    else:
        channel = "no_record"
    counts[channel] += 1
    if store.put_eid(code=code, window_start=ws, window_end=we, observed_at=observed,
                     raw_sha256=sha, rows=values, channel=channel,
                     has_value=bool(value_rows), parser_version="stage6-1",
                     note="%s|date_rows=%d|value_rows=%d" % (os.path.basename(path),
                                                            date_rows, value_rows)):
        new += 1

print(json.dumps({"evidence_files": len(jobs), "inserted": new, "channels": counts},
                 ensure_ascii=False, indent=1))
print(json.dumps(store.stats()["eid"], ensure_ascii=False))
store.close()

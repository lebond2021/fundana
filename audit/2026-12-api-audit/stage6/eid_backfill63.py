"""把三批已采集的 EID 证据（54 + 20 + 199）落进 shadow63.db（只追加，不发请求）。

Stage 6.4 §15.3 核查发现 shadow63.db 的 eid_evidence 是 0 行：前几轮的 200 抽样
结果只留在 JSON/HTML 里，没进不可变证据表。这里补落库，并核对 evidence_id 是否
会被不同批次/重试撞掉（evidence_id = sha256(code|window|observed_at)）。
"""
import hashlib, io, json, os, sys
from datetime import date, timedelta

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, "..", "..", "..")))
from fundana.source6.store import ShadowStore  # noqa: E402

DB = os.path.join(HERE, "shadow63.db")
store = ShadowStore(DB)

def scan(body):
    try:
        d = json.loads(body.decode("utf-8", "ignore"))
    except ValueError:
        return 0, []
    date_rows, values = 0, []
    for r in d.get("aaData") or []:
        if not isinstance(r, dict):
            continue
        vd = str(r.get("valuationDate") or "").strip()
        if not vd:
            continue
        date_rows += 1
        snv = str(r.get("shareNetValue") or "").strip()
        try:
            v = float(snv)
        except ValueError:
            v = 0.0
        if v > 0:
            values.append({"nav_date": vd, "unit_nav": v,
                           "acc_nav": (float(r["totalNetValue"])
                                       if str(r.get("totalNetValue") or "").strip() else None)})
    return date_rows, values

jobs = []
res = json.load(io.open(os.path.join(HERE, "eid_arbiter_result.json"), encoding="utf-8"))
w0, w1 = res["window"]
for fn in sorted(os.listdir(os.path.join(HERE, "eid_evidence"))):
    if fn.endswith(".html"):
        jobs.append(("arbiter", fn[:-5], w0, w1, os.path.join(HERE, "eid_evidence", fn),
                     "2026-12-09T10:25:00+08:00"))
for fn in sorted(os.listdir(os.path.join(HERE, "eid_evidence_shift"))):
    if fn.endswith(".html"):
        code, d = fn[:-5].split("_")[0], fn[:-5].split("_")[1]
        dt = date.fromisoformat(d)
        jobs.append(("shift", code, (dt - timedelta(days=10)).isoformat(),
                     (dt + timedelta(days=10)).isoformat(),
                     os.path.join(HERE, "eid_evidence_shift", fn),
                     "2026-12-09T11:05:00+08:00"))
sample = json.load(io.open(os.path.join(HERE, "eid_independent_sample_result.json"),
                           encoding="utf-8"))
s0, s1 = sample["window"][0], sample["window"][-1]
for fn in sorted(os.listdir(os.path.join(HERE, "eid_evidence200"))):
    if fn.endswith(".html"):
        jobs.append(("sample200", fn[:-5], s0, s1,
                     os.path.join(HERE, "eid_evidence200", fn),
                     "2026-12-09T11:05:00+08:00"))

seen, collisions, counts, new = {}, [], {"value": 0, "date_only": 0, "no_record": 0}, 0
for batch, code, ws, we, path, observed in jobs:
    body = open(path, "rb").read()
    sha = hashlib.sha256(body).hexdigest()
    date_rows, values = scan(body)
    channel = "value" if values else ("date_only" if date_rows else "no_record")
    counts[channel] += 1
    eid = hashlib.sha256(("%s|%s|%s|%s" % (code, ws, we, observed)).encode()).hexdigest()
    if eid in seen and seen[eid] != (code, batch):
        collisions.append({"evidence_id": eid[:12], "a": seen[eid], "b": (code, batch)})
    seen[eid] = (code, batch)
    if store.put_eid(code=code, window_start=ws, window_end=we, observed_at=observed,
                     raw_sha256=sha, rows=values, channel=channel,
                     has_value=bool(values), parser_version="stage6-2",
                     note="%s|%s|date_rows=%d|value_rows=%d"
                          % (batch, os.path.basename(path), date_rows, len(values))):
        new += 1

out = {"evidence_files": len(jobs), "unique_evidence_ids": len(seen),
       "inserted": new, "channels": counts, "id_collisions": collisions,
       "by_batch": {b: sum(1 for j in jobs if j[0] == b) for b in ("arbiter", "shift", "sample200")}}
print(json.dumps(out, ensure_ascii=False, indent=1))
print(json.dumps(store.stats().get("eid"), ensure_ascii=False))
store.close()

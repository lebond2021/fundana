#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读核对：第二轮请求次数口径。不写任何原始 json/md。
用法： fund/.venv/Scripts/python.exe audit/2026-12-api-audit/drafts/reqcount_reconcile.py
"""
import collections
import json
import os
import sys

sys.stdout.reconfigure(encoding="utf-8")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
os.chdir(ROOT)


def load(name):
    with open(name, encoding="utf-8") as fh:
        return [json.loads(l) for l in fh if l.strip()]


p1 = load("pcap.jsonl")
p2 = load("pcap_r2.jsonl")
v2 = json.load(open("api_test_results_v2.json", encoding="utf-8"))
units = v2["units"]

c1 = collections.Counter(r["endpoint_id"] for r in p1)
c2 = collections.Counter(r["endpoint_id"] for r in p2)
req = {u["id"]: u["requests_r2"] for u in units}
cited = {"TX-05": 24, "EID-01": 30, "EM-03": 46}

print("pcap.jsonl   rows=%d eids=%d uniq_url=%d uniq_tag=%d dup_rows=%d" % (
    len(p1), len(set(r["endpoint_id"] for r in p1)),
    len(set(r["request_url"] for r in p1)),
    len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p1)),
    len(p1) - len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p1))))
print("pcap_r2.jsonl rows=%d eids=%s uniq_url=%d uniq_tag=%d dup_rows=%d" % (
    len(p2), sorted(set(r["endpoint_id"] for r in p2)),
    len(set(r["request_url"] for r in p2)),
    len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p2)),
    len(p2) - len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p2))))
print("round field: pcap.jsonl=%s pcap_r2.jsonl=%s" % (
    "absent" if "round" not in p1[0] else "present",
    sorted(set(r.get("round") for r in p2))))
print("ts: p1 %s..%s | p2 %s..%s" % (p1[0]["ts_cn"], p1[-1]["ts_cn"], p2[0]["ts_cn"], p2[-1]["ts_cn"]))
print()
print("%-8s %10s %12s %8s" % ("unit", "pcap(r1+r2)", "requests_r2", "cited"))
for u in units:
    eid = u["id"]
    print("%-8s %5d+%-4d %12d %8s" % (eid, c1[eid], c2[eid], req[eid], cited.get(eid, "-")))
print("%-8s %5d+%-4d %12d %8d" % ("TOTAL", sum(c1.values()), sum(c2.values()), sum(req.values()), sum(cited.values())))
print()
print("check: sum(requests_r2)=%d ; pcap2 uniq=%d ; gap=%d (EM-02b)" % (
    sum(req.values()),
    len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p2)),
    sum(req.values()) - len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p2))))
print("check: pcap2 rows - uniq = %d retries" % (len(p2) - len(set((r["endpoint_id"], r["tag"], r["sample"]) for r in p2))))
print("check: 103 - sum(requests_r2) = %d ; 87 + 16 = %d" % (103 - sum(req.values()), 87 + 16))

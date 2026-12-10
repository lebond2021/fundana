import json, pathlib, collections
seen = collections.OrderedDict()
for line in pathlib.Path("audit/2026-12-api-audit/pcap.jsonl").read_text(encoding="utf-8").splitlines():
    if not line.strip(): continue
    r = json.loads(line)
    eid = r.get("endpoint_id")
    url = r.get("request_url") or ""
    if eid and eid not in seen:
        seen[eid] = (url, r.get("http_status"), r.get("bytes"))
out = ["%s | %s | http=%s bytes=%s" % (k, v[0][:140], v[1], v[2]) for k, v in seen.items()]
pathlib.Path("audit/2026-12-api-audit/drafts/v1_urls.txt").write_text("\n".join(out), encoding="utf-8")
print("ok", len(out))

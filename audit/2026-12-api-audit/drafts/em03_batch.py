import json, glob, os, urllib.parse
base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
for line in open(os.path.join(base, "pcap_r2.jsonl"), encoding="utf-8"):
    d = json.loads(line)
    if d.get("endpoint_id") != "EM-03": continue
    q = urllib.parse.parse_qs(urllib.parse.urlparse(d["request_url"]).query)
    codes = q.get("FCODES", [""])[0].split(",")
    # find body file by tag/sample
    pat = os.path.join(base, "evidence2", "EM-03", "%s_%s_*.body" % (d["tag"], d["sample"]))
    fs = sorted(glob.glob(pat))
    n_rows = None
    if fs:
        try:
            doc = json.load(open(fs[-1], encoding="utf-8"))
            data = doc.get("data") if isinstance(doc, dict) else None
            n_rows = len(data) if isinstance(data, list) else (len(doc.get("Datas") or []) if isinstance(doc, dict) else None)
        except Exception as e:
            n_rows = "parse_fail:%s" % e
    print("%-12s sent=%3d rows=%s url_len=%d" % (d["tag"], len(codes), n_rows, len(d["request_url"])))

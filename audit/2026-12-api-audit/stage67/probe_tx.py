import json, urllib.request
codes = ["003450","005817","006045","006750","006754","007516","014383","014823","014824","019526",
         "020926","007488","007489","000078","000079","005410","008721","015255","024945","024946",
         "006412","008628","016759","016760","003163","005842","005425","008226","016212","016213",
         "007224","007225","004630","006754","008721","015255","019526","024945","024946","006045"]
codes = list(dict.fromkeys(codes))
url = "https://qt.gtimg.cn/?q=" + ",".join("jj"+c for c in codes)
req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0", "Referer": "https://gu.qq.com/"})
raw = urllib.request.urlopen(req, timeout=15).read()
text = raw.decode("gbk", "ignore")
out = {}
hit = 0
for line in text.split(";"):
    line = line.strip()
    if not line.startswith("v_jj"):
        continue
    code = line[4:10]
    body = line.split('="', 1)[1].rstrip('"')
    parts = body.split("~")
    date = parts[8] if len(parts) > 8 else ""
    nav = parts[5] if len(parts) > 5 else ""
    out[code] = {"date": date, "nav": nav}
    if date == "2026-12-09":
        hit += 1
print(json.dumps({"requested": len(codes), "rows": len(out), "with_1209": hit,
                  "dates": sorted({v["date"] for v in out.values()}),
                  "sample": dict(list(out.items())[:5])}, ensure_ascii=False))

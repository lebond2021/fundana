# -*- coding: utf-8 -*-
"""从 raw_object 解压原文，定位供应商原始行（只读）。"""
import gzip, json, re, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row

def raw(sha):
    r = conn.execute("SELECT bytes_gz, url, fetched_at FROM raw_object WHERE sha256=?", (sha,)).fetchone()
    if not r: return None, None, None
    return gzip.decompress(r[0]).decode('utf-8', 'ignore'), r[1], r[2]

TARGETS = [
    ("000402", "ddd7ce931e534cafeaa6a9cb794250b47eadf31b1a3928c554300611ff6f5f87"),
    ("021220", "ddd7ce931e534cafeaa6a9cb794250b47eadf31b1a3928c554300611ff6f5f87"),
    ("021808", "f35559a76f73475382662add67f225b12b985ca04033d9e62793e61b3b02d7de"),
    ("020083", "b3d1b958e1cd319c1048734d6764a7ed4cc67397aa2c47f4c633dc7ad77ed9f1"),
]
out = []
for code, sha in TARGETS:
    text, url, fetched = raw(sha)
    rec = {"code": code, "sha256": sha, "url": url, "fetched_at": fetched}
    if text is None:
        rec["error"] = "raw_missing"; out.append(rec); continue
    if "reData" in text[:2000]:
        i = text.find('"%s"' % code)
        if i < 0:
            i = text.find("'%s'" % code)
        rec["raw_fragment"] = text[max(0, i-60):i+260] if i >= 0 else None
        rec["kind"] = "bulk_reData"
    else:
        # pzd: 取 Data_netWorthTrend 尾部
        m = re.search(r"Data_netWorthTrend\s*=\s*(\[.*?\]);", text, re.S)
        rec["kind"] = "pzd_js"
        if m:
            try:
                arr = json.loads(m.group(1))
                rec["net_worth_tail"] = arr[-3:]
            except Exception as e:
                rec["parse_error"] = str(e)
                rec["tail_fragment"] = m.group(1)[-400:]
    out.append(rec)
print(json.dumps(out, ensure_ascii=False, indent=1)[:6000])
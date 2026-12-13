"""F-103 探针 10：24 只 raw 证据实物 + jbgk 页面字段（只读）。"""
import sqlite3, json, os, gzip, re
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
codes = ['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748',
         '031759','031770','031780','031819','031820','031846','031887','031928','031940','031952',
         '031972','031992','032168','032212']
ROOT = "/app/var/raw/sha256"
def path_of(sha): return os.path.join(ROOT, sha[:2], sha + ".gz")

def field(raw, pat):
    m = re.search(pat, raw)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None

out = {}
for c in codes:
    rows = [dict(r) for r in cur.execute(
        "SELECT sha256,url,fetched_at FROM raw_object WHERE url LIKE ? ORDER BY fetched_at",
        ("%" + c + "%",)).fetchall()]
    item = {"objects": [], "jbgk": None, "pingzhong": None}
    for r in rows:
        p = path_of(r["sha256"])
        ok = os.path.exists(p)
        item["objects"].append({"url": r["url"], "sha256": r["sha256"], "on_disk": ok,
                                "bytes_gz": os.path.getsize(p) if ok else None,
                                "fetched_at": r["fetched_at"]})
        if ok and "jbgk" in r["url"]:
            raw = gzip.open(p, "rb").read().decode("utf-8", "ignore")
            item["jbgk"] = {
                "成立日期": field(raw, r"成立日期：<span>([^<]*)</span>"),
                "基金经理": field(raw, r"基金经理：&nbsp;*([^<\r\n]*)"),
                "净资产规模": field(raw, r"净资产规模：<span>([^<]*)</span>"),
                "基金经理人": field(raw, r"基金经理人</th><td>([^<]*)</td>"),
                "管理费率": field(raw, r"管理费率</th><td>([^<]*)</td>"),
                "html_sha256": r["sha256"],
            }
        if ok and "pingzhongdata" in r["url"]:
            raw = gzip.open(p, "rb").read().decode("utf-8", "ignore")
            item["pingzhong"] = {"bytes": len(raw),
                                 "has_netWorthTrend": "netWorthTrend" in raw,
                                 "empty_series": "Data_netWorthTrend = []" in raw.replace(" ", "")}
    out[c] = item
print(json.dumps(out, ensure_ascii=False, indent=1))

"""F-103 探针 8b：raw 实物核对 + jbgk HTML 关键字段抽取（只读）。"""
import sqlite3, json, os, gzip, re
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
codes = ['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748',
         '031759','031770','031780','031819','031820','031846','031887','031928','031940','031952',
         '031972','031992','032168','032212']
ROOT = "/app/var/raw/sha256"
def path_of(sha):
    return os.path.join(ROOT, sha[:2], sha + ".gz")

def strip_tags(h):
    h = re.sub(r"(?is)<(script|style).*?</\\1>", " ", h)
    return re.sub(r"\\s+", " ", re.sub(r"<[^>]+>", " ", h))

out = {}
for c in codes:
    rows = [dict(r) for r in cur.execute(
        "SELECT sha256,url,fetched_at,content_type FROM raw_object WHERE url LIKE ? ORDER BY fetched_at",
        ("%" + c + "%",)).fetchall()]
    item = {"objects": [], "jbgk_fields": None}
    for r in rows:
        p = path_of(r["sha256"])
        ok = os.path.exists(p)
        item["objects"].append({"url": r["url"], "sha256": r["sha256"], "on_disk": ok,
                                "size": os.path.getsize(p) if ok else None,
                                "fetched_at": r["fetched_at"]})
        if ok and "jbgk" in r["url"]:
            raw = gzip.open(p, "rb").read().decode("utf-8", "ignore")
            txt = strip_tags(raw)
            def grab(label):
                m = re.search(label + r"\\s*[:：]?\\s*([^ ]{0,40})", txt)
                return m.group(1)[:40] if m else None
            item["jbgk_fields"] = {
                "成立日期": grab("成立日期"),
                "基金经理": grab("基金经理"),
                "资产规模": grab("资产规模"),
                "管理费率": grab("管理费率"),
                "html_sha256": r["sha256"],
            }
    out[c] = item
print(json.dumps(out, ensure_ascii=False, indent=1))

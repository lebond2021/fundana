"""F-103 探针 7：raw 证据实物核对 + 24 只逐只证据清单（只读）。"""
import sqlite3, json, os
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
codes = ['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748',
         '031759','031770','031780','031819','031820','031846','031887','031928','031940','031952',
         '031972','031992','032168','032212']
raw_root = "/app/var/raw/sha256"
print("raw_root exists:", os.path.isdir(raw_root))
def path_of(sha):
    return os.path.join(raw_root, sha[:2], sha[2:4], sha)
out = {}
for c in codes:
    rows = [dict(r) for r in cur.execute(
        "SELECT sha256,url,http_status,fetched_at,content_type FROM raw_object WHERE url LIKE ? ORDER BY fetched_at",
        ("%" + c + "%",)).fetchall()]
    for r in rows:
        r["on_disk"] = os.path.exists(path_of(r["sha256"]))
        r["size"] = os.path.getsize(path_of(r["sha256"])) if r["on_disk"] else None
    out[c] = rows
print(json.dumps(out, ensure_ascii=False, indent=1))
print("\n== 全局：raw 目录中是否存在公告类 URL ==")
print(cur.execute("SELECT COUNT(*) FROM raw_object WHERE url LIKE '%announce%' OR url LIKE '%notice%' OR url LIKE '%gonggao%' OR url LIKE '%disclose%'").fetchone()[0])
print(json.dumps([dict(r) for r in cur.execute("SELECT url,COUNT(*) n FROM raw_object WHERE url LIKE '%eid.csrc%' GROUP BY url").fetchall()], ensure_ascii=False))

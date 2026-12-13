"""F-103 探针 8：raw 实物核对（正确路径 <sha[:2]>/<sha>.gz）+ 24 只证据清单（只读）。"""
import sqlite3, json, os
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
codes = ['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748',
         '031759','031770','031780','031819','031820','031846','031887','031928','031940','031952',
         '031972','031992','032168','032212']
ROOT = "/app/var/raw/sha256"
def path_of(sha):
    return os.path.join(ROOT, sha[:2], sha + ".gz")
print("files on disk:", sum(len(f) for _,_,f in os.walk(ROOT)))
print("raw_object rows:", cur.execute("SELECT COUNT(*) FROM raw_object").fetchone()[0])
out = {}
missing = 0
for c in codes:
    rows = [dict(r) for r in cur.execute(
        "SELECT sha256,url,http_status,fetched_at,content_type,bytes_gz FROM raw_object WHERE url LIKE ? ORDER BY fetched_at",
        ("%" + c + "%",)).fetchall()]
    for r in rows:
        p = path_of(r["sha256"])
        r["on_disk"] = os.path.exists(p)
        r["size"] = os.path.getsize(p) if r["on_disk"] else None
        if not r["on_disk"]:
            missing += 1
    out[c] = rows
print("missing on disk:", missing, "of", sum(len(v) for v in out.values()))
summary = {c: [{"url": r["url"], "sha256": r["sha256"], "on_disk": r["on_disk"], "bytes_gz": r["bytes_gz"]} for r in v] for c, v in out.items()}
print(json.dumps(summary, ensure_ascii=False, indent=1))

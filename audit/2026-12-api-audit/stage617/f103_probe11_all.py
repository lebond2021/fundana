"""F-103 探针 11：275 只（251+24）raw 证据与 jbgk 字段（只读）。"""
import sqlite3, json, os, gzip, re
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
# 275 只 = 池内 no_series 322 中的 251 + 未来成立 24；用与主探针相同的 SQL 复算
noseries = [r[0] for r in cur.execute(
    "SELECT f.fcode FROM fund f WHERE NOT EXISTS (SELECT 1 FROM fund_nav_daily n WHERE n.fcode=f.fcode)").fetchall()]
future = [r[0] for r in cur.execute("SELECT fcode FROM fund WHERE estab_date > '2026-12-11'").fetchall()]
targets = set(noseries) | set(future)
ROOT = "/app/var/raw/sha256"
def path_of(sha): return os.path.join(ROOT, sha[:2], sha + ".gz")
def field(raw, pat):
    m = re.search(pat, raw)
    return re.sub(r"\s+", " ", m.group(1)).strip() if m else None

# 只处理 275 只：从主取证 JSON 的 fcode 集合读取（避免重复实现口径）

out = {}
for c in sorted(targets):
    rows = [dict(r) for r in cur.execute(
        "SELECT sha256,url,fetched_at FROM raw_object WHERE url LIKE ? ORDER BY fetched_at",
        ("%" + c + "%",)).fetchall()]
    item = {"n_objects": len(rows), "jbgk": None, "jbgk_on_disk": None,
            "pingzhong_on_disk": None, "any_announcement_url": False}
    for r in rows:
        u = r["url"]
        if ("announce" in u) or ("notice" in u) or ("gonggao" in u) or ("eid.csrc" in u):
            item["any_announcement_url"] = True
        p = path_of(r["sha256"])
        ok = os.path.exists(p)
        if ok and "jbgk" in u:
            item["jbgk_on_disk"] = True
            raw = gzip.open(p, "rb").read().decode("utf-8", "ignore")
            item["jbgk"] = {
                "成立日期": field(raw, r"成立日期：<span>([^<]*)</span>"),
                "基金经理": field(raw, r"基金经理：&nbsp;*([^<\r\n]*)"),
                "净资产规模": field(raw, r"净资产规模：<span>([^<]*)</span>"),
                "html_sha256": r["sha256"],
            }
        if ok and "pingzhongdata" in u:
            item["pingzhong_on_disk"] = True
    out[c] = item
print(json.dumps(out, ensure_ascii=False))

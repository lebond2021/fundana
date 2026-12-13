"""F-103 探针 3：raw 证据与生命周期表探查（只读）。"""
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql,*p): return [dict(r) for r in cur.execute(sql,p).fetchall()]

print("== raw_object url host 分布 ==")
for r in q("SELECT substr(url,1,instr(substr(url,9),'/')+8) host, COUNT(*) n FROM raw_object GROUP BY host ORDER BY n DESC LIMIT 20"):
    print(r)

print("\n== raw_object 中与 031128 相关的 url ==")
for r in q("SELECT sha256,url,http_status,fetched_at,origin,content_type FROM raw_object WHERE url LIKE '%031128%' LIMIT 10"):
    print(r)

print("\n== src_jbgk_profile for 031128 ==")
print(json.dumps(q("SELECT code,business_date,observed_at,estab_date,raw_sha256,asset_scale,share_scale FROM src_jbgk_profile WHERE code='031128' ORDER BY business_date DESC LIMIT 3"), ensure_ascii=False))

print("\n== fund_lifecycle 样本 ==")
print(json.dumps(q("SELECT * FROM fund_lifecycle LIMIT 3"), ensure_ascii=False, default=str)[:1200])
print("fund_lifecycle source 分布:", q("SELECT source,status,COUNT(*) n FROM fund_lifecycle GROUP BY source,status ORDER BY n DESC LIMIT 12"))

print("\n== fund_lifecycle_state 样本 ==")
print(json.dumps(q("SELECT * FROM fund_lifecycle_state WHERE fcode IN ('031128','031819')"), ensure_ascii=False, default=str)[:1500])

print("\n== 是否有 announcement 类来源 ==")
for r in q("SELECT DISTINCT origin FROM raw_object ORDER BY 1"):
    print("origin:", r)
print(q("SELECT COUNT(*) n FROM raw_object WHERE url LIKE '%announce%' OR url LIKE '%notice%' OR url LIKE '%gonggao%'"))

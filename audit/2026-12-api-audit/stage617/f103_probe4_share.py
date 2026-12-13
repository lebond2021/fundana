"""F-103 探针 4：份额/档案表与公告类证据（只读）。"""
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
def q(sql,*p): return [dict(r) for r in cur.execute(sql,p).fetchall()]

for t in ("fund_share_class","fund_profile","fund_family","raw_refetch_log"):
    print("==", t, [r[1] for r in cur.execute("PRAGMA table_info(%s)"%t)], "rows=", cur.execute("SELECT COUNT(*) FROM %s"%t).fetchone()[0])

print("\n== fund_share_class 样本 ==")
print(json.dumps(q("SELECT * FROM fund_share_class LIMIT 3"), ensure_ascii=False, default=str)[:900])
print("\n== 031128 在 fund_share_class ==")
print(json.dumps(q("SELECT * FROM fund_share_class WHERE fcode='031128'"), ensure_ascii=False, default=str)[:900])

print("\n== fund_profile 列与样本 ==")
print(json.dumps(q("SELECT * FROM fund_profile LIMIT 2"), ensure_ascii=False, default=str)[:900])

print("\n== eid.csrc.gov.cn raw_object ==")
print(json.dumps(q("SELECT sha256,url,http_status,fetched_at FROM raw_object WHERE url LIKE '%eid.csrc%' LIMIT 8"), ensure_ascii=False, default=str))

print("\n== 24 只未来成立日是否有 fund_lifecycle / eid 证据 ==")
codes = ['031128','031215','031234','031238','031279','031391','031402','031407','031449','031748','031759','031770','031780','031819','031820','031846','031887','031928','031940','031952','031972','031992','032168','032212']
ph = ",".join("?"*len(codes))
print("fund_lifecycle hits:", q("SELECT fcode,status,source FROM fund_lifecycle WHERE fcode IN (%s)"%ph, *codes))
print("raw_object eid hits:", q("SELECT url FROM raw_object WHERE url LIKE '%eid.csrc%' AND (%s)"%(" OR ".join("url LIKE '%%%s%%'"%c for c in codes))))
print("fund rows:", json.dumps(q("SELECT fcode,name,estab_date,estab_source,estab_verified_at,fund_status,first_seen_date,identity_status,quarantine_reason FROM fund WHERE fcode IN (%s)"%ph, *codes), ensure_ascii=False)[:2600])

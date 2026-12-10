import sqlite3, json
c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); c.row_factory=sqlite3.Row
q=lambda s,*a:[dict(x) for x in c.execute(s,*a)]
out={}
out['family']=q("SELECT COUNT(*) families, SUM(member_count) members FROM fund_family")[0]
out['share']=q("SELECT COUNT(*) rows, COUNT(DISTINCT family_id) fams, SUM(CASE WHEN is_primary=1 THEN 1 ELSE 0 END) prim FROM fund_share_class")[0]
out['orphan_family']=q("SELECT COUNT(*) c FROM fund_family f WHERE NOT EXISTS(SELECT 1 FROM fund_share_class s WHERE s.family_id=f.family_id)")[0]
out['missing_family']=q("SELECT COUNT(*) c FROM fund_share_class s WHERE NOT EXISTS(SELECT 1 FROM fund_family f WHERE f.family_id=s.family_id)")[0]
out['mismatch']=q("SELECT COUNT(*) c FROM fund_family f WHERE f.member_count <> (SELECT COUNT(*) FROM fund_share_class s WHERE s.family_id=f.family_id)")[0]
print(json.dumps(out, ensure_ascii=False))
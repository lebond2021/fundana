import sqlite3, json
con = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
con.row_factory = sqlite3.Row
cur = con.cursor()
print('== share_class distribution for A ==')
for r in cur.execute("""SELECT s.class_letter, s.is_primary, COUNT(*) n FROM fund f LEFT JOIN fund_share_class s ON s.fcode=f.fcode
 WHERE f.first_seen_date='2026-12-08' GROUP BY 1,2 ORDER BY n DESC"""):
    print(dict(r))
print('\n== base name exists (strip trailing T) ==')
q = """SELECT COUNT(*) FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'
 AND EXISTS (SELECT 1 FROM fund g WHERE g.fcode<>f.fcode AND g.name = substr(f.name,1,length(f.name)-1))"""
print('exact base-name match:', cur.execute(q).fetchone()[0])
q2 = """SELECT COUNT(*) FROM fund f WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'
 AND EXISTS (SELECT 1 FROM fund g WHERE g.fcode<>f.fcode AND (g.name LIKE substr(f.name,1,length(f.name)-1)||'%'))"""
print('prefix match (any share):', cur.execute(q2).fetchone()[0])
print('\n== family linkage for A_T ==')
for r in cur.execute("""SELECT CASE WHEN s.family_id IS NULL THEN 'no_family' ELSE 'family' END k, COUNT(*) n,
 COUNT(DISTINCT s.family_id) fams FROM fund f LEFT JOIN fund_share_class s ON s.fcode=f.fcode
 WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' GROUP BY k"""):
    print(dict(r))
print('\n== family member counts for A_T families ==')
for r in cur.execute("""SELECT fam.member_count, COUNT(*) n FROM fund f JOIN fund_share_class s ON s.fcode=f.fcode
 JOIN fund_family fam ON fam.family_id=s.family_id WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T'
 GROUP BY fam.member_count ORDER BY n DESC LIMIT 10"""):
    print(dict(r))
print('\n== 20 T samples with base/family evidence ==')
rows = cur.execute("""SELECT f.fcode, f.name, f.type_text, f.estab_date, f.fund_status,
 (SELECT COUNT(*) FROM fund_nav_daily d WHERE d.fcode=f.fcode) navn,
 (SELECT MIN(nav_date) FROM fund_nav_daily d WHERE d.fcode=f.fcode) fnav,
 (SELECT MAX(nav_date) FROM fund_nav_daily d WHERE d.fcode=f.fcode) lnav,
 s.class_letter, s.is_primary, s.family_id,
 (SELECT canonical_name FROM fund_family fm WHERE fm.family_id=s.family_id) fam_name,
 (SELECT member_count FROM fund_family fm WHERE fm.family_id=s.family_id) fam_n,
 (SELECT COUNT(*) FROM fund g WHERE g.fcode<>f.fcode AND g.name = substr(f.name,1,length(f.name)-1)) base_exact
 FROM fund f LEFT JOIN fund_share_class s ON s.fcode=f.fcode
 WHERE f.first_seen_date='2026-12-08' AND substr(f.name,-1,1)='T' ORDER BY f.fcode LIMIT 20""").fetchall()
for r in rows: print(json.dumps(dict(r), ensure_ascii=False))
print('\n== fund_profile presence for A ==')
for r in cur.execute("""SELECT CASE WHEN p.fcode IS NULL THEN 'no_profile' ELSE 'profile' END k, COUNT(*) n FROM fund f LEFT JOIN fund_profile p ON p.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY k"""):
    print(dict(r))
print('\n== src_directory presence ==')
for r in cur.execute("""SELECT CASE WHEN d.fcode IS NULL THEN 'no' ELSE 'yes' END k, COUNT(*) n FROM fund f LEFT JOIN src_directory d ON d.fcode=f.fcode WHERE f.first_seen_date='2026-12-08' GROUP BY k"""):
    print(dict(r))


import sqlite3
conn=sqlite3.connect("file:/app/var/db/fundana.db?mode=ro",uri=True); cur=conn.cursor()
print("fund count*",cur.execute("SELECT COUNT(*) FROM fund").fetchone()[0])
print("fund distinct",cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund").fetchone()[0])
print("red tier distinct",cur.execute("SELECT COUNT(DISTINCT fcode) FROM fund_fee_tier WHERE kind='redemption'").fetchone()[0])
print("fund not in red",cur.execute("SELECT COUNT(*) FROM fund f WHERE NOT EXISTS(SELECT 1 FROM fund_fee_tier t WHERE t.fcode=f.fcode AND t.kind='redemption')").fetchone()[0])
print("fund not in any tier",cur.execute("SELECT COUNT(*) FROM fund f WHERE NOT EXISTS(SELECT 1 FROM fund_fee_tier t WHERE t.fcode=f.fcode)").fetchone()[0])
print("fund not in meta",cur.execute("SELECT COUNT(*) FROM fund f WHERE NOT EXISTS(SELECT 1 FROM fund_fee_meta m WHERE m.fcode=f.fcode)").fetchone()[0])
print("fund not in schedule",cur.execute("SELECT COUNT(*) FROM fund f WHERE NOT EXISTS(SELECT 1 FROM fund_fee_schedule s WHERE s.fcode=f.fcode)").fetchone()[0])

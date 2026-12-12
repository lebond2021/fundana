import json, sqlite3
conn = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
q = {}
q['funds_total'] = conn.execute("SELECT COUNT(*) FROM fund").fetchone()[0]
q['fca_rows'] = conn.execute("SELECT COUNT(*) FROM fund_corporate_action").fetchone()[0]
q['fca_funds'] = conn.execute("SELECT COUNT(DISTINCT fcode) FROM fund_corporate_action").fetchone()[0]
q['state_funds'] = conn.execute("SELECT COUNT(DISTINCT fcode) FROM fund_corporate_action_state").fetchone()[0]
q['state_status'] = [dict(r) for r in conn.execute("SELECT status, COUNT(*) n FROM fund_corporate_action_state GROUP BY status ORDER BY n DESC")]
q['pzd_profile_funds'] = conn.execute("SELECT COUNT(DISTINCT code) FROM src_pzd_profile").fetchone()[0]
q['nav_funds'] = conn.execute("SELECT COUNT(DISTINCT fcode) FROM fund_nav_daily").fetchone()[0]
codes = ['000402','021220','008411','014721','022142','003039','007616','021430','015771','005019','021808','022413','016210','020569','020083']
qm = ','.join('?'*len(codes))
q['in_pzd_profile'] = [r[0] for r in conn.execute("SELECT DISTINCT code FROM src_pzd_profile WHERE code IN (%s)" % qm, codes)]
q['pzd_profile_rows'] = [dict(r) for r in conn.execute("SELECT code, COUNT(*) n, MAX(business_date) last_bd FROM src_pzd_profile WHERE code IN (%s) GROUP BY code" % qm, codes)]
q['state_status_cols'] = [r[1] for r in conn.execute("PRAGMA table_info(fund_corporate_action_state)")]
print(json.dumps(q, ensure_ascii=False, default=str))
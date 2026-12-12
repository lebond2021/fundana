import json, sqlite3
from fundana import risk_gate
AS_OF = '2026-12-11'
p = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); p.row_factory = sqlite3.Row
run = p.execute("SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1").fetchone()['run_id']
codes = [r['fcode'] for r in p.execute(
    "SELECT DISTINCT fcode FROM screen_pick WHERE run_id=? ORDER BY fcode", (run,))]
out = {'run_id': run, 'boards_funds': len(codes), 'collapsed': [], 'flips': []}
orig = risk_gate._latest_holdings
for code in codes:
    periods = p.execute("SELECT report_period, COUNT(*) n FROM fund_holding_bond WHERE fcode=?"
                        " GROUP BY report_period ORDER BY report_period DESC LIMIT 2", (code,)).fetchall()
    if len(periods) < 2:
        continue
    n, prev_n = periods[0]['n'], periods[1]['n']
    if not (prev_n >= 8 and n <= prev_n * 0.5):
        continue
    prev = periods[1]['report_period']
    now = risk_gate.assess(p, code, None, AS_OF)['summary']
    def patched(conn, fcode, as_of, _code=code, _prev=prev, _orig=orig):
        if fcode == _code:
            det = conn.execute("SELECT bond_code, bond_name, pct_nav, bond_class FROM fund_holding_bond"
                               " WHERE fcode=? AND report_period=? ORDER BY pct_nav DESC",
                               (fcode, _prev)).fetchall()
            return _prev, [dict(r) for r in det]
        return _orig(conn, fcode, as_of)
    risk_gate._latest_holdings = patched
    try:
        alt = risk_gate.assess(p, code, None, AS_OF)['summary']
    finally:
        risk_gate._latest_holdings = orig
    rec = {'fcode': code, 'period': periods[0]['report_period'], 'n': n, 'prev_n': prev_n,
           'now_status': now['status'], 'now_blocked': now['blocked_flags'],
           'prev_period_status': alt['status'], 'prev_period_blocked': alt['blocked_flags'],
           'boards': [r['board'] for r in p.execute(
               "SELECT board FROM screen_pick WHERE run_id=? AND fcode=?", (run, code))]}
    out['collapsed'].append(rec)
    if now['blocked'] != alt['blocked']:
        out['flips'].append(rec)
print(json.dumps(out, ensure_ascii=False, indent=1))

import json, sqlite3
from fundana import risk_gate
AS_OF = '2026-12-11'
p = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); p.row_factory = sqlite3.Row
OUT = {}
for code in ('016662', '003039', '472007'):
    periods = [dict(r) for r in p.execute(
        "SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) alloc, ROUND(MAX(pct_nav),4) top1"
        " FROM fund_holding_bond WHERE fcode=? GROUP BY report_period"
        " ORDER BY report_period DESC LIMIT 4", (code,))]
    item = {'periods': periods, 'assess': risk_gate.assess(p, code, None, AS_OF)}
    if len(periods) >= 2:
        prev = periods[1]['report_period']
        orig = risk_gate._latest_holdings
        def patched(conn, fcode, as_of, _code=code, _prev=prev, _orig=orig):
            if fcode == _code:
                det = conn.execute("SELECT bond_code, bond_name, pct_nav, bond_class FROM fund_holding_bond"
                                   " WHERE fcode=? AND report_period=? ORDER BY pct_nav DESC",
                                   (fcode, _prev)).fetchall()
                return _prev, [dict(r) for r in det]
            return _orig(conn, fcode, as_of)
        risk_gate._latest_holdings = patched
        try:
            item['assess_prev'] = risk_gate.assess(p, code, None, AS_OF)
        finally:
            risk_gate._latest_holdings = orig
    item['board_history'] = [dict(r) for r in p.execute(
        "SELECT s.run_id, s.board, s.rank, r.created_at FROM screen_pick s"
        " JOIN screen_run r ON r.run_id=s.run_id WHERE s.fcode=? ORDER BY r.created_at DESC LIMIT 12", (code,))]
    OUT[code] = item
print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))

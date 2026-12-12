import json, sqlite3
from fundana import risk_gate

PROD = 'file:/app/var/db/fundana.db?mode=ro'
PRE = 'file:/backup/20261211T074346-daily/fundana.db?mode=ro'
AS_OF = '2026-12-11'

def conn(uri):
    c = sqlite3.connect(uri, uri=True); c.row_factory = sqlite3.Row; return c

OUT = {'as_of': AS_OF}

# ---------- A: 472007 before/after repair ----------
p, pre = conn(PROD), conn(PRE)
def rows_of(db, code, period):
    return [dict(r) for r in db.execute(
        "SELECT bond_code, bond_name, pct_nav, bond_class FROM fund_holding_bond"
        " WHERE fcode=? AND report_period=? ORDER BY pct_nav DESC", (code, period))]
a = {'pre_rows': rows_of(pre, '472007', '2026Q3'), 'prod_rows': rows_of(p, '472007', '2026Q3')}
a['pre_assess'] = risk_gate.assess(pre, '472007', None, AS_OF)
a['prod_assess'] = risk_gate.assess(p, '472007', None, AS_OF)
a['in_boards'] = [dict(r) for r in p.execute(
    "SELECT run_id, board, rank FROM screen_pick WHERE fcode='472007'"
    " AND run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)")]
OUT['A_472007'] = a

# ---------- B: 10 depth-collapse funds ----------
PAIRS = ['009309', '009310', '013257', '013258', '019715', '019716',
         '024582', '024583', '007429', '007430']
b = {}
for code in PAIRS:
    periods = [dict(r) for r in p.execute(
        "SELECT report_period, COUNT(*) n, ROUND(SUM(pct_nav),4) alloc FROM fund_holding_bond"
        " WHERE fcode=? GROUP BY report_period ORDER BY report_period DESC LIMIT 2", (code,))]
    item = {'periods': periods}
    item['assess_now'] = risk_gate.assess(p, code, None, AS_OF)
    # 模拟：把塌陷期视为不可信，回退到上一期
    if len(periods) >= 2:
        prev_period = periods[1]['report_period']
        orig = risk_gate._latest_holdings
        def patched(conn, fcode, as_of, _prev=prev_period, _orig=orig):
            if fcode == code:
                per = _prev
                det = conn.execute(
                    "SELECT bond_code, bond_name, pct_nav, bond_class FROM fund_holding_bond"
                    " WHERE fcode=? AND report_period=? ORDER BY pct_nav DESC", (fcode, per)).fetchall()
                return per, [dict(r) for r in det]
            return _orig(conn, fcode, as_of)
        risk_gate._latest_holdings = patched
        try:
            item['assess_prev_period'] = risk_gate.assess(p, code, None, AS_OF)
        finally:
            risk_gate._latest_holdings = orig
    item['in_boards'] = [dict(r) for r in p.execute(
        "SELECT run_id, board, rank FROM screen_pick WHERE fcode=?"
        " AND run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)", (code,))]
    b[code] = item
OUT['B_collapse'] = b
print(json.dumps(OUT, ensure_ascii=False, indent=1, default=str))

import json, sqlite3
from pathlib import Path
db = Path('/app/var/db/fundana.db')
conn = sqlite3.connect(f'file:{db}?mode=ro', uri=True)
conn.row_factory = sqlite3.Row
c = conn.cursor()
FC='fundana-risk-2026.12.1'
out={}
out['by_basis'] = [dict(r) for r in c.execute("select return_basis, basis_quality, count(*) n from fund_metric where period_days=365 and formula_contract=? group by 1,2 order by 3 desc",(FC,))]
rows=[dict(r) for r in c.execute("""select m.fcode, f.name, f.type_text, f.type_group, f.fund_status, m.return_basis, m.basis_quality,
 m.start_date, m.end_date, m.n_obs, m.total_return_pct, m.annual_dec, m.vol_dec, m.mdd_dec, m.sharpe, m.sortino, m.calmar_dec,
 m.return_span_days, m.dropped_obs, m.median_gap_days, m.undefined_reasons_json
 from fund_metric m left join fund f on f.fcode=m.fcode
 where m.period_days=365 and m.formula_contract=? and (m.return_basis!='daily_growth_pct' or m.return_basis is null) order by m.return_basis, m.fcode""",(FC,))]
out['non_primary']=rows
print(json.dumps(out, ensure_ascii=False, default=str))

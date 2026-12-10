# -*- coding: utf-8 -*-
import json, sqlite3
conn = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
conn.row_factory = sqlite3.Row
q = lambda s,a=(): [dict(r) for r in conn.execute(s,a)]
print(json.dumps({
 "h_003155": q("select bond_code,bond_name,pct_nav,market_value_wan,bond_class from fund_holding_bond where fcode='003155' and report_period='2026Q3' order by pct_nav desc"),
 "src_003155": q("select code,report_period,bond_code,bond_name,pct_nav,market_value_wan from src_zqcc_holding where code='003155' and report_period='2026Q3' order by pct_nav desc limit 12"),
 "scale_003155": q("select report_period, asset_scale_billion, share_scale_billion from fund_scale_history where fcode='003155' order by report_period desc limit 2"),
}, ensure_ascii=False, indent=1))
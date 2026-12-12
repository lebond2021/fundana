import json, sqlite3
p = sqlite3.connect('file:/app/var/db/fundana.db?mode=ro', uri=True); p.row_factory = sqlite3.Row
q = lambda s, *a: [dict(r) for r in p.execute(s, a)]
out = {}
out['fee_meta_cols'] = [r['name'] for r in p.execute("PRAGMA table_info(fund_fee_meta)")]
out['fee_tier_cols'] = [r['name'] for r in p.execute("PRAGMA table_info(fund_fee_tier)")]
out['meta_total'] = q("SELECT COUNT(*) n FROM fund_fee_meta")[0]['n']
out['meta_with_both'] = q("SELECT COUNT(*) n FROM fund_fee_meta WHERE redemption_1y_pct IS NOT NULL"
                          " AND redemption_3y_pct IS NOT NULL")[0]['n']
out['meta_kinds'] = q("SELECT kind, COUNT(*) n, COUNT(DISTINCT fcode) funds FROM fund_fee_tier GROUP BY kind")
out['tier_funds'] = q("SELECT COUNT(DISTINCT fcode) n FROM fund_fee_tier")[0]['n']
out['tiers_per_fund'] = q("SELECT cnt, COUNT(*) funds FROM (SELECT fcode, COUNT(*) cnt FROM fund_fee_tier"
                          " WHERE kind='redemption' GROUP BY fcode) GROUP BY cnt ORDER BY cnt DESC LIMIT 12")
out['meta_null_1y'] = q("SELECT COUNT(*) n FROM fund_fee_meta WHERE redemption_1y_pct IS NULL")[0]['n']
out['universe'] = q("SELECT COUNT(*) n FROM fund")[0]['n']
# 已在发布榜单内的基金覆盖率
out['board_funds'] = q("SELECT COUNT(DISTINCT fcode) n FROM screen_pick WHERE run_id="
                       "(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)")[0]['n']
out['board_fee_missing'] = q("SELECT COUNT(*) n FROM (SELECT DISTINCT s.fcode FROM screen_pick s"
                             " WHERE s.run_id=(SELECT run_id FROM screen_run ORDER BY created_at DESC LIMIT 1)) x"
                             " LEFT JOIN fund_fee_meta m ON m.fcode=x.fcode WHERE m.fcode IS NULL")[0]['n']
out['tier_span'] = q("SELECT SUM(CASE WHEN days_lo IS NULL OR days_hi IS NULL THEN 1 ELSE 0 END) bad,"
                     " COUNT(*) n FROM fund_fee_tier")
print(json.dumps(out, ensure_ascii=False, indent=1))

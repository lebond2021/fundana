
import sqlite3, json
con = sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)
con.row_factory = sqlite3.Row
con.execute("PRAGMA query_only=ON")
def q(sql, p=()):
    return [dict(r) for r in con.execute(sql, p).fetchall()]
print("== Q5a 批次行 config_hash vs 各 run config_hash ==")
for r in q("SELECT batch_id, config_hash, formula_contract, screen_contract, anchor_business_date, frozen_at, baseline_run_id FROM screen_batch WHERE batch_id='daily-2026-12-07-v11'"):
    print(json.dumps(r, ensure_ascii=False))
for r in q("SELECT run_id, config_hash, business_date, batch_id, nav_as_of, metric_as_of FROM screen_run WHERE batch_id='daily-2026-12-07-v11' ORDER BY created_at"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q5b 有多少批次行 config_hash 与其 run 不一致 ==")
for r in q("""SELECT b.batch_id, b.config_hash AS batch_hash, COUNT(DISTINCT r.config_hash) n_run_hash,
                     GROUP_CONCAT(DISTINCT r.config_hash) run_hashes
              FROM screen_batch b JOIN screen_run r ON r.batch_id=b.batch_id
              GROUP BY b.batch_id HAVING n_run_hash>1 OR batch_hash NOT IN (SELECT config_hash FROM screen_run WHERE batch_id=b.batch_id)"""):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q5c screen_batch 总行 / 契约分布 ==")
for r in q("SELECT COALESCE(screen_contract,'(NULL)') sc, COUNT(*) n FROM screen_batch GROUP BY sc"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q8a PRAGMA table_info(fund_metric) ==")
print([ (r["name"], r["type"], r["pk"]) for r in q("PRAGMA table_info(fund_metric)")])
print("\n== Q8b 索引 ==")
print(q("PRAGMA index_list(fund_metric)"))
print("\n== Q8c 行数 / fcode 数 / 契约 ==")
print(json.dumps(q("SELECT COUNT(*) rows, COUNT(DISTINCT fcode) fcodes, COUNT(DISTINCT formula_contract) contracts FROM fund_metric"), ensure_ascii=False))
for r in q("SELECT formula_contract, COUNT(*) n, COUNT(DISTINCT fcode) f FROM fund_metric GROUP BY formula_contract"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q8d period_days 分布 + end_date 极值 ==")
for r in q("SELECT period_days, COUNT(*) n, MIN(end_date) min_ed, MAX(end_date) max_ed FROM fund_metric GROUP BY period_days ORDER BY period_days"):
    print(json.dumps(r, ensure_ascii=False))
print("\n== Q8e 单行覆盖证明：同 (fcode,period,contract) 是否有多个 end_date ==")
print(json.dumps(q("""SELECT COUNT(*) groups_multi FROM (
    SELECT fcode, period_days, formula_contract FROM fund_metric
    GROUP BY fcode, period_days, formula_contract HAVING COUNT(*)>1)"""), ensure_ascii=False))
print("\n== Q8f fund_metric_daily ==")
print(json.dumps(q("SELECT COUNT(*) rows, COUNT(DISTINCT as_of) n_asof, MIN(as_of) min_a, MAX(as_of) max_a FROM fund_metric_daily"), ensure_ascii=False))
for r in q("SELECT as_of, COUNT(*) n FROM fund_metric_daily GROUP BY as_of ORDER BY as_of DESC LIMIT 12"):
    print(json.dumps(r, ensure_ascii=False))
print([ (r["name"], r["pk"]) for r in q("PRAGMA table_info(fund_metric_daily)")])

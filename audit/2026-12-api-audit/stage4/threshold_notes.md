# 阈值冻结审计（T07 后续 / stage4）

- 审计对象：C:/Users/nick/Documents/fund/fund（代码根），生产库 /app/var/db/fundana.db（容器 fundana-api 内，只读）
- 口径：screen-bond-v11-2026.12.7，formula_contract fundana-risk-2026.11.6
- 纪律：全部只读（sqlite3 URI mode=ro + PRAGMA query_only=ON）；脚本在 audit/2026-12-api-audit/stage4/threshold_*.py；未改业务代码、未改生产库、未重启容器
- 时间：2026-12-08 14:1x（Asia/Shanghai）

## 0. 结论速览

| # | 问题 | 结论 |
|---|---|---|
| 1 | usable_thresholds 判定条件 | 既不是"全部为空才不可用"，也不是"任一为空就不可用"。代码是 **n 为真 且 global 里任一键非 None**；但被扫的 11 个键里有 3 个是**永远非 None 的元数据键**（composite_floor=62.0 / style_floor=dict / dynamic_inactive=bool），所以实际等价于 **n>0**。键集合不是 7 个阈值键，是 global dict 里除 n 与 *_exit 的全部键。**实测：7 个阈值键全 NULL、n=100 时 usable=True** |
| 2 | 部分关键阈值为空 | usable 判 True → 照常 freeze（写 7 行，缺的键写 NULL）→ load_frozen 仍返回 dict → **不会重新估计**。后果分两种：缺的是 6 个非 composite 维之一 → 该维 threshold_unavailable，靠 k=5 冗余被**静默吞掉**（实测 5% 持有成本的基金照样过门）；缺的是 composite_min → **每只基金 composite 恒 False，正式榜归零且不自愈** |
| 3 | 样本量不足有无独立判定 | 只有两处：usable_thresholds 的 `if not g.get("n")`（n=0 不可用）与 DYNAMIC_MIN_STYLE_N=15（**只作用于风格 scope**）。**global 没有最小样本量下限**，n=1 也 usable=True（实测）。n 的来源是 **dyn_mother 长度**（L1–L5.5 通过的可投域，剔除增强债），不是 universe、不是候选数：12-07 批 universe=8078 而 global n=2202 |
| 4 | 计算失败路径 | 三条路各不相同：①异常 → 冒泡到 daily.py:357-362，run=failed，**不冻结、不发布**；②空母体 → freeze_skipped="empty_mother"，**跳过冻结、不写空批次**，但该字段只存在于 run_screen 返回体，**不落库**；③修复前无守卫 → 写全 NULL 批次（07:32 实测）。生产 evidence：live 库**当前没有 global 全空批次**；12-07 的毒化在 13:27:30 被覆盖，备份库 fundana-backup-20261208T1320.db 保留原样 |
| 5 | config_hash 与批次 | batch_id 由 `daily-YYYY-MM-DD-v11` 生成，**不含 config_hash**；freeze 的 upsert **不更新 config_hash**（只 COALESCE frozen_at/status/screen_contract/note/baseline_run_id）；load_frozen **只按 batch_id 查**，不看 config_hash/status/anchor。实测 4 个批次行与其 run 的 config_hash 不一致（一个 batch 最多 4 个不同 hash）→ 无法从阈值反查"这批线是哪个配置估的" |
| 6 | 同日重跑 | 阈值是 **DELETE + INSERT 整批替换**（engine.py:1018-1021），screen_batch 是 upsert；所以**不会产生两批**，只会覆盖同一批，但会新增一条 screen_run。实测 daily-2026-12-07-v11：2 条 run、1 套阈值（42 行，created_at=13:27:30，即第二次覆盖第一次） |
| 7 | 毒化批次现状 | live 库 57 批里**没有 global 全空批次**；4 个 2026-11-01* 旧批次各有一个 7 行全 NULL 的 **bond_cash_enhanced 风格 scope**（n=9<15），被 load_frozen 的 fallback 守卫剔除（实测 by_style 无该风格）。12-07 的 7 行 global 全 NULL/n=0 只存在于备份库。**结论：现有毒化数据不会被 load_frozen 选中**（查询条件见第 7 节） |
| 8 | fund_metric 结构 | PK(fcode, period_days, formula_contract)，**无 as_of**；218052 行 / 8116 只 / 3 契约 / 9 周期；同键多版本组数=0 → 严格单行覆盖。历史 as_of 查询会拿到未来数据：365 天口径、as_of=2026-11-20 时 **7996/8116 行 end_date > as_of**（最新到 12-07）。①本轮"指标日期与筛选日期一致"已修（freshness.metric_coverage 上界 + lookahead_rows=7996 实测）；②完整 PIT 历史版本能力**仍未实现**（fund_metric_daily 表已存在且有 12 个交易日快照，但 screener 只读 fund_metric） |

---

## 1. Q1：usable_thresholds 的判定条件

### 1.1 代码（fundana/screen/engine.py:1026-1035）

```python
1026: def usable_thresholds(dyn: dict[str, Any] | None) -> bool:
1027:     """这份阈值估计能不能固化：母体非空且至少有一个全局 enter 阈值。
1028:
1029:     空母体（base_pass=0）估出来的全是 None，固化即毒化批次，见 load_frozen。
1030:     """
1031:     g = (dyn or {}).get("global") or {}
1032:     if not g.get("n"):
1033:         return False
1034:     return any(v is not None for k, v in g.items()
1035:                if k != "n" and not k.endswith("_exit"))
```

**判定语义（三句话）**

1. 先看 `n`：`if not g.get("n")` —— n 为 0 / None / 缺失即不可用（这是唯一真正起作用的门槛）。
2. 再看"任一非空"：`any(v is not None ...)`，**不是 all、不是任一为空**。
3. 只看 `global`，**不看 by_style**；只看 enter 档（`*_exit` 被排除）。

### 1.2 被扫的键集合

`dyn["global"]` 的实际形状由 `dynamic_thresholds.estimate()`（engine.py:761-796）产出，共 19 个键。排除 `n` 与 7 个 `*_exit` 后，usable 实际扫描 **11 个键**：

| 类别 | 键 | 是否可能为 None |
|---|---|---|
| 阈值（7 个，来自 `_QUANTILE_BY_KEY`，engine.py:975-979） | composite_min / annual_min_pct / sharpe_min / sortino_min / calmar_min / non_negative_min_pct / fee_max_pct | 是 |
| 元数据（4 个） | composite_q70_raw | 是（空母体时 None） |
| | **composite_floor** | **否**（恒 = T.FIXED["composite_min"] = 62.0，thresholds.py:73） |
| | **dynamic_inactive** | **否**（恒为 bool） |
| | **style_floor** | **否**（恒为 dict） |

阈值键的常量来源：`_QUANTILE_BY_KEY`（engine.py:975-979）→ 分位值来自 `thresholds.py:105-108` 的 `DYNAMIC_QUANTILES`：

```python
thresholds.py:105-108
DYNAMIC_QUANTILES = {"composite": 0.70, "annual_1y": 0.55, "sharpe_1y": 0.50,
                     "sortino_1y": 0.50, "calmar_1y": 0.50,
                     "non_negative_1y": 0.45, "fee": 0.85}
```

### 1.3 决定性反例（stage4/threshold_repro.py 第 9 段，实测）

```
== 9. 决定性检验：7 个阈值键全 NULL 但 n=100，usable 是否为 True ==
[allnull_n100] {"non_null_scanned": ["composite_floor", "dynamic_inactive", "style_floor"],
                "usable": true}
[allnull_frozen] {"written_rows": 7, "n_in_db": [100], "loaded": false}
```

→ 7 个阈值键全 NULL 时 usable 依然 True，因为 `composite_floor=62.0`、`dynamic_inactive=False`、`style_floor={...}` 三个元数据键永远非 None。
**结论：usable_thresholds 事实上退化成 `n > 0`。** 它挡得住"空母体"（n=0），挡不住"母体非空但某一维估不出来"。

### 1.4 一处必须点明的键集合不对称

两个守卫看的是**不同的键集合**，这是"部分 NULL 能写进去、却读不回来"的根源：

| 函数 | 数据来源 | 被扫的键 | 判定 |
|---|---|---|---|
| `usable_thresholds`（1026-1035） | **内存里的 dyn dict** | 11 个：7 阈值 + composite_q70_raw + composite_floor + dynamic_inactive + style_floor | 任一非 None 即可用（3 个元数据键恒非 None ⇒ 恒真） |
| `load_frozen`（1069-1071） | **库里的行**，只 SELECT enter_value/exit_value/n | **7 个阈值键**（行里没有元数据键） | 任一非 None 才返回 dict，否则 None |

⇒ 写侧（usable）宽容、读侧（load_frozen）严格。效果：**只要 7 个真阈值里有 ≥1 个非 NULL，毒化批次就会既被写入、又被读回并被冻结**；只有 7 个全 NULL 时读侧才兜住。

---

## 2. Q2：部分关键阈值为空会发生什么

### 2.1 复现脚本

- 文件：`audit/2026-12-api-audit/stage4/threshold_repro.py`（全部在 sqlite3 :memory: 上跑，零生产写入）
- 运行：`docker compose exec -T api python - < audit/2026-12-api-audit/stage4/threshold_repro.py`
- 覆盖：usable_thresholds / freeze_thresholds / load_frozen / apply_dynamic / dynamic_gate 全链路 + 真实 DDL（照 migrations/0013 抄 screen_batch / screen_threshold）

### 2.2 四种缺失形态的实测结果

| 缺失形态 | usable | 是否写库 | load_frozen | apply_dynamic / gate | 业务后果 |
|---|---|---|---|---|---|
| 7 键全 NULL 且 n=0（真·空母体） | False | **否**（freeze_skipped=empty_mother） | — | — | 回退实时估计，无副作用 |
| 7 键全 NULL 但 n>0 | **True** | **是**（7 行 NULL，n=100） | **None**（1069-1071 守卫） | — | 写入即毒化，但读不回来 → 本 run 仍用实时估计；**副作用：该 batch 原有的正常阈值已被 DELETE 掉**（1018） |
| 只缺 fee_max_pct | True | 是（fee 行写 NULL） | dict（fee=None） | fee 维 `threshold_unavailable`，其余 5 维满足 k=5 → **gate_pass=True** | **费率维度被静默丢弃**：实测持有成本 5.0% 的基金照常入选 |
| 只缺 composite_min | True | 是 | dict（composite=None） | composite 恒 `threshold_unavailable` → 每只基金 `pass=False` → gate 恒 False | **正式榜归零且不自愈**：frozen=True 后不再重估，直到该 batch 被下一次 run 覆盖 |

关键实测输出：

```
== 3. 部分关键阈值缺失（只缺 fee）==
[partial_usable] {"null_keys": ["fee_max_pct"], "usable": true}
[partial_loaded] {"fee": null, "loaded": true}

== 4. 缺 fee 阈值 + 费率严重超标 ==
[fee_missing_gate] {"composite_pass": true, "fee_bound": null, "fee_pass": false,
                    "fee_reason": "threshold_unavailable", "fee_value": 5.0,
                    "fails": ["fee"], "gate_pass": true, "ok_n": 5,
                    "verdict": "费率维度失效但基金仍入选"}

== 5. 缺 composite_min（其余非空）==
[comp_null_usable] {"usable": true}
[comp_null_gate] {"composite_bound": null, "composite_pass": false,
                  "reason": "threshold_unavailable", "gate_pass": false, "fails": ["composite"]}
```

### 2.3 为什么"缺一维"会被吞掉

```python
engine.py:896-900        bound is None → c["pass"]=False, c["reason"]="threshold_unavailable"
engine.py:925-931        others 里 ok_n = 通过的维数；composite 必须 pass；ok_n >= k(=5) 即整体通过
thresholds.py:122        DYNAMIC_MIN_DIMENSIONS_PASSED = 5   ← 6 维里只要 5 维过
```

6 个非 composite 维 + k=5 ⇒ **天生容忍 1 维失效**。缺 1 维时该维恒 False，其余 5 维全过即 k=5，门通过——阈值缺失与"该基金不达标"在结果上等价，但语义完全不同：一个是**该维度根本没被检查**，一个是**检查了不合格**。返回体里只有 `dynamic_binding["threshold_unavailable"]` 计数（engine.py:1461）能区分，没有阻断发布。

---

## 3. Q3：样本量不足是否有独立判定，n 从哪来

### 3.1 n 的来源

```python
engine.py:1314  dyn_mother = [c for c in mother if c["style_code"] not in T.ENHANCED_STYLES]
engine.py:1322  dyn = dynamic_thresholds(dyn_mother, scores)
engine.py:782   "n": len(members)      # estimate() 里 members = 传入的母体列表
engine.py:798   out["global"] = estimate(mother, "DEFAULT")
```

- **n = len(dyn_mother)** = 通过 L1–L5.5 基础门禁的可投域基金数，剔除增强债（ENHANCED_STYLES）。
- **不是 universe**：12-07 批 universe_count=8078，而 global n=2202（screen_threshold 实测）。
- **不是候选数**：候选（universe）在 L1 之前就加载了 8078 只。
- 风格 scope 的 n 是该风格的成员数（如 bond_pure n=1403、bond_cash_enhanced n=9）。

### 3.2 两处样本量判定

| 判定 | 位置 | 作用域 | 规则 |
|---|---|---|---|
| n 真值检查 | engine.py:1032 | 仅 global | n=0/None → 不可用；**n=1 也放行**（实测 n1_usable=true） |
| 风格最小样本 | thresholds.py:104 `DYNAMIC_MIN_STYLE_N = 15`；engine.py:800-803 | 仅 by_style | 成员 <15 → `{"n": len, "fallback": "global"}`，不估分位、不写行 |

### 3.3 n=0 与 n=小值的处理差异

| 情形 | 阈值 | usable | 写库 | 结果 |
|---|---|---|---|---|
| n=0 | 7 键全 NULL | False | 否 | freeze_skipped=empty_mother，本 run 用全 NULL 阈值跑 → 全维 threshold_unavailable → 0 入选（这正是 07:32 那轮） |
| n=1..14（global） | 7 键有值 | True | **是** | 阈值就是这 1~14 只的分位，**没有任何统计可靠性下限**；q70 of 1 个样本 = 该样本自身 |
| n<15（风格） | 不估 | — | 否 | 回退 global（实测 style_fallback：只写 global + bond_pure 两个 scope） |

**缺口**：global 侧没有 `MIN_GLOBAL_N`。5 只基金的 q70 与 2202 只的 q70 在库里长得一模一样，只能靠 `n` 列事后识别。

---

## 4. Q4：阈值计算失败 / 全 NULL 时的路径

### 4.1 三条路径与行号

```python
engine.py:1317-1332
1317  prev_run = _resolve_baseline(conn, run_id, business_date, batch_id)
1318  dyn = load_frozen(conn, batch_id)
1319  frozen = dyn is not None
1321  if not frozen:
1322      dyn = dynamic_thresholds(dyn_mother, scores)      # ① 抛异常 → 冒泡出 run_screen
1323      if batch_id:
1326          if not usable_thresholds(dyn):
1327              freeze_skipped = "empty_mother"            # ② 跳过冻结
1328          else:
1330              freeze_thresholds(conn, batch_id, dyn, as_of, cfg.config_hash,
1331                                formula_contract, baseline_run_id=prev_run)   # ③ 写库
```

| 路径 | 触发条件 | 行为 | 是否留痕 |
|---|---|---|---|
| ① 计算异常 | dynamic_thresholds / freeze_thresholds 抛错 | run_screen 不捕获 → daily.py:357-362 `finish_run(failed, notes="screen_exception")`，**不冻结、不发布**，整个日更 return failed | screen_run.status=failed + notes |
| ② 空母体（n=0） | usable_thresholds=False | **跳过冻结**，不写空批次；本 run 继续用全 NULL 阈值跑完并返回 | **仅返回体 freeze_skipped（engine.py:1463），不落库**；screen_run 仍记 done。运维只能从 base_pass=0 + formal=0 反推 |
| ③ 修复前 | 无 usable 检查 | 直接 freeze_thresholds → DELETE + INSERT 7 行全 NULL、n=0 | screen_threshold.created_at + 备份 |

补充：**没有"复用上一批"的代码路径**。`load_frozen(conn, batch_id)` 只查当前 batch_id；跨 batch 不会回退到上一个交易日批次（`_resolve_baseline` 只取 baseline_run_id 用于滞回与榜单 diff，不取阈值）。

### 4.2 生产 evidence：12-07 毒化批次的成因链

两个 run 同 batch、同 config_hash，但 nav_as_of 不同：

| run_id | created_at | nav_as_of | metric_as_of | warnings | universe | base_pass | formal |
|---|---|---|---|---|---|---|---|
| 20261208T073224-screen-75f289 | 07:32:26 | **2026-12-04** | **2026-12-07** | nav_partial_latest, nav_behind_business_date, metric_not_current, metric_missing, **metric_lookahead** | 8759 | **0** | **0** |
| 20261208T132728-screen-4553f3 | 13:27:37 | 2026-12-07 | 2026-12-07 | nav_behind_business_date, metric_missing | 8078 | 3075 | 160 |

```sql
SELECT run_id, created_at, nav_as_of, metric_as_of, universe_count, base_pass_count, formal_count
FROM screen_run WHERE batch_id='daily-2026-12-07-v11' ORDER BY created_at;
```

成因链：nav_as_of(12-04) < metric_as_of(12-07) → `base_gate` 的 lookahead 硬门（engine.py:244-253，`stale_days < 0` → reasons.append("metric_lookahead")）把**全部**基金踢出 L1 → dyn_mother 空 → n=0、7 键全 NULL → 修复前直接 freeze → 毒化批次。13:27 那轮 nav_as_of 追平到 12-07，母体恢复 2202 只，覆盖写入正常阈值。

### 4.3 除 12-07 之外还有没有空批次

```sql
-- live 库：逐批统计空值
SELECT batch_id, scope, COUNT(*) n_rows,
       SUM(CASE WHEN enter_value IS NULL AND exit_value IS NULL THEN 1 ELSE 0 END) both_null
FROM screen_threshold GROUP BY batch_id, scope HAVING both_null>0 ORDER BY batch_id, scope;
```

| 库 | 结果 |
|---|---|
| live（当前） | 4 个批次命中，全部是 **scope=bond_cash_enhanced**（n=9 小样本风格）的 7 行全 NULL；**没有 global 全空批次** |
| 备份 fundana-backup-20261208T1320.db（13:19） | 上述 4 个 + **daily-2026-12-07-v11：7 行、scope 全 global、enter/exit 全 NULL、n=0、created_at 07:32:26** |

live 库那 4 个批次（2026-11-01 / -v3 / -v4 / 2026-11-01b）的 screen_contract 为 NULL，属 v10 之前的老契约产物，早于 engine.py:1009-1013 的"小样本风格不写行"修复。

---

## 5. Q5：config_hash 与阈值批次的关系

### 5.1 batch_id 怎么生成

```python
daily.py:25-31
def batch_id_for(as_of: date | str) -> str:
    d = as_of if isinstance(as_of, str) else as_of.isoformat()
    return "daily-%s-%s" % (d, screen_engine.T.SCREEN_CONTRACT.split("-")[2])

daily.py:353   batch_id = batch_id_for(as_of)
cli.py:592-594 batch_id = getattr(args, "batch", None) or business_date   # 手工 CLI 直接拿业务日当 batch_id
```

`SCREEN_CONTRACT = "screen-bond-v11-2026.12.7"`（thresholds.py:19），`split("-")[2]` 取到 `v11`。
⇒ batch_id = `daily-<as_of>-v11`。**不含 config_hash、不含 formula_contract、不含 code_version**。契约版本只体现为 `v11` 这个尾巴。

### 5.2 写：config_hash 只在首次插入时落库

```python
engine.py:997-1007
INSERT INTO screen_batch(batch_id, profile, anchor_business_date, config_hash,
                         formula_contract, frozen_at, status, screen_contract, note, baseline_run_id)
VALUES(?,?,?,?,?,?,?,?,?,?)
ON CONFLICT(batch_id) DO UPDATE SET
    frozen_at      = excluded.frozen_at,
    status         = excluded.status,
    screen_contract= COALESCE(excluded.screen_contract, screen_batch.screen_contract),
    note           = COALESCE(excluded.note, screen_batch.note),
    baseline_run_id= COALESCE(excluded.baseline_run_id, screen_batch.baseline_run_id)
-- 注意：DO UPDATE 里没有 config_hash / formula_contract / anchor_business_date
```

⇒ 同一 batch_id 第二次 freeze 时，**config_hash 保持第一次的值**，不会随新 run 更新。阈值行本身（screen_threshold）根本不存 config_hash。

### 5.3 读：load_frozen 只按 batch_id 查

```python
engine.py:1038-1044
def load_frozen(conn, batch_id):
    if not batch_id: return None
    rows = conn.execute(
        "SELECT scope, metric, enter_value, exit_value, n FROM screen_threshold WHERE batch_id=?",
        (batch_id,)).fetchall()
```

查询条件就一个 `WHERE batch_id=?`：**不看 config_hash、不看 formula_contract、不看 anchor_business_date、不看 screen_batch.status、不看 created_at**。
契约一致性是**另外两道独立校验**，且校验对象是 screen_batch 行而不是阈值行：

```python
engine.py:992-996    freeze 时：screen_contract 不匹配 → ValueError("batch_screen_contract_mismatch: batch=%s frozen=%s current=%s")
engine.py:1215-1225  run_screen 时：screen_contract / formula_contract 不匹配 → ValueError("batch_formula_contract_mismatch: ...")
```

### 5.4 config_hash 变化会不会导致旧批次被误用

**不会"按 hash 误用"，但会出现"阈值与 run 脱钩"。** 分两种场景：

| 场景 | 结果 | 是否有害 |
|---|---|---|
| 跨天（不同 batch_id） | batch_id 自带日期，两批互不可见 | 无害 |
| 同日重跑（同 batch_id） | 第一次 freeze 后 `frozen=True`，**第二次 run 直接 load_frozen 复用第一次的阈值，不重估** | 若第一次估值所依据的 config 与第二次不同（改了 DYNAMIC_QUANTILES / HYSTERESIS / FIXED），第二次仍沿用旧线；screen_batch.config_hash 还停留在第一次的值 → **从库里看不出这次 run 用的线是旧配置估的** |

实测（批次行 hash vs 该批次下各 run 的 hash）：

```sql
SELECT r.batch_id, b.config_hash AS batch_hash, COUNT(DISTINCT r.config_hash) AS run_hashes
FROM screen_run r JOIN screen_batch b USING(batch_id)
WHERE r.batch_id IS NOT NULL GROUP BY r.batch_id HAVING run_hashes > 1 ORDER BY run_hashes DESC;
```

| batch_id | screen_batch.config_hash | 该批次下不同 run hash 数 |
|---|---|---|
| 2026-11-01-v9 | 590c50ee… | **4** |
| 2026-11-05 | 938873d0… | 3 |
| 2026-11-02 | 3db93cf6… | 2 |
| daily-2026-12-03-v11 | 3788e1c3… | 2 |
| daily-2026-12-07-v11 | abad5e67… | 1（两 run 同 hash） |

⇒ 4 个批次存在"批次行 hash ≠ 其下某些 run 的 hash"。这些批次里的阈值到底是哪个 hash 估的，**只能靠 created_at 时间序猜**。

### 5.5 一个反直觉的好消息

毒化批次恰恰**不会**被次日复用：全 NULL 批次经 `load_frozen` 的 `1069-1071` 守卫返回 `None` → `frozen=False` → 重新走 `dynamic_thresholds`。这就是 13:27 那轮能自愈的原因（它没有沿用 07:32 的毒化阈值）。**坏处是同一机制让"部分缺失"的批次永久卡住**——只要 global 有任意一个非空阈值键（含 3 个元数据键），load_frozen 就返回 dict，frozen=True，再也不重估。

---

## 6. Q6：同日多次重跑

### 6.1 是 INSERT OR REPLACE 还是追加

**都不是——是 DELETE + INSERT 整批替换**：

```python
engine.py:1012  scopes = [("global", dyn["global"])] + [(k, v) for k, v in dyn["by_style"].items() if not v.get("fallback")]
engine.py:1018  DELETE FROM screen_threshold WHERE batch_id = ?
engine.py:1019-1021  executemany("INSERT INTO screen_threshold(...) VALUES(...)", rows)
```

配合 PK `(batch_id, scope, metric)`（migrations/0013:15-25）：同一天两次运行 ⇒ 第二次先把第一批的 42 行**全删**，再写自己那 42 行。**不会产生两批，也不会互相覆盖成半新半旧**（同一事务内）。

但有两个副作用：
1. 第一次的阈值**永久消失**，只能从备份/备份库找回（本次毒化正是靠 fundana-backup-20261208T1320.db 才看到 07:32 的原貌）。
2. `freeze_skipped=empty_mother` **不写库，也就不会 DELETE**，第一次留下的行原样保留。若第一次是毒化批次（全 NULL），第二次空母体时这些 NULL 行会永久躺在库里（engine.py:1318-1327：`frozen=False` 才进冻结分支，而空母体又跳过写入），只能人工清理。

### 6.2 生产实测

```sql
-- 每批的行数（42 = 6 scope × 7 metric 的满配）
SELECT cnt, COUNT(*) FROM (SELECT batch_id, COUNT(*) cnt FROM screen_threshold GROUP BY batch_id) GROUP BY cnt;
```

| 每批行数 | 批次数 |
|---|---|
| 42 | 53 |
| 35 | 3 |
| 28 | 1 |
| 合计 | **57 批** |

⇒ 没有任何 batch 出现 84 行（双份），证明"整批替换"而非追加。

```sql
-- 同一 batch_id 下有几个 run
SELECT batch_id, COUNT(*) runs, MIN(created_at), MAX(created_at)
FROM screen_run WHERE batch_id IS NOT NULL
GROUP BY batch_id HAVING runs > 1 ORDER BY runs DESC;
```

| batch_id | run 数 | 备注 |
|---|---|---|
| 2026-11-01-v9 | **13** | 反复手工重跑 |
| 2026-11-01 | 9 | |
| 2026-11-05 | 6 | |
| 2026-11-02 | 6 | |
| daily-2026-12-03-v11 | 5 | |
| 2026-11-01-v4 | 4 | |
| daily-2026-11-09-v11 / audit-p0-2 / audit-p0-1 / 2026-11-10 / 2026-11-01b | 各 3 | |
| **daily-2026-12-07-v11** | **2** | 07:32:26（毒化）+ 13:27:37（覆盖修复） |
| daily-2026-11-02-v10-11.5 / 2026-11-06 | 各 2 | |

另有 **18 条 run 的 batch_id 为 NULL**（未走冻结路径的调用）。

### 6.3 batch_id ↔ business_date 的对应关系

```sql
SELECT business_date, COUNT(*) runs, COUNT(DISTINCT batch_id) batches
FROM screen_run GROUP BY business_date ORDER BY runs DESC;
```

| business_date | run 数 | 批次数 |
|---|---|---|
| NULL | 18 | 0 |
| 2026-11-01 | 33 | 8 |
| 2026-11-02 | 34 | 21 |
| 2026-12-04 | 5 | 2 |
| 2026-12-08 | 2 | 1 |
| 其余 | 多为 1 | 1 |

**batch_id 与 business_date 不是一一对应**：

- 一个 batch 跨两个 business_date：`2026-11-01-v9`（11-01, 11-02）、`daily-2026-12-03-v11`（12-03, 12-04）。
- 一个 business_date 下多个 batch：11-02 一天 21 个 batch。

### 6.4 12-07 那一批的三重日期不一致（值得单独记一笔）

| 字段 | 值 | 来源 |
|---|---|---|
| batch_id 里的日期 | **2026-12-07** | daily.py:353 传的 as_of（业务日） |
| screen_batch.anchor_business_date | **2026-12-04** | engine.py:1330 传 `as_of`，而 engine.py:1193 `as_of = fresh.get("as_of") or business_date` 取的是 **nav_as_of** |
| screen_run.business_date | **2026-12-08** | 运行当天 |

⇒ 同一个"批次日期"在三个地方指三件事。这也解释了 07:32 那轮为什么 anchor 是 12-04：nav 只到 12-04，而 metric 已到 12-07，于是 lookahead 门把母体清空。

---

## 7. Q7：毒化批次现状（逐批）

### 7.1 判定口径

"毒化"= 一个 batch 下存在 `enter_value IS NULL AND exit_value IS NULL` 的行。每批正常是 6 scope × 7 metric = 42 行；**全 NULL 批次 = 7 行全 global 全 NULL**（修复前的 12-07 就是这种），**部分 NULL = 某个风格 scope 的 7 行全 NULL**。

### 7.2 live 库逐批清单

```sql
SELECT batch_id, scope, COUNT(*) rows,
       SUM(CASE WHEN enter_value IS NULL AND exit_value IS NULL THEN 1 ELSE 0 END) both_null,
       SUM(CASE WHEN enter_value IS NULL THEN 1 ELSE 0 END) enter_null,
       MIN(n) min_n, MAX(n) max_n, MIN(created_at) first_seen
FROM screen_threshold GROUP BY batch_id, scope
HAVING both_null > 0 ORDER BY batch_id, scope;
```

| batch_id | scope | 行数 | 双 NULL 行 | enter NULL | n | 首次写入 |
|---|---|---|---|---|---|---|
| 2026-11-01 | bond_cash_enhanced | 7 | **7** | 7 | 9 | 2026-11-01 |
| 2026-11-01-v3 | bond_cash_enhanced | 7 | **7** | 7 | 9 | 2026-11-01 |
| 2026-11-01-v4 | bond_cash_enhanced | 7 | **7** | 7 | 9 | 2026-11-01 |
| 2026-11-01b | bond_cash_enhanced | 7 | **7** | 7 | 9 | 2026-11-01 |

**live 库只有这 4 个批次有 NULL，且全部是同一个风格 `bond_cash_enhanced`（n=9 < DYNAMIC_MIN_STYLE_N=15），global scope 全部正常。没有 global 全 NULL 批次。**

### 7.3 备份库（毒化原貌）

```sql
ATTACH 'file:/app/var/db/fundana-backup-20261208T1320.db?mode=ro' AS bk;
SELECT batch_id, scope, COUNT(*) rows, SUM(enter_value IS NULL) enter_null, MIN(n), MAX(n)
FROM bk.screen_threshold GROUP BY batch_id, scope HAVING enter_null>0;
```

| batch_id | scope | 行数 | enter NULL | n | created_at |
|---|---|---|---|---|---|
| 上述 4 个 | bond_cash_enhanced | 7 | 7 | 9 | 2026-11-01 |
| **daily-2026-12-07-v11** | **global** | **7** | **7** | **0** | **2026-12-08T07:32:26+08:00** |

12-07 那批的 7 行 quantile 值齐全（0.55/0.50/0.70/0.85/0.45/0.50/0.50），**只有 enter/exit 是 NULL**——说明分位参数走到了写库那一步，只是母体为空导致 `q()` 全返回 None。screen_batch 行：frozen_at 07:32:26、config_hash `abad5e67…`、screen_contract `screen-bond-v11-2026.12.7`、formula_contract `fundana-risk-2026.11.6`、status `frozen`、baseline_run_id `20261204T213226-screen-238bb0`、anchor_business_date 2026-12-04、note NULL。

### 7.4 这些批次会不会被 load_frozen 选中（实测）

```python
# 在容器内对每个 batch 实跑 load_frozen
load_frozen(conn, batch_id)
```

| batch_id | 返回 | global n | global composite_min | by_style 里的风格 | 空键 |
|---|---|---|---|---|---|
| 2026-11-01 | dict | 2192 | 69.9564 | bond_credit, bond_pure, bond_rate, bond_short | 无 |
| 2026-11-01-v3 | dict | 2206 | 69.9362 | 同上 | 无 |
| 2026-11-01-v4 | dict | 2205 | 69.9463 | 同上 | 无 |
| 2026-11-01b | dict | 2192 | 69.9564 | 同上 | 无 |
| daily-2026-12-07-v11（live） | dict | **2202** | **62.0** | bond_credit, bond_index, bond_pure, bond_rate, bond_short | 无 |

**关键：4 个老批次的 `bond_cash_enhanced` 全部不在 `by_style` 里** —— 被 engine.py:1053-1056 / 1062 的 fallback 守卫整风格剔除（该风格的 7 行 enter/exit 双 NULL → 标记 `fallback="global"` → 不写入返回体）。所以这 4 个批次的空行**读不出来，等于死数据**，只污染 `SELECT *` 类人工查询。

**结论**：现有毒化数据**不会被 load_frozen 选中**。12-07 的 global 全 NULL 批次在 live 库已被 13:27 覆盖，只在备份库里存在；若当时未被覆盖，`1069-1071` 的 `global enter 全空 → return None` 守卫也会挡住它（复现脚本 case 6 实测：`[all_null_n0] loaded=false`、`[all_null_n120] loaded=false`）。

---

## 8. Q8：fund_metric 结构与 PIT 结论

### 8.1 表结构

```sql
PRAGMA table_info(fund_metric);
PRAGMA index_list(fund_metric);
```

| pk | 列 | 类型 | 说明 |
|---|---|---|---|
| **1** | fcode | TEXT | 基金代码 |
| **2** | period_days | INTEGER | 指标窗口（7/30/90/180/365/730/1095/1460/1825） |
| **3** | formula_contract | TEXT | 公式契约（fundana-risk-2026.11.4/.5/.6） |
| — | start_date / end_date | TEXT | 窗口起止（**end_date 就是数据截止日，没有 as_of 列**） |
| — | n_obs / years / min_points_used | — | 样本 |
| — | total_return_pct / annual_dec / vol_dec / positive_ratio_pct / non_negative_ratio_pct | — | 收益与风险 |
| — | mdd_dec / dd_duration_obs / sharpe / sharpe_t / sortino / calmar_dec / var95_dec / cvar5_dec | — | 风险调整 |
| — | raw_sharpe / raw_sortino / raw_calmar / *_cap_hit | — | 封顶前值 |
| — | median_gap_days / p75_gap_days / flat_ratio_pct | — | 数据质量（screener 直接读，engine.py:256/258） |
| — | undefined_reasons_json / computed_at / nav_sig | — | 元数据 |

索引：
- `sqlite_autoindex_fund_metric_1` —— PK(fcode, period_days, formula_contract)
- `idx_fund_metric_contract_period` —— 非唯一，`(formula_contract, period_days)`

**没有 as_of / business_date 列，也没有任何唯一键包含日期** ⇒ 每个 (fcode, period_days, formula_contract) 只有**一行**，即"最新一期"。

### 8.2 行数与覆盖

| 维度 | 值 |
|---|---|
| 总行数 | **218052** |
| 基金数 | 8116 |
| 契约数 | 3 |
| .11.4 | 72387 行 / 8043 只 |
| .11.5 | 72621 行 / 8069 只 |
| .11.6 | 73044 行 / 8116 只 |
| period_days | 9 个，各 24228 行 |
| max(end_date) | 全部周期均为 **2026-12-07** |
| min(end_date) | 7d→2026-10-28、30d→10-16、90d→09-01、180d→07-10、365d→2025-12-17、730d→2025-09-17、1095d→2023-12-18、1460d→2023-04-06、1825d→2021-11-24 |

**单行覆盖的直接证明**：

```sql
SELECT COUNT(*) FROM (
  SELECT fcode, period_days, formula_contract FROM fund_metric
  GROUP BY 1,2,3 HAVING COUNT(*) > 1);
-- → 0
```

### 8.3 历史 as_of 查询会拿到未来数据（实测）

```sql
SELECT
  SUM(CASE WHEN end_date > :as_of THEN 1 ELSE 0 END) AS ahead_rows,
  SUM(CASE WHEN end_date <= :as_of THEN 1 ELSE 0 END) AS ok_rows
FROM fund_metric
WHERE period_days = 365 AND formula_contract = 'fundana-risk-2026.11.6';
```

| as_of | end_date > as_of（未来行） | end_date <= as_of（可用行） |
|---|---|---|
| 2026-11-20 | **7996 / 8116** | 92 |
| 2026-11-27 | 7996 | 92 |
| 2026-12-01 | 7987 | 101 |
| 2026-12-04 | 7494 | 594 |
| 2026-12-07 | **0** | 8088 |

⇒ 用 as_of=2026-11-20 去筛选，**98.5% 的基金指标其实是 11-20 之后才有的数据**（最远到 12-07）。若不加 `end_date <= as_of` 过滤，等于用未来 17 天的表现决定 11-20 该买什么。

单点抽样（fcode 003358，period 365，.11.6）：`end_date=2026-12-07`，annual_dec=0.0474351391332446，sharpe=2.197420128821288，computed_at=2026-12-08T13:25:26+08:00。任何 as_of ≤ 2026-12-07 的查询都会读到这一行。

### 8.4 两条结论必须分开说

**① 本轮"指标日期与筛选日期一致"已修** —— 证据：

```python
freshness.py:201-203
"SELECT m.fcode,
        MAX(CASE WHEN m.end_date<=? THEN m.end_date END) AS ed,
        SUM(CASE WHEN m.end_date>? THEN 1 ELSE 0 END) AS ahead
   FROM fund_metric m WHERE m.period_days=? AND m.end_date IS NOT NULL ... GROUP BY m.fcode"
freshness.py:256  out["lookahead_rows"] = ...
freshness.py:309-310  metric_max_date > as_of → warnings.append("metric_lookahead")
```

`metric_coverage(conn, "2026-11-20", formula_contract="fundana-risk-2026.11.6")` 实测返回 `lookahead_rows=7996`、`missing=7957`、`by_end_date=[["2026-11-20", 2]]` —— 上界生效，且把"有多少行在偷看未来"量化出来了。engine.py:244-253 的 `metric_lookahead` 硬门据此把 stale_days<0 的基金踢出 L1（07:32 那轮就是这么归零的）。

**② 完整 PIT 历史版本能力仍未实现** —— 三条证据：
- `fund_metric` 无 as_of 列，PK 不含日期，同键多行组数=0（`8.2`）。
- screener 的指标加载 `engine.py:112-114` 是 `"SELECT * FROM fund_metric WHERE formula_contract=? ORDER BY fcode, period_days"`，**没有 end_date<=as_of 过滤**；as_of 只在 `engine.py:1193` 算出来用于 freshness 与 base_gate，不参与指标选取。
- `fund_metric_daily` 表（0042_metric_daily.sql，PK(fcode, as_of, period_days, formula_contract)）已存在且有 **291528 行 / 12 个 as_of（2026-11-20 … 2026-12-07）**，但全仓 grep 只命中写端 `metrics/engine.py:50` 与 `:163-180`，**读端为零 —— screener 完全不读这张表**。

⇒ 现状是"**只能保留每只基金最新一期**"：能防住"用未来数据筛今天"，但**无法回答"11-20 那天用当时的指标会选出什么"**。回测/复盘/申诉核查都做不了。

### 8.5 若要支持历史筛选，最小表结构变更建议（未实施）

| 方案 | 变更 | 代价 | 评价 |
|---|---|---|---|
| **A（推荐）** | 把 screener 切到 `fund_metric_daily`：①补 period 30/180/1825 的快照写入；②`ALTER TABLE fund_metric_daily ADD COLUMN end_date TEXT / dd_duration_obs / median_gap_days / p75_gap_days / min_points_used / var95_dec / cvar5_dec / sharpe_t`；③建 `idx_fmd_asof_contract(as_of, formula_contract, period_days)`；④`_load_candidates` 改为按 `as_of=?` 取 | 快照写入量 ×4 周期；已有表复用，不动 fund_metric | 表结构已具备 PIT 语义（as_of 在 PK 里），是唯一"真 PIT"路径 |
| B | 给 `fund_metric` 加 `as_of` 并重建 PK 为 `(fcode, as_of, period_days, formula_contract)` | 8116 只 × 9 周期 × 250 交易日 ≈ **1800 万行/年** | 单表膨胀 80 倍，不推荐 |
| C（零表变更） | 只在 `_load_candidates` 的 SQL 加 `AND end_date <= :as_of` | 无 DDL | 只防未来数据，**PIT 仍缺**（历史日只能拿到"最新且不晚于该日"的一期，跨期不可回溯）。可作为 A 落地前的止血 |

---

## 9. 附录

### 9.1 脚本清单（全部只读，位于 audit/2026-12-api-audit/stage4/）

| 文件 | 作用 |
|---|---|
| `threshold_repro.py` | **Q2 最小复现**：:memory: 建表 + 9 段用例（空母体 / 全量 / 缺 fee / 缺 composite / 全 NULL n=0 / 全 NULL n>0 / n=1 / 风格 fallback / 全 NULL n=100），跑通 usable→freeze→load→apply_dynamic→gate 全链路 |
| `threshold_probe.py` | 表清单 + 57 批概要 |
| `threshold_probe2.py` | 每批空值统计（live） |
| `threshold_probe3.py` | 12-07 明细 + 关联 run |
| `threshold_probe4.py` | screen_run 列 + 12-08 两个 run + 2026-11-01 明细 |
| `threshold_probe5.py` | 备份库毒化原貌 |
| `threshold_probe6.py` | batch_id ↔ business_date 统计 |
| `threshold_probe7.py` | config_hash 对比 + fund_metric 结构 |
| `threshold_probe8.py` | lookahead 实测 + fund_metric_daily |
| `threshold_probe9.py` | fund_metric_daily 覆盖与写端定位 |
| `threshold_probe10.py` | freshness_json 字段核对 |
| `threshold_probe11.py` | 空批次逐批 + load_frozen 实跑 |

复现命令（只读）：

```bash
cd C:/Users/nick/Documents/fund/fund
docker compose exec -T api python - < audit/2026-12-api-audit/stage4/threshold_repro.py
docker compose exec -T api python - < audit/2026-12-api-audit/stage4/threshold_probe11.py
```

### 9.2 遗留问题（按严重度）

1. **usable_thresholds 被元数据键架空**（高）：`composite_floor` / `style_floor` / `dynamic_inactive` 恒非 None，使"任一非空"永远成立。应改成"7 个阈值键里至少 N 个非 None"，或直接对 `_QUANTILE_BY_KEY` 的键集合做 `all(...)`。
2. **k=5 静默吞掉缺失维**（高）：缺 fee 时 5% 成本的基金照常入选。应在 `dynamic_binding` 里对 `threshold_unavailable` 计数设门禁（如 >0 就 warnings、>1 就 fail）。
3. **freeze_skipped 不落库**（中）：`screen_run` 无 notes 列，`empty_mother` 只在返回体里。建议加 `screen_run.freeze_skipped TEXT` 或写进 `freshness_json`。
4. **screen_batch.config_hash 不更新**（中）：4 个批次已出现批次行 hash 与 run hash 脱钩。修法：DO UPDATE 加 `config_hash = excluded.config_hash`，或给 `screen_threshold` 加 `run_id` 列。
5. **global 缺最小样本量下限**（中）：n=1 也 usable。建议加 `MIN_GLOBAL_N`（如 200），低于则 `freeze_skipped="small_mother"`。
6. **4 个老批次的空行待清理**（低）：`2026-11-01 / -v3 / -v4 / 2026-11-01b` 的 `bond_cash_enhanced` 各 7 行全 NULL。读路径已被 fallback 守卫挡住，但会污染人工 SQL。建议保留（历史证据）而非删除。
7. **fund_metric 无 PIT 历史版本**（高，见 8.5 方案 A）。

### 9.3 审计边界

- 未修改任何业务代码、未写生产库、未重启容器；所有脚本均以 `sqlite3.connect("file:/app/var/db/fundana.db?mode=ro", uri=True)` + `PRAGMA query_only=ON` 打开。
- 备份库 `fundana-backup-20261208T1320.db` 同样以只读 URI 挂载查询。
- `threshold_repro.py` 全程 `:memory:`，不接触生产文件。

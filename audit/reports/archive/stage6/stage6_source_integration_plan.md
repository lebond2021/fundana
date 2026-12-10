# Stage 6 多数据源接入方案（stage6_source_integration_plan）

修订：2026-12-09 Stage 6.1（按 m07700 的批准范围重写；旧版"不同 vendor 即独立跨源"的口径已废弃）
状态：**隔离研究与开发**。未部署、未改生产配置、未迁移生产库、未写 canonical NAV。

## 1. 目标与边界

### 1.1 目标
1. 为正式净值增加**真实独立**的获取渠道，而不是同一上游的第二个域名。
2. 用官方披露渠道（EID）建立争议裁判与周期抽样，而不是用它覆盖 canonical。
3. 用腾讯长历史补齐**经确认的真实历史缺口**。
4. 把缺口队列从"配额被当日缺口吃满"改成按披露节奏调度的公平队列。
5. 把"同一净值日重复发布"改成两层判定（采集前口径 + 采集后实质变化）。

### 1.2 非目标（继续冻结）
F-29 备份性能、Docker Desktop 无人值守、完整历史 PIT 数据建设、EM-03 盘中估值、主动债基自建估值、非必要筛选策略调整、任何生产部署与迁移。

### 1.3 硬边界
- 新源第一阶段**只进影子库**（`shadow.db`），不写 `fund_nav_daily`。
- `require_cross_source` 生产配置保持不变（当前 false）。
- 生产 90% 覆盖率门槛不变；披露日历口径只影子计算。
- 正式净值与估值严格隔离：`value_kind != official_nav` 的观测在链上直接拒绝。

## 2. 现状与差距

| 现状 | 差距 |
|---|---|
| 生产 registry 18 个源，全为东财/蛋卷系 | 无独立上游；跨源校验里混着同供应商对 |
| `pair_kind_of` 按 vendor 字面量判 cross_source | 不同 vendor ≠ 独立；同 vendor 不同接口被当独立 |
| `nav_obs` 主键 `(code, vendor, nav_date)` + INSERT OR REPLACE | 覆盖历史、无采集身份、同 vendor 不同 source_id 互相吞证据 |
| `dj_nav` 只取第一页 | 213907 需 26 页、213007 需 226 页，第一页拿不到完整历史 |
| `take_gaps` 单一 ORDER BY + limit 500 | 当日缺口吃满配额，historical_gap 永久饥饿 |
| controlled_skip 只看净值日 | 同日重跑无实质变化也发布新 generation（F-30） |
| 披露节奏全按"每日应披露" | 331 只周更基金的非披露日被当缺口 |

## 3. 统一数据契约

### 3.1 观测对象（`fund/fundana/source6/contracts.py`，PARSER_VERSION=stage6-2）
字段：`vendor / source_id / code / nav_date / observed_at / raw_sha256 / nav_kind(unit_nav|money_market) / unit_nav / acc_nav / gain_per / growth_pct / upstream_date / share_class / name / parser_version / date_evidence / is_official / is_refetch / quality / value_kind / extras`。

强校验（`__post_init__`）：
- `code` 6 位数字；`nav_date` 必须经 `norm_date` 归一；`unit_nav > 0`（货币基金走 `gain_per`）。
- `date_evidence ∈ {official_business_date, upstream_business_date, third_party_business_date, numeric_match_only, none}`。
- `quality ∈ {ok, suspect_date, stale, partial, not_comparable}`；`upstream_date != nav_date` 时 `quality` 不得为 `ok`。
- `value_kind ∈ {official_nav, intraday_estimate, unknown}`；**与 `is_official` 正交**（官方源也能发估值）。
- `unit_nav/acc_nav/gain_per` 拒绝 NaN / Infinity；`raw_sha256` 必须 64 位十六进制。

### 3.2 日期证据等级
| 等级 | 含义 | 能否判 confirmed |
|---|---|---|
| official_business_date | 官方披露的业务日期 | 可（配合官方源） |
| upstream_business_date | 上游自报日期（如原始响应里的日期字段） | 可 |
| third_party_business_date | 第三方库给出的日期 | 可（作为佐证） |
| numeric_match_only | 仅数值命中另一日期 | **不可，只能 suspected** |
| none | 无日期 | 不可 |

生产实测：12-08 快照 30,099 行里，值在库内命中 1 个日期 5,276、2 个 1,952、3 个 580、≥4 个 463 → 数值命中不唯一，不能当硬证据。

### 3.3 观测身份与不可变性（`source6/obslog.py`）
- `nav_obs_v2`：主键 `obs_id = sha256(source_id|code|nav_date|nav_kind|unit|acc|gain|upstream_date|raw_sha256|parser_version|is_official|is_refetch)`，**只追加**。
- `fetch_event`：每次请求一行（含 run_id / batch_id / observed_at / http 状态 / 字节数），重取不覆盖原采集身份。
- 视图 `nav_obs_latest`：按 `(source_id, code, nav_date)` 取最后一行，供"最新视图"读取。
- 数值以十进制字符串存（`Decimal.normalize`），`_dec` 拒绝 NaN / Infinity / 非正数。
- 旧 `nav_obs` 表保留为"最新视图"，历史日志在 v2 —— 满足"最新视图与历史记录分离"，不重构生产库。

### 3.4 落库契约（防 F-24 复现）
同一响应绑定的关键字段（code / nav_date / unit_nav / acc_nav / raw_sha256 / observed_at / source_id）必须**原子一致**写入；不同日期数值相等不得认定为同日一致。

## 4. 各源角色与接入方案

### 4.1 EID-01（证监会官方披露）—— 双通道，永久 ARBITER_ONLY
- **Arbiter 通道**：商业源同日真冲突时按需查询，复用已批准容差 `approved_tolerance()`（取 `cross.DEFAULT_NAV_ABS_STRICT = 0.0005`，可由 `field_policy.tolerances.nav_abs_strict` 覆盖），**不另设裁判触发阈值**。
- **Audit Sampling 通道**：无冲突也按类型/规模/生命周期/缺口风险分层抽样，目标 200 只，结合 6 秒间隔、缓存与预算轮换（`sampling.py`：`stratified_sample` + `rotation_slice` + `EidBudget`）。
- 两通道批次身份不同：`arbiter-<run_id>` / `audit_sample-<run_id>`。
- 局限（实测）：仅 HTTP（https 握手失败）、无披露时刻字段、iTotalRecords 只覆盖窗口内 12 条 → 不覆盖 canonical，缺失/超时/日期不可定 → 保持 `unresolved`。

### 4.2 TX-01 / TX-02（腾讯最新净值）—— 主源备用
- 只在主源失败（超时/限流/过期/缺只）时查询，**不以当日增量作为唯一验收指标**。
- 批量 40 只/请求，单只 85–90B，340–600ms；单行日期为空或净值≤0 只跳过该行。
- 备用通道不能发现"主源正常数据"的冲突 → 必须另保留独立抽样路径（EID Audit Sampling）。

### 4.3 TX-03（腾讯按年历史）—— 历史回补
- 只对**经确认的真实历史缺口**、新基金历史、主源历史采集失败场景使用；不做全市场重复下载。
- 覆盖自 2013-07-22，单只 112–133KB、520–650ms；无增长率、未复权。
- 已测 48 个缺口日期覆盖 0 → 说明"缺口主因是披露节奏"而非渠道缺失（与披露日历结论一致）。

### 4.4 DJ-03（蛋卷）—— 已在生产，补分页
- 分页参数显式 `size=1000`；停止条件 empty_page / repeated_page / reached_total / max_pages(40) / error；同日重复以后出现者覆盖并计 `revisions`。
- 后端份额逐只核验结论：5 只中仅 213907 有真实数据（508 行），**不得复制前端份额数据**（覆盖/身份/计量/无兜底四条理由见 validation §6）。
- 213907 入池前需确认其份额身份与 `fd_status=12`（后端收费已终止）的处置口径。

### 4.5 份额身份
`code` 只表示"某份额"，不是"某基金"。同一基金的前端/后端份额各自独立成行，指标与榜单按份额计量，不允许跨份额复制。

## 5. 依赖顺序

| 阶段 | 内容 | 依赖 | 状态 |
|---|---|---|---|
| S1 | 契约 + 观测日志 + 影子库 | — | 已完成（隔离） |
| S2 | 缺口公平调度 + 披露日历 | S1 | 已完成（隔离库验证） |
| S3 | DJ-03 分页 + 后端份额核验 | S1 | 已完成（核验） |
| S4 | EID 双通道 + 200 只轮换抽样 | S1、S2 | 通道与预算已实现；200 只全量轮换未跑满 |
| S5 | TX-01 备用接线 + 故障切换 | S1 | 链层已完成；生产接线未做（本轮不批准） |
| S6 | F-30 两层判定 | 现有 publish | 已完成（隔离 + 单测） |
| S7 | 生产接入（需用户批准） | S1–S6 + 第五阶段三交易日 | **未申请** |

## 6. 复用现有模块（禁止重复建设）

| 需求 | 复用 |
|---|---|
| 源登记与上游声明 | `config/source_registry.yaml` |
| 字段语义与容差 | `config/field_policy.yaml`、`validate/cross.py` |
| 供应商级健康 | `source_state` + `data_health.py` |
| 原始证据 | `raw_object`（sha256 去重）+ `obslog.fetch_event`（采集事件） |
| 校验批次 | `validation_batch`（新源批次 kind 复用，不新建表） |
| 运行上下文 | `run_context_v2` |
| 发布一致性 | `publish/guard.py` + `publish/verify.py` |

## 7. 风险与对策

| 风险 | 对策 |
|---|---|
| 把同上游当独立跨源 | 五级分类 + `CROSS_SOURCE_MIN_RANK`；健康页分列"不同供应商覆盖"与"已确认独立覆盖" |
| 用估值冒充正式净值 | `value_kind` 硬校验 + 链上拒绝 |
| 备用源滞后被当"未披露" | 归 `stale`/备用滞后，报告禁用"未披露"表述 |
| 观测被覆盖导致证据丢失 | `nav_obs_v2` 只追加 + `fetch_event` |
| 披露日历误判导致真实缺口被跳过 | 只认"末尾连续周更 + 稳定星期几"；不满足回落 daily/irregular；unknown 不排除 |
| 回补污染指标 | 补行即触发全周期重算（`metrics/engine.py:33 nav_signature`），需在隔离库验证 |
| 许可不明 | 接入前必须明确合规边界；UNKNOWN 期间只做影子 |

## 8. 开关、禁用与回滚

- 开关：每源独立 `enabled` + `role`（arbiter / backup / backfill / shadow）；关闭即停后续采集。
- 影子模式：`shadow_only=true` 时只写 `shadow.db`，不触 canonical。
- 回滚分层：
  1. 影子/EID 证据 → 关通道，无数据库影响。
  2. 备用源进入 canonical → 按 `(code, nav_date, source_id, obs_id)` 定位受影响净值 → 重新融合 → 指标重算 → 受影响 publication 重发（向前重发，不删历史）。
  3. 任何模式都不删 publication / revision / raw_object。
- 需在隔离库演练：关闭备用源 → 重融合 → 指标重算 → `verify --db` 通过。

## 9. 待确认（阻塞 S7）

1. 213907 这类"后端收费已终止"的份额是否入应披露池；若入，是否单列榜单族。
2. EID 抽样 200 只的轮换周期（当前建议每交易日 40 只、5 轮覆盖一轮）。
3. 许可 UNKNOWN 的接口在影子期的最长保留时限。
4. 备用源进入 canonical 的准入线（同日一致率、覆盖率增量、滞后率阈值）。
5. 披露日历口径是否进入 freshness 告警（当前只影子）。

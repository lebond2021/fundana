# Stage 6.6 审计报告（自主交付 · 故障修复上线 · 指标恢复 · 多源试点 · 资源治理）

- 任务来源：用户 m13154（2026-12-10 10:26 +08:00），19 节，条件部署授权 + 8 项判定
- 执行窗口：2026-12-10 10:27 → 13:05（+08:00，逐处标注实际时刻）
- 仓库：`C:/Users/nick/Documents/fund/fund`，分支 `main`，HEAD `e2183c35022b3f881f68097f5d922fa2a5430cb6`
- 生产：`fundana:1.0.3`（= rc38 `sha256:709bc96031de924023e8d97337f215b7e2e6371ba4345a868091799fd5a09b1d`），schema 0055，generation 96
- **本轮生产变更：已执行**（迁移 0050→0055、切换镜像 1.0.2→1.0.3、指标重建、scheduler 重启）

> 三态口径（沿用 m11498 §四）：`代码实现` = 工作树/镜像代码；`隔离验证` = 副本卷内证据；`生产生效` = 生产容器实际行为。三者分开记，不合并。

---

## 0. 判定摘要

| 判定项 | 结果 | 依据 |
| --- | --- | --- |
| Git | **COMMITTED / PUSH BLOCKED** | 5 个提交落本地，`git push` 无凭据（§1.2） |
| Production | **DEPLOYED** | 1.0.3 双容器 healthy，迁移 0055，verify --db ok（§3） |
| Date Integrity | **PARTIAL** | 12-09 行级证据 `flat_unproven` 归零，但 57 行 legacy NULL 未回溯（§6） |
| Metric Integrity | **PARTIAL** | 污染已重建修复（12-08 70,416 行），但历史 PIT 仍不可验证（§4） |
| Backup & Restore | **PASS** | 迁移前状态包 8.16GB 含 raw，verify ok，恢复卷启动 API 8 接口通过（§8） |
| Source Pilot | **PARTIAL** | DJ 文件级证据通过但无法补当日缺口；TX 已能证实 2,302 条当日披露；均未开启生产写 canonical（§9） |
| Resource Governance | **PASS** | 卷 218GB→42.8GB、镜像 45→18、缓存 32.6GB→15GB（§11） |
| Natural Window Acceptance | **1/3 交易日（重新起算）** | 12-10 07:30 漏跑（宿主未运行）、12-10 21:30 起为观察窗口（§10） |

---

## 1. 本轮执行总览

### 1.1 提交（本地）

| commit | 内容 |
| --- | --- |
| `20d8b3a` | chore(deploy): compose/Docker/Windows 启动器、忽略规则与文档同步 |
| `680be58` | feat(core): 日期证据、发布门禁、指标失效与多源融合（迁移 0041-0055） |
| `f38d785` | test: 阶段四至六回归用例 |
| `3ceb521` | docs(audit): 阶段四至六审计报告与结构化结果 |
| `1cbb56e` | fix(core): 覆盖率口径回到应披露池全量、未证实净值复核与指标重建（P0-1..P0-3） |
| `1c9751f` | fix(core): 选日与发布资格分离（P0-1） |
| `ddae3dd` | fix(core): TX 批量复核源与 resolve-nav 数量参数（P0-2 补强） |
| `e7e5885` | feat(nav): raw 文件级证据核对 + compose 默认镜像升到 1.0.3 |
| `e2183c3` | fix(metrics): NULL date_evidence 的历史行不能被当作未证实滤掉 |

工作树在本轮结束时除 `audit/2026-12-api-audit/stage66/` 新增证据文件外无未提交代码。

### 1.2 push 状态：BLOCKED

```
$ git push origin main
error: failed to execute prompt script (exit code 1)
fatal: could not read Username for 'https://github.com': No such file or directory
$ ssh -T git@github.com
git@github.com: Permission denied (publickey).
```

远程为 `https://github.com/DaDaDa12138/fund-lite.git`；本机无该远程的 https 凭据，`~/.ssh` 内只有一把局域网用途的 `id_ed25519_codex_lan_192_168_0_41`。**不虚构 push 成功**，本地提交完整可推送。

### 1.3 环境盘点（10:27–10:33）

| 项 | 事实 |
| --- | --- |
| 宿主 | 16 逻辑核 / 内存 29,437MB（可用 13,277MB）/ C: 953G（当时可用 443G） |
| Docker | 容器 6、镜像 44（11.43GB）、卷 84（201.7GB，可回收 166.2GB）、构建缓存 30.37GB |
| 生产容器 | `fundana-api` / `fundana-scheduler` 均 rc13，Up 2h；scheduler unhealthy（21:30 失败轮遗留 FailingStreak） |
| audit 目录 | 7.9GB，其中 `stage65/bk_conc` 备份演练产物 7.7GB（已在 .gitignore，随资源治理删除） |

---

## 2. 部署前生产基线（11:35 只读）

| 项 | 值 |
| --- | --- |
| schema | `0050_publication_recovery.sql`，75 表 |
| publication | 95 行；最新 gen 96 `25b882d696c04f74851e5d525a0e75fa` / run `20261209T073753-screen-a6bbca` / nav=metric 2026-12-08 / committed |
| 净值 | 10,452,044 行；12-09 = 7,815；12-08 = 7,781 |
| 当前指标 | 220,554 行 / 8,394 只；**end_date 12-04 = 74,331、12-08 = 9**（污染） |
| 基金 | 9,215 |
| 缺口 | 未解决 3,377（生产无 `gap_state` 列，0051 未迁移） |
| 锁 | `daily_lock` fence 4，run `20261210T080034-daily-68287f`，已释放 |
| 今日 run | 1 条：08:00 catch-up，skipped `no_new_effective_date` |

**12-10 07:30 窗口漏跑**：宿主/Docker 未运行（F-21），08:00:31 启动后 catch-up 补跑，08:00:34→08:05:02，skipped。原因链：12-09 覆盖 7,815/8,742 = 89.40% < 90% → rc13 退回 12-04（95.08%）→ as_of ≤ prev_effective → 跳过。与 12-09 21:30 同根因（F-37），表现从 failed 变 skipped。

---

## 3. 状态包、迁移与镜像切换

### 3.1 迁移前完整状态包（P0-4 / §九.6）

| 项 | 值 |
| --- | --- |
| 目录 | `backups/prod-pre103/20261210T115624-pre-1.0.3` |
| 工具 | rc37 `python -m fundana backup --include-raw`（生产卷**只读**挂载） |
| 耗时 | **1,380.2s** |
| 体积 | **8,162,956,038B** |
| artifacts | fundana.db 7,821,189,120 / reports.tar.gz 58,750,075 / state.tar.gz 176,263,480 / raw.tar.gz 106,732,417 / config 3 件 |
| db facts | schema 0050 / gen 96 / nav_as_of 2026-12-09 / funds 9,215 / quick_check ok |
| reports↔DB | reports gen 96 = db gen 96（一致） |
| `verify` | **ok=true，problems=[]**（逐文件 size+sha256，读回约 13 分钟） |
| 保护 | `touch PROTECTED`，不参与 prune |

### 3.2 迁移（`bootstrap --verify-config --migrate`）

applied：`0051_gap_schedule_state.sql`、`0052_gap_evidence.sql`、`0053_nav_date_evidence.sql`、`0054_metric_invalidation.sql`、`0055_nav_fusion_retraction.sql`（5 个文件，均为单文件单事务，F-36 机制）。

迁移后：schema **0055**、**78 表**、新增 `fund_metric_invalid` / `fund_nav_retracted` / `fusion_event`、`fund_nav_daily.date_evidence` 存在、`nav_gap_queue` 增 `evidence_level`/`next_check_at`/`recheck_reason`；generation 仍 96、publication 内容未变。

### 3.3 镜像切换

- 打 tag `fundana:1.0.3`（先指 rc37 `a58c28e7`，发现 metrics NULL 缺陷后重指 rc38 `709bc960`）。
- `.env` 持久化 `FUNDANA_IMAGE=fundana:1.0.3` + `FUNDANA_IMAGE_ID=sha256:709bc96…`（不是临时环境变量，重启后仍生效）。
- `docker compose up -d --no-build api` → 验证 → 修指标 → `docker compose up -d --no-build scheduler`。
- 现状：`fundana-api` / `fundana-scheduler` 均 `fundana:1.0.3`、healthy、RestartCount 0。

### 3.4 部署后接口核验

healthz / publications/current / rankings / funds/000003 / universe/coverage / operations/status / research/shadow_rank → **全 200**；`health/daily` 在 scheduler 停止期间 **503**（正确：无心跳即无调度），scheduler 启动后 **200 warn**。`verify --db` → **ok=true**。

---

## 4. 指标污染修复（P0-3）

### 4.1 污染事实（Stage 6.5 已确认，本轮复核一致）

12-09 21:30 事故轮把当前指标集从 12-08 原地改成 12-04：`fund_metric` 12-04 行 4,356 → 74,331（新增键 69,975、共同键业务值变化 3,041）、12-08 行 67,518 → 9。PK 为 `(fcode, period_days, formula_contract)` 无 as_of，`INSERT OR REPLACE` 直接覆盖。

### 4.2 修复路径（F-44 机制，不用手工 UPDATE/DELETE）

`repair-metrics --as-of 2026-12-08` → 逐只 `archive()` 整行搬进 `fund_metric_invalid` → `engine.compute_fund()` 重算 → 算不出就让指标不存在。

| 阶段 | 环境 | 结果 |
| --- | --- | --- |
| 预演 | 隔离卷 s66 | codes 8,405 / archived 217,053 / recomputed 8,394 / failed 0 / no_nav 11 / **73.4s** |
| 生产第一次（rc37） | 生产 | archived 220,554 / recomputed 8,394 / failed 0；**结果 end_date 12-07 = 70,362 → 暴露缺陷** |
| 生产第二次（rc38） | 生产 | archived 75,546 / recomputed 8,394 / failed 0；end_date **12-08 = 70,416** / 12-04 = 4,437 / null 315 |

**暴露的真缺陷**：`metrics/engine.py::load_series` 的 `AND NOT (nav_date=? AND date_evidence IN ('flat_unproven','unproven_no_reference'))` 在 `date_evidence IS NULL` 时整行被三值逻辑滤掉，指标终点退到前一交易日（12-07）。修复为 `COALESCE(date_evidence,'')`，回归用例 `test_stage66.SeriesEvidenceTest.test_legacy_null_evidence_row_is_kept`。**该缺陷只在真实生产数据上暴露，隔离卷因已迁移 0053 后写入而未见**。

### 4.3 修复后状态

- `fund_metric` end_date 12-08 = **70,416**（不再是 9）；12-04 = 4,437（合法：最新净值仍停在 12-04 的周频基金）；null 315。
- `fund_metric_invalid` 累计归档 **296,100** 行（含预演与两次生产修复），历史归档可查。
- 样本 000003 各周期 end_date 与净值一致。
- API `/api/v1/funds/000003` 返回的指标不再是 12-04 回退值。

**残留**：`fund_metric_snapshot`（季度表）与 `fund_metric_daily`（as_of 日表）本轮未重建；完整历史 PIT 仍不可验证（继续暂缓，§17）。

---

## 5. 覆盖率门禁语义（P0-1）与受控发布验证

### 5.1 语义拆分（代码 `fundana/universe.py` / `fundana/daily.py`）

| 概念 | 实现 | 用途 |
| --- | --- | --- |
| 有效净值日（选日） | `_effective(sd_by_date, eligible, need, not_before)` | 只在有历史净值的基金里选日（F-37 保留） |
| 发布资格 | `publish_qualified = full_pct_eff >= need*100` | **全量应披露池** 90% 硬门槛 |
| 诊断口径 | `effective_coverage_pct`（eligible） / `publish_coverage_pct`（全量） | 健康页/API 读前者，门禁读后者 |

`daily.py` 在 runcontext 之后、指标之前判定：`publish_qualified is False` → `deferred_pending_disclosure`（stage 同名，notes 带 `coverage_below_publish_threshold`），**保留当前 publication，不回退旧日期，不进指标/筛选/发布**。

### 5.2 生产实测（部署后无 force daily，12:44:19–12:48:08）

```
status = skipped
reason = coverage_below_publish_threshold
nav_date = 2026-12-09   candidate_nav_as_of = 2026-12-09
candidate_coverage_pct = 89.42     (全量 7,817/8,742)
candidate_coverage_pct_eligible = 93.26
min_coverage_pct = 90.0   published_nav_as_of = 2026-12-08
generation 仍 96，pointer/state 未变
```

即：**Stage 6.4 曾用 eligible 口径让 89.42% 也发布新榜单，本轮已按用户 §七 P0-1 要求恢复全量口径**，数据不足时安全等待披露。

### 5.3 受控发布场景（证明"数据达标时能正常发布"）

隔离卷 s66（生产 0050 副本 → 迁移 0055）先跑无 force daily → `deferred_pending_disclosure`（同上 89.42%），不发布。随后 `fixture_trim.py` 把宇宙裁剪为 12-09 已披露的 7,818 只（`fund` 9,215→7,818），再跑 `daily --business-date 2026-12-09`：

| 项 | 结果 |
| --- | --- |
| 阶段 | **29/29 ok** |
| generation | **97** / publication `ddecaaee135f4b0ab514c02a00f9ed85` / run `20261210T114221-screen-fd4297` |
| 覆盖率 | 100%（7,818/7,818） |
| attempt | 10 committed |
| pointer/state | 同步指向该 revision |
| `verify --db` | ok=true |
| 榜单 | stable 56 / core 38 / core10 10 / watch 59 / locked 9 / rookie 30 |

证据：`audit/2026-12-api-audit/stage66/controlled_publish_result.json`。**该场景只证明链路可用，不改变生产门槛，也不代表生产 12-09 数据达标**。

---

## 6. F-39 未证实日期（P0-2）

### 6.1 代码

| 位置 | 变更 |
| --- | --- |
| `collect.py` | 逐行 `row_date_evidence(unit, base, prev)` → `change` / `flat_unproven` / `unproven_no_reference`；upsert 时 `date_evidence` **只升不降**（`provider_dated`/`prev_pair`/`change` 不被 `flat_unproven` 覆盖） |
| `collect.py` | `showday[0] > business_date` → `future_label` 永不落库；`showday[0] < business_date` 且无参照 → `normal/label_previous_day_unverified`（写过去日期不会伪造未来，但证据标未验证） |
| `metrics/engine.py` | `load_series` 排除 as_of 当天的未证实行（`COALESCE` 修 NULL 三值逻辑） |
| `navresolve.py`（新） | `confirm()` 用腾讯自报日期逐批复核未证实行：供应商日期 == nav_date 且单位净值差 ≤1e-4 → 升为 `provider_dated` |
| `config/source_registry.yaml` | 新增 `tx_nav_batch`（`https://qt.gtimg.cn/?q={codes}`，批量 40 只/请求） |
| `gate.py` | `date_evidence` check：`unproven_ratio > 0.85` block、`> 0.25` warn（阈值由实测 0.3044 标定，不作为"低可信数据可进正式净值"的许可） |

### 6.2 实测（生产，部署后同一轮 daily）

| 项 | 值 |
| --- | --- |
| 12-09 写入 | 7,760 行 |
| `nav_resolve` | candidates 2,302 / requests **58** / resolved **2,302** / date_mismatch 0 / value_mismatch 0 / not_returned 0 |
| 12-09 证据分布（最终） | `change` 5,398 / `provider_dated` 2,362 / `flat_unproven` **0** / legacy NULL 57 |

**结论**：2,302 条"平盘无法辨识"的行，被腾讯自报日期证实全部为 12-09 当日披露（不是陈旧值）——这是对 §五「三连平盘不可辨识」的真实证据，而不是靠调阈值放行。

**残留（PARTIAL 的原因）**：57 行 legacy NULL 证据（0053 迁移前写入）未回溯；`change`/`prev_pair` 仍是间接证据，不是供应商自报日期；批次 `normal` 仍不能逐只证明日期（§5.2 已知边界）。

---

## 7. F-30 跳过判定（P1）

- `publish/signature.py` 两层：第一层输入指纹（净值日/指标日/config_hash/code_version/各榜成员），第二层业务签名。
- `same_day_revisions` 依赖 `fund_nav_revision` 表；查询异常时**不再默认无变化**，改为保守进入计算（本轮复核代码路径，未见静默 skip）。
- 未采用 §七 禁止的"变化基金 <0.5% 即 no_material_change"固定阈值；本轮生产 daily 因覆盖率不足进入 `deferred_pending_disclosure`，未触发跳过判定，故该分支只有隔离证据（s66 第三轮 run3：`publish_skip/no_material_change`）。

---

## 8. 备份与恢复（P0-4）

| 检查 | 结果 |
| --- | --- |
| 含 raw 状态包 | `prod-pre103/20261210T115624-pre-1.0.3`，8.16GB，`--include-raw` |
| 逐文件 size+sha256 | `verify` ok=true，problems=[] |
| DB 完整性 | quick_check ok |
| DB/reports/pointer/state 联合一致 | reports gen 96 = db gen 96；pointer → `runs/20261209T073753-screen-a6bbca/revisions/25b882d696c04f74851e5d525a0e75fa` |
| 卷外 | `out_inside_production_volume=false`（宿主目录） |
| 保护 | PROTECTED 标记，不参与 prune |
| 恢复演练 | 见 §8.1 |

### 8.1 恢复卷与 API 启动（本轮实测）

`backup --restore /backup/20261210T115624-pre-1.0.3 --target /restore` 到新卷 `fundana-s66r`（**必须 `--user 0`**，首次以 10001 运行报 `PermissionError: '/restore/var'`），随后迁移到 0055 并以 1.0.3 启动 API（隔离端口 18093）。

| 项 | 结果 |
| --- | --- |
| restore | ok=true，problems=[]，`restore_s` 477.8 / `db_copy_s` 466.2 / `reports_extract_s` 3.6 / `raw_extract_s` 1.4 |
| 恢复内容 | report_files **8,293**、raw_files **1,862**（106,540,265B） |
| recovery_point | generation 96 / nav_as_of 2026-12-09 / schema 0050 / reports_generation 96 / reports_consistent true |
| 迁移 | applied 0051–0055，表集合与生产**逐名一致（78/78，diff 为空）** |
| API | healthz / publications/current / rankings / funds/000003 / universe/coverage / report/current 全 **200** |
| 内容核对 | publications/current → gen 96 `25b882d6…` / run `20261209T073753-screen-a6bbca`；rankings 50 行；funds/000003 metrics 9 项 |
| 指标状态 | 恢复包为 11:56 状态（指标修复在部署之后），`metric_end_date` 仍 2026-12-04 属**预期**，不代表恢复失败 |

证据：`audit/2026-12-api-audit/stage66/restore_drill_result.json`。演练卷与容器已删除，仅保留证据。

**F-09 复核**：备份与发布交叠时 `create()` 判 `valid=false` 并写 `FAILED_MARKER`；`prune_old`/`latest()` 只认 `is_valid`，失败现场不占保留名额也不被选为恢复点；CLI 不一致自动重试一次仍失败则 rc=1；scheduler 只在 `bcode==0` 时更新 `last_backup_at`。Stage 6.5 的 `raw63` 错配包已标记无效，未被任何恢复路径选中。

**历史缺失**：8,051 个 raw SHA 文件缺失（92.14%）继续单独告警，本轮不重建；新增采集要求"文件存在 + sha 匹配 + fetch_event + parser_version"（`navfusion.raw_evidence` 提供文件级核对）。

---

## 9. 多源试点

### 9.1 DJ-03（蛋卷）

| 项 | 结果 |
| --- | --- |
| 候选 | 4 只（12-08 有、12-09 无） |
| 融合 | inserted **6** 行、skipped_existing 3,810、conflicts **1**（同日值差 >1e-4，未覆盖 canonical） |
| 文件级证据 | `raw_evidence`：2 个 sha、files_found 2、hash_ok 2、row_missing/file_missing/hash_mismatch 全 0 → **ok=true** |
| 语义 | DJ 最新日期仅到 2019/2025 → **无法补当日缺口，只能补历史空洞**；`value==nav` 时 `acc_nav` 置 NULL（不编累计净值） |
| 生产 | **未启用**（未写生产 canonical） |

### 9.2 TX-01（腾讯）

- 已作为 `nav_resolve` 的复核源在生产**只读使用**（不改 canonical 值，只把已写入行的证据级别从"未证实"升为"供应商自报日期"）：58 请求 / 2,302 行全部证实。
- 批量源 `tx_nav_batch`（40 只/请求）修复了"多只代码拼进单只模板"的缺陷（原 60 请求只解析 60 行）。
- 融合补缺能力：s66 上 27 只候选 → inserted 1（其余 26 只当日确实无披露）→ 覆盖率 89.42%→89.43%，说明**剩余缺口是披露节奏，不是渠道缺失**。

### 9.3 EID-01

保持证据级渠道：http-only、无披露时刻、无记录 ≠ 未披露、不自动覆盖 canonical。本轮未扩大抽样（用户 §12.3）。

### 9.4 影子比较质量（§12.4 四项检查）

| 检查 | 结论 |
| --- | --- |
| 是否按目标日取历史 | 已改为"每目标日独立 batch + 按日期精确取值"，不再取首条/最新条 |
| DJ 出现 2022 历史日期的原因 | 该基金在目标日无记录，返回的是**最近一条历史净值**；已在 compare 语义中归入 `date_mismatch`（`direction=shadow_older`），不得当同日比较 |
| 30 条空 items/解析失败 | 分类为 `shadow_missing`（DJ 不覆盖该份额），不是"零冲突即通过" |
| 不可变观测与请求事件 | `nav_obs_v2` 只追加 + `fetch_event`；`nav_obs_latest` 视图取最新 |

---

## 10. 生产运行观察（部署后）

| 时刻 | 事件 |
| --- | --- |
| 12:44:19–12:48:08 | 部署后无 force daily：`deferred_pending_disclosure`（89.42%），gen 96 保留 |
| 12:48 | scheduler 启动，心跳 next_run `2026-12-10T21:30`、last_exit 0 |
| 13:00 | `health/daily` 200 warn；`operations/status` 200；两容器 healthy |
| 21:30 | 待发生（PENDING，由后续真实日志验收） |

**12-10 07:30 窗口**：漏跑（宿主未运行，F-21），catch-up 于 08:00 执行但 skipped —— 该窗口**不计入连续交易日**。新版本的自然窗口验收从 12-10 21:30 起算。

---

## 11. 资源治理

| 指标 | 治理前 | 治理后 | 变化 |
| --- | --- | --- | --- |
| 卷（本项目相关） | 89 个 / 218GB | 58 个 / 42.8GB | −29 个 / −175GB |
| 镜像 | 45 个 / 10.9GB | 18 个 / 9.47GB | −27 个 |
| 构建缓存 | 32.57GB | 15GB | −17.56GB |
| 容器 | 6（4 项目相关） | 5（仅 2 生产） | 删除 iso63-seed / rc37 演练容器 |
| 宿主 C: 可用 | 443G | 427G | 备份占用 8GB |

保留镜像：`fundana:1.0.3`（生产）、`fundana:1.0.3-rc38`（同 ID 候选记录）、`fundana:1.0.2`（rc13 回滚参考）。保留卷：`fundana-var`（15.83GB）、`fundana-reports`（555MB）、`fundana-s66r`（恢复演练，验证后删除）。非本项目资源（`mediadiscover*`、`md-*`）未触碰。

---

## 12. 剩余风险与阻断

| 级别 | 项 | 说明 |
| --- | --- | --- |
| 阻断 | **push 无凭据** | 本地提交完整，需用户提供 https token 或 SSH key |
| P1 | 57 行 legacy NULL 证据 | 0053 前写入的 12-09 行，未回溯证据级别 |
| P1 | 12-09 覆盖率 89.42% | 真实披露不足（周频/稀疏基金），非系统故障；21:30 窗口起观察是否推进 |
| P1 | F-21 Docker Desktop 随登录 | 12-10 07:30 已实证漏跑；修复需系统级改动（用户未授权） |
| P2 | 历史 PIT 不可验证 | `fund_metric_snapshot` 无真实历史，继续暂缓 |
| P2 | `fund_metric_daily` 未重建 | 日表 as_of 12-04 仍有事故轮 25,179 行，读取方需确认是否使用 |
| P2 | 8,051 个 raw SHA 文件缺失 | 历史残留，单独告警，不重建 |

---

## 13. 与用户 22 问的对应

见 `stage6_source_test_results.json` 的 `stage66.answers` 段（逐问 1–22，含单位/分母/时点），本报告不重复。

---

## 14. 历史阶段指针

Stage 6.5 及更早证据保留在 git 提交 `3ceb521` 的同一文件中（本文件为 Stage 6.6 重写版），结构化数据在 `stage6_source_test_results.json` 的 `stage64`/`stage65` 段，逐项缺陷在 `stage5/findings_closure_matrix.md`。

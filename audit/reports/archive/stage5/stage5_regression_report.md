# 第五阶段回归与故障注入报告（stage5_regression_report）

生成时间：2026-12-08 17:20（Asia/Shanghai）
执行环境：宿主工作树 `C:/Users/nick/Documents/fund/fund`，venv `.venv/Scripts/python.exe`（Python 3.12），隔离库/隔离卷，**未连生产库写、未停生产容器**。

## 1. 全量回归

| 项 | 命令 | 结果 |
| --- | --- | --- |
| 全量 | `PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest discover -s tests -t .` | **Ran 1028 tests, OK (skipped=11)，203.0s** |
| 本阶段新增模块 | 上述 9 个模块直接点名运行 | **Ran 142 tests, OK，49.9s** |

`-t .` 必须带：`tests/test_freshness_consistency.py:11` 用了 `from .test_screen import make_cand`，缺 `-t` 会报 `ImportError: attempted relative import with no known parent package`。

**skip 说明**：skipped=11 与第三阶段完全相同，全部是 zstd 命令行相关的环境缺失用例，本轮**未新增任何 skip**，也未降低任何断言。

**与历史基线对比**：第三阶段上线时 907 项；本阶段净增 117 项（新增 142 个用例方法，少量旧用例按新契约改写合并）。

## 2. 新增测试模块清单

| 文件 | 用例数 | 覆盖 |
| --- | --- | --- |
| `tests/test_batch_a.py` | 26 | 批次/date_class/vendor/快照关联/门禁证据 |
| `tests/test_batch_b.py` | 24 | 正式榜空榜判据、阈值可用性、配置绑定 |
| `tests/test_batch_c.py` | 16 | 三池口径、缺口发现、健康页同分母 |
| `tests/test_batch_d.py` | 14 | PIT 证据分级、raw 证据巡检与重取 |
| `tests/test_batch_e.py` | 29 | 备份/校验/恢复、向前重发、锁、调度备份健康 |
| `tests/test_run_snapshot.py` | 9 | 第四阶段 S1–S8 不可变场景重验 |
| `tests/test_validation_batch.py` | 10 | 批次隔离、日期分类、pair_kind 降级 |
| `tests/test_daily_lock.py` | 6 | daily 层互斥（并发/异常/僵尸/长任务） |
| `tests/test_daily_no_force.py` | 8 | 不带 `--force` 的正常分支与跳过原因 |

## 3. 用户 §九 十八条验收要求 → 证据映射

| # | 要求 | 证据 | 状态 |
| --- | --- | --- | --- |
| 1 | 同一业务日多次运行，历史快照不变 | `test_run_snapshot.py` S1（同日两轮两行、各读各的）、S4（旧 context 池成员冻结） | PASS |
| 2 | 成功轮后续失败，已发布上下文仍完整 | S3/S7（`latest_published` 只认 committed）、`test_batch_a` 失败轮不顶替 | PASS |
| 3 | 并发运行不发生数据混搭 | `test_daily_lock.py` 6 项 + `LockTest` 7 项 + S6（`link_context` 独占） | PASS |
| 4 | 本轮门禁只读本轮校验批次 | `test_validation_batch.py::BatchIsolationTest` 4 项（两轮互不 REPLACE、按 batch summarize、`batch_for_run` 严格） | PASS |
| 5 | 日期异常不被 soft 吞掉 | `DateClassTest` 4 项 + 真实回放（3,133 条 soft→confirmed） | PASS |
| 6 | 同源降级不被当独立跨源 | `PairKindTest` 2 项（`em_pzd vs em_lsjz=same_source`、降级后 `cross_source.comparable=0`） | PASS |
| 7 | 旧语义/未知日期不被认定同日 PASS | 迁移回填 398,916 行 `legacy` 不进分母；`summarize` 只认 `date_class='same_day'` | PASS |
| 8 | 全 NULL / 部分 NULL / 低样本阈值不能错误通过 | `TestThresholdAvailability` 4 项 + `load_frozen` 三重毒化防御 | PASS |
| 9 | 非正式榜不能掩盖正式筛选失败 | `TestFormalBoardBlindSpot` 7 项（S4/S5/单榜空/running/lookahead）+ 事故行 `formal=0 → ok=False` | PASS |
| 10 | 新基金及最新净值缺失进入回补 | `DiscoverGapsTest` 5 项（min_on_as_of/historical/never_nav/优先级/退避） | PASS |
| 11 | 数据缺口不因基金池排除而消失 | `ThreePoolTest`（never-had-nav 进分母）+ `gap_stats` 的 `open` 含 `gave_up` | PASS |
| 12 | 历史指标不使用未来信息 | `test_batch_d.py`（`end_date>as_of` 剔除并计 lookahead；历史日 recomputed → block） | PASS |
| 13 | 原始响应缺失不被伪装成正常 | `RawEvidenceTest`（missing/external_file 区分、重取写新 sha 新时间、状态不被覆盖） | PASS |
| 14 | 备份可从卷外独立恢复 | 真实规模演练（22m2s 备份 + 隔离卷恢复）→ 见 `stage5_backup_restore_report.md` | 见备份报告 |
| 15 | 错误发布指针能被联合验证发现 | `VerifyDbTest` 4 项（指针错位/generation 不一致/榜数不符） | PASS |
| 16 | 完整现有回归测试 | 1028 项 OK、skipped=11 不变 | PASS |
| 17 | Gen 94 事故数据的隔离回放 | `replay_final.py`：迁移 0043→0050、复算 17,062 行、逐只矩阵、门禁双 block | PASS |
| 18 | 不带 `--force` 的正常运行分支 | `test_daily_no_force.py` 8 项（force/首次/新有效日/同日跳过/指标落后/无指标/无有效日/阈值可配） | PASS |

## 4. 故障注入与真实拦截

| 注入 | 预期 | 实测 |
| --- | --- | --- |
| 构建上下文混入 `backups/drill/…/fundana.db` | 构建期门禁拦截 | **真实拦下**：`forbidden_suffix_in_image`，构建失败 → 修 `.dockerignore` 后才继续 |
| 篡改备份文件字节 | `verify` 报 sha256 不符 | `BackupTest` 通过（tamper → problems 非空） |
| 备份落到生产卷内 | `out_inside_production_volume=true` + problems | `BackupTest` 通过 |
| 只改指针不改 state/DB | `pointer_vs_state`/计数不符 | `VerifyDbTest` 通过 |
| 向前重发时删历史行/改 generation 号 | 拒发并记 `history_rows_removed_or_modified`/`history_generation_reused` | `RecoveryTest` 通过 |
| 崩溃残留锁（心跳 2h 前，ttl=60） | 被 steal 且事件留痕 | `test_daily_lock` 通过；别宿主"新鲜心跳"不抢 |
| 长任务运行中被抢锁 | 不被回收 | `LockTest` 通过（心跳续期 + `status` 暴露 run_id） |
| 同日两轮校验 | 互不覆盖、旧批次值不变 | `BatchIsolationTest` 通过 |
| 蛋卷失败降级 `em_lsjz` | `pair_kind=same_source` | `PairKindTest` 通过 |
| 空母体固化阈值 | 不再写成可用批次 | `TestThresholdAvailability` + `record_freeze_skipped` |

## 5. 隔离回放（Gen 94 事故数据）

详见 `stage5_migration_validation.md` §4–§6。要点：

- 0043 → 0050 一次迁移成功（7 个迁移、约 2 s）；
- 用生产 12-08 快照（30,099 行）+ 生产净值重算，得到批次 `daily-d4d0b1bf0d34f51f`（17,062 行）；
- 逐只：soft 3,136 → 3,133 条改判 `date_shift_confirmed`、3 条仍 soft；`date_issue` 3,302/8,703 = **37.94%**（旧口径 1.94%）；
- 事故运行在新门禁下 `ok=False`：`as_of_mismatch` + `empty_boards(formal=0)`；
- 旧口径 `summarize(business_date='2026-12-07')` 在该库 total=0 —— 证明第四阶段看到的"24 行"在事故当时不存在。

## 6. 环境与未覆盖项

- **未覆盖（PENDING，需部署后真实记录）**：21:30 与次日 07:30 两个自然调度窗口、连续三个交易日、生产卷上的真实备份/恢复。
- **未覆盖（BLOCKED，基础设施）**：无人登录状态下的自动运行（Docker Desktop 引擎随用户登录启动，F-21 DEFERRED）。
- **未覆盖（DECISION）**：是否重发 generation 94（新门禁对它有 block）；生产迁移尚未批准。
- 回放与演练全部在隔离卷进行：`fundana-drill`（备份演练）、`fundana-drill2`（迁移回放）、`fundana-restore`（恢复演练）。

---

## 附录 S5.1：Stage 5.1 最终状态校正（2026-12-08 22:55 追加）

本文件正文是 Stage 5 交付时的记录，下列数字已被 Stage 5.1 覆盖，阅读时以本附录为准：

| 项 | 正文（Stage 5） | 最终状态（Stage 5.1） |
| --- | --- | --- |
| 最终候选镜像 | `fundana:1.0.2-rc5` `sha256:6929822e…` | **`fundana:1.0.2-rc11` `sha256:ca932c0eecec8f3dab714302ca1d9b7feff6b18d212cf6e16a9a4f73d545a3eb`** |
| 全量回归 | 1,028 项 OK（skipped 11），203.0s | **1,044 收集 / 11 跳过 / 1,033 执行全 OK**（193.587s）；镜像内 1,044 / 12 跳过 / 1,032 全 OK |
| 新增缺陷 | — | **F-24 采集 upsert 漏 `nav_date_md`、F-25 日期证据分级、F-26 `publication.context_id`、F-27 心跳第二连接致 WAL 快照失效**（累计 27 项：FIXED 26 / DEFERRED 1） |
| 日期异常率 | 37.94%（3,302/8,703） | **0.98%（85/8,703）**；37.608%（3,273/8,703）是 F-24 修复前的口径，根因是我方写旧日期，不是供应商错位 |
| 备份耗时 | 22m2s（错配体）/ 21m40s（一致体） | 生产 G1 状态包 **23m7.5s / 7,621,335,629B**（`verify ok=true`） |
| 迁移验证 | 0043→0050 | 另有**真实生产 0045→0050**：2.06s、幂等、quick_check ok、行数不变、`verify --db ok=true` |
| 发布能力证据 | 仅回放 | **隔离真实数据无 `--force` 端到端发布 gen 95**（250.3s，门禁 blocks=[]） |
| 结论 | CONDITIONAL GO | **GO**（G1–G7 全通过，见 `stage5_final_readiness.md`） |

另：`FIXED` 只表示"代码已改 + 隔离验证通过"，不代表生产已生效；三态记录见 `findings_closure_matrix.md`。


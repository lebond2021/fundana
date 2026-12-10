# Stage 6.1 §十二 隔离集成测试报告

- 日期：2026-12-09
- 环境：本机 Docker 29.9.3 / MSYS bash；隔离卷 `fundana-iso61`（var）与 `fundana-iso61-reports`（reports），测试后已删除
- 生产容器 `fundana-api` / `fundana-scheduler` 与生产卷 `fundana-var` / `fundana-reports` 全程未启动、未停止、未写入
- 结果文件：`audit/2026-12-api-audit/stage6/isolation_integration_result.json`（本报告所有数字均取自该文件）

## 1. 结论

**通过 3 项、失败 2 项、未做 1 项。** 镜像与代码一致、备份恢复与迁移、首次 daily 均通过；同日重跑的 F-30 幂等判定失败（实际发布了新 generation），failover 的发布被 provenance 门禁拦下（数据写入与指标重算成功，但 tx_jj 未注册）；回滚只撤掉了 tx_jj 行，未回到第 5 步状态（缺口队列用 em_pzd 回填了同样 20 只）。API/scheduler 层未验证。

| 项目 | 判定 | 关键证据 |
|---|---|---|
| 镜像构建 + py 一致 | 通过 | `sha256:942ee978…b697a`，131 个 py sha256 全等 |
| 恢复 + 迁移 0051 | 通过 | restore 731.9s，startable=true，迁移 6 个文件，二次 migrate 无新增 |
| 首次 daily | 通过 | status=ok，generation 95，覆盖率 91.13% |
| 同日重跑幂等 | **失败** | 实际 status=success、generation 96；signature_error 使 F-30 第二层失效 |
| failover 写入 | 通过（20 行） | 20 只 12-08 腾讯净值，raw/source_state 各 20 |
| failover 发布 | **失败** | `publication_blocked: provenance_integrity`（tx_jj 未注册） |
| 回滚 | 部分 | tx_jj 行清零，但 em_pzd 回填 20 行，覆盖率仍 91.4%，watch 63→64 |
| API / scheduler | 未做 | 未启动 API 服务，未验证调度器 |

## 2. 镜像与代码一致性

**结论：rc14 镜像构建成功，容器内 131 个 py 与工作树 sha256 全等。**

首次构建被构建期 hygiene 拦下：

```text
docker build -t fundana:1.0.2-rc14 --build-arg GIT_SHA=stage61-rc14 \
  --build-arg BUILD_VERSION=1.0.2-rc14 \
  --build-arg BUILD_DATE=2026-12-09T10:00:00+08:00 \
  -f deploy/docker/Dockerfile .
→ {"ok": false, "problems": ["forbidden_suffix_in_image: .hashtmp/gapdrill.db"]}
```

根因是仓库根存在前序审计留下的未跟踪临时目录 `.hashtmp/`（含 2.4MB `gapdrill.db`）。未改任何 `fundana/` 或 `deploy/` 代码，把该目录整体移到 `audit/2026-12-api-audit/stage6/_raw/hashtmp_prebuild_rc14`（`audit/` 已被 `.dockerignore` 排除）后重建成功。

```text
image id : sha256:942ee97805b24b2cd1d4784c1e0edda2053937a2d0fdeeb6d34df111fb8b697a
labels   : fundana.build.version=1.0.2-rc14
           fundana.build.git_sha=stage61-rc14
           org.opencontainers.image.created=2026-12-09T10:00:00+08:00
size     : 229MB
```

一致性核对方式：容器内 `find fundana -name '*.py' | xargs sha256sum` 与宿主工作树同名文件逐行 diff，131 行无差异（`py_identical=true`）。

## 3. 备份恢复与 schema 迁移

**结论：restore 成功且 startable，schema 从 0045 迁到 0051，迁移前后四张核心表行数完全一致，二次 migrate 幂等。**

恢复源：`backups/prod-pre102/20261208T205752-pre-1.0.2`，使用 `fundana.backup.restore`（未手工解包）：

```text
{"ok": true, "restore_s": 731.9, "db_copy_s": 721.4, "reports_extract_s": 4.1,
 "recovery_point": {"generation": 94, "nav_as_of": "2026-12-07",
                    "schema_version": "0045_run_context_screen_link.sql",
                    "reports_generation": 94, "reports_consistent": true},
 "report_files": 7860, "startable": true}
```

731.9s 主要花在 verify：对 7.5GB 的 db 做 sha256 + `PRAGMA quick_check`（约 12 分钟），不是异常。

迁移：

```text
python -m fundana bootstrap --migrate
→ 迁移: ['0046_run_snapshot_immutable.sql','0047_threshold_freeze_meta.sql',
        '0048_pool_gap_enrichment.sql','0049_raw_evidence_gap.sql',
        '0050_publication_recovery.sql','0051_gap_schedule_state.sql']
→ 第二次: 迁移: 无新增（1.047s）
```

| 表 | 迁移前 | 迁移后 |
|---|---|---|
| fund | 9,215 | 9,215 |
| fund_nav_daily | 10,434,860 | 10,434,860 |
| publication | 93 | 93 |
| screen_run | 129 | 129 |

表数量 73→75；schema_migration 时间戳 09:57:05–09:57:06。迁移前计数取自备份只读副本（restore 已校验 sha），不是迁移前隔离库直读——这是本项的限制，见第 8 节。

## 4. 首次 daily（正常路径）

**结论：status=ok，未触发 controlled_skip；发布 generation 95，覆盖率 91.13%，有效净值日 2026-12-08。**

```text
python -m fundana daily --source manual
→ status=ok  run_id=20261209T100126-screen-e2295e  as_of=2026-12-08
  generation=95  publication_id=5680e465d1ea4f28be9e88038fe9c4bf  elapsed_s=234.6
```

- **跳过判定**：没有 controlled_skip。第一层 skip_decision 未触发，第二层 F-30 因 `signature_error` 未执行（见第 5 节）。
- **应披露池与覆盖率**：universe 8,228，included 8,088，`coverage_pct=91.13`（**该次隔离运行自身口径**，与生产 gen96 的 7,502/8,228=91.18% 不同源，两者不可互换引用）；by_reason：lifecycle_liquidated 445、no_nav_never 40、stale_no_nav 28、unknown_lifecycle 99、grace_new_fund 1、discovered_today 514。
- **有效净值日**：`nav_date=2026-12-08`，快照写入 7,771 行（revisions 0，全市场 25,580 行，buyable 8,314）。
- **gap_calendar**：`checked=0`，`by_state={}`，`by_class={}`（0051 新表首轮为空）。
- **nav_gap_queue plan**：`attempted=0`，`eligible=0`，quota/used 均为空；open 0。
- **缺口发现**：missing_on_as_of 500、historical_gap 1,484、never_nav 139，enqueued 2,096，`skipped_over_limit=true`。
- **validation_batch**：`daily-001f66445cc13d1e`，rows 17,061，mismatch 0，missing 345，date_shift_suspected 29；日期分类 `same_day 8,273 / date_shift_suspected 29 / undetermined 55 / missing 345 / stale 1`，ambiguous_equal_dates 4,691。
- **cross_sample**：`cross_sample-46a426ed4549db6f`，12 只，1,408 行，degraded 0，mismatch 0。
- **指标/融合**：metrics 8,088/8,228（跳过无净值 140，失败 0，72.1s）；comparability 8,116（可比 7,451）；factors 7,727（可靠 7,533）；mrar 5,790；fuse 覆盖 9,042。
- **榜单成员数**：stable 56、enhanced 0、core 38、core10 10、long 0、watch 63、locked 7、rookie 30；screen universe 8,206，base_pass 3,077，formal 105，locked_l3 431，batch `daily-2026-12-08-v11`。
- **publication**：generation 95，publication_id `5680e465d1ea4f28be9e88038fe9c4bf`，publication 总数 94；tracker entered 5 / held 33 / returned 18 / exited 15；publish_verify ok，pointer 为 symlink。revision 目录未单独记录（见限制）。
- **gate**：blocks 空；warning 一条 `formal_board_empty[bond_enhanced]`（已评估 2,706 只、无一入选，合法空榜）。
- **signature**：`reason=signature_error`，`changed=null`，`signature=null`。根因是 `fundana/publish/signature.py:42` 查询 `screen_board_member`，而恢复库与迁移后库都没有该表/视图。
- **index 阶段失败（非致命）**：`ok=false`，chinabond 报 `name 'raw_origin' is not defined`；em_index_kline 首轮 timeout，tx_index_kline 三指数各 2,001 行成功。未修。

## 5. 同日重跑：F-30 未生效（真实缺陷）

**结论：预期 controlled_skip，实际 status=success 并发布 generation 96；publication 94→95，榜单与 gen95 完全相同。F-30 第二层因 signature_error 永不触发，第一层也未拦住。**

```text
python -m fundana daily --source manual   # 紧接着再跑一次
→ status=success  run_id=20261209T100327-daily-1220b8  screen=20261209T101020-screen-e5ee35
  generation=96  publication_id=4e0e4ce945f640ceaec5b2232caf4c62  elapsed_s=449
```

- `publish_signature` 再次 `reason=signature_error / signature=null`，无法给出签名差异。
- `publish_precheck` 明确告警：`duplicate_of_current: 与 generation 95（run 20261209T100126-screen-e2295e）榜单完全相同，仅当指标/报告内容有修正才需要重发`；但告警不阻断，仍发布。
- 榜单成员逐板对比 gen95 vs gen96：**完全一致，diff 为空**（stable 56、core 38、core10 10、watch 63、locked 7、rookie 30、enhanced 0、long 0）。
- publication 数量 94→95；gen96 的 `superseded=["5680e465…"]`，但 tracker 的 `prev_publication_id` 指向 gen94 的 `48069f31…`，与 superseded 不一致，属可记录异常。
- 本轮缺口队列实际消费 500 条（resolved 7、still_missing 443、fetch_failed 50），plan eligible 783，quota `missing_on_as_of 250 / historical_gap 150 / never_nav 100`，used `187 / 263 / 50`；覆盖率 91.15。
- `signature_diff` 不可得，替代证据是 `duplicate_of_current` + 榜单集合完全相同。这是“F-30 第二层失效导致重复发布”的直接证据，未隐藏。

## 6. 主备切换：写入成功、发布被溯源门禁拦下

**结论：20 只 12-08 缺失基金的腾讯正式净值写入成功（20 行，raw/source_state 各 20），指标重算 20/20；随后 daily 在 publish 阶段被 `provenance_integrity` 拦下，publication 未增加。**

选码与写入（`iso_ops.py failover`，只写隔离库）：

```text
docker run --rm -e PYTHONIOENCODING=utf-8 \
  -v fundana-iso61:/app/var -v fundana-iso61-reports:/app/reports \
  -v <stage6>:/scripts:ro --entrypoint python fundana:1.0.2-rc14 \
  -c "import runpy,sys;sys.argv=['iso_ops.py','failover','--date','2026-12-08','--limit','20'];runpy.run_path('/scripts/iso_ops.py',run_name='__main__')"
```

- 首次试扫前 100 只“12-08 无净值”代码：腾讯返回日期均为 2026-12-04 / 2026-12-07 或更早（如 000271、000272 为 12-07），written 0。
- 扩到全量扫描后凑满 20 只，全部 `nav_date=2026-12-08`：`159110,159111,159112,159113,159115,159116,159200,159395,159396,159397,159398,159400,159600,159649,159650,159651,159700,159816,159972,511010`。
- 写入窗口 10:14:56–10:15:02（6s）；`fund_nav_daily` 20 行（nav_source=tx_jj），`raw_object` 20，`source_state` 20。
- 首次写入把 parser 的 `obs.raw_sha256` 当作 `raw_sha256`，而溯源门禁核对的是 raw body 的 sha256；已把 20 行回填为 `raw_object.sha256`（脚本同步修正为使用 `put_raw` 返回值）。

指标重算：

```text
iso_ops.py recompute --date 2026-12-08 --codes '[...20 codes...]'
→ {"computed": 20, "failed": [], "elapsed_s": 0.09}
→ fund_metric_daily as_of=2026-12-08 行数 60（20 只 × 3 个周期）
```

随后 daily（不带 --force）：

```text
→ status=failed  stage=publish  detail=publication_blocked: provenance_integrity
  run_id=20261209T101749-daily-646271  screen=20261209T102245-screen-118c6b
  coverage=91.4  publication 95（gen96）不变
```

provenance 审计结果：

```text
{"ok": false, "missing_total": 0, "bad_format_total": 0,
 "unregistered_sources": [{"table":"fund_nav_daily","column":"nav_source","sources":["tx_jj"]}]}
```

即：raw 都能回查、格式没有错，但 `tx_jj` 不在 `config/source_registry.yaml` 的已注册来源里，门禁按 block 处理。没有改配置或门禁去绕过。同日重跑的 `duplicate_of_current` 告警仍出现，说明即使发布也会是重复版本。

## 7. 回滚与回归对比

**结论：tx_jj 行已清零（20→0），raw/source_state 证据保留；但回滚 daily 的缺口队列用 em_pzd 回填了同样 20 只 12-08 净值（resolved 100），覆盖率仍 91.4%，bond_watch 63→64（新增 159816），没有回到第 5 步的 91.15/63。**

回滚动作与耗时：

```text
DELETE FROM fund_nav_daily WHERE nav_source='tx_jj'   → 20 行
iso_ops.py recompute --date 2026-12-08 --codes '[...]' → computed 20, failed 0, 0.101s
python -m fundana daily --source manual               → generation 97, elapsed 234.9s
```

- 总耗时约 235.1s（删除 <1s + 重算 0.1s + daily 234.9s）。
- 回滚后 publication 95→96，generation 96→97，publication_id `48e8bf13bfa3495397df6c5dab2add30`。
- 覆盖率 91.4（与 failover daily 相同，未降回 91.15）；榜单 stable 56、core 38、core10 10、watch 64、locked 7、rookie 30、enhanced 0、long 0。
- 与 gen96 的榜单 diff：仅 `bond_watch` 新增 `159816`，其余无变化。
- 残留证据：`tx_jj_rows=0`，`raw_object=20`，`source_state=20`（last_success 10:14:56–10:15:02），raw 目录 20 个文件。
- 关键混杂因素：回滚 daily 的 `nav_gap_queue` 本轮 resolved 100，其中恰好包含这 20 只，数据源为 `em_pzd`。因此“撤销 tx_jj 影响”在数据层成功，但系统状态被正常采集链路重新填平，无法用榜单/覆盖率证明回到第 5 步。

回归：

```text
PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m pytest -q \
  tests/test_daily_no_force.py tests/test_publish_signature.py \
  tests/test_publish_guard.py tests/test_gap_queue.py tests/test_ops_health.py
→ 80 passed in 49.09s
```

原 venv 无 pytest，为跑回归安装了 pytest 9.2.0；未改测试与生产代码。

## 8. 清理、未做项与限制

**结论：隔离卷与临时容器已删除，镜像 fundana:1.0.2-rc14 保留；生产未受影响。以下项目未做或不可验证。**

清理：

```text
清理前 docker system df:
Images 16/5.471GB  Containers 5/65.54kB  Local Volumes 14/49.94GB  Build Cache 339/24.67GB
docker volume rm fundana-iso61 fundana-iso61-reports
清理后:
Images 16/5.471GB  Containers 5/65.54kB  Local Volumes 12/41.48GB  Build Cache 339/24.67GB
```

镜像保留：`fundana:1.0.2-rc14` / `sha256:942ee978…b697a` / 229MB。

未做或不可验证：

1. **API 层未验证**：未启动 API 服务，未验证 `/api` 在 0051 schema + gen97 下的行为。
2. **scheduler 未验证**：未运行调度器；本轮全部是手工 `daily`。
3. **迁移前隔离库未直读**：迁移前行数取自备份只读副本（restore 已校验 sha），不是迁移前对隔离库的直读快照。
4. **F-30 未验证成功路径**：`screen_board_member` 缺失使 `signature.compute` 恒报错；没有构造该表去“修好”验证，因为这属于改生产代码/数据。
5. **failover 发布未成功**：被 `provenance_integrity` 拦下；tx_jj 未注册是真实集成缺口，未改 `source_registry.yaml` 绕过。
6. **回滚未回到基线**：em_pzd 回填同样 20 只，覆盖率 91.4 vs 91.15、watch 63→64；tx_jj 行已清零，raw/source_state 保留。
7. **signature_diff 不可得**：两次 daily 的 signature 均为 null，只能以 `duplicate_of_current` + 榜单集合相同作为替代证据。
8. **index 阶段缺陷未修**：chinabond `raw_origin` NameError、em_index 首轮 timeout，均按原样记录。
9. **缺口队列消耗不一致**：四次 daily 分别 attempted 0 / 500 / 267 / 100，影响覆盖率与榜单的前后对比，不能把差异全部归因于 tx_jj。
10. **构建前临时目录迁移**：`.hashtmp/` 被移到 `audit/.../_raw/hashtmp_prebuild_rc14`，这是仓库内文件移动，不是生产代码修改，但属于对工作树的改动，需在合并前确认是否保留。

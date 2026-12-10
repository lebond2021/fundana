## 11. 备份与恢复（rc32 运行时取证 + rc34 最终候选复证）

### 11.1 备份与发布交叠：一致性失败被检测并拒绝（真实交叠，非注入）

容器 `s65work`（rc32，隔离卷 `fundana-s65` 副本 + `/work/root` 作为 cfg 根）内跑真实完整备份（7.7GB DB + reports 44.6MB），备份进行中由主进程真实发布一次（`publish.build` + `publish.commit(allow_older=True)`，run `20261209T213912-screen-4f437f` → **generation 97**，revision `9f4dbdabf2014d748af2bdd6c0f73828`）。

结果（`audit/2026-12-api-audit/stage65/bk_conc/20261210T081719-conc-first/`）：

| 项 | 值 |
| --- | --- |
| 备份耗时 | **1,815.5s**（DB 复制 08:17→08:34，哈希 08:34→08:47） |
| DB 快照 | generation **96**、schema `0055_nav_fusion_retraction.sql`、quick_check **ok**、funds 9,215、nav_rows 10,452,046、latest_run `20261210T080034-daily-68287f`（skipped） |
| reports 侧 | generation **97**、publication `9f4dbdab…`、run `20261209T213912-screen-4f437f`、`generation_source=publication_state.json`、pointer 与 state 一致 |
| 一致性 | `publication_during_backup=true`、`unchanged_during_backup=false`、`reports_vs_db=false` → `consistent_with_db=false` |
| 判定 | **`valid=false`** + `FAILED` 标记文件（content: `{"kind":"inconsistent","db_quick_check":"ok","reports":null,"detail":{"publication_during_backup":true,"reports_vs_db":false}}`） |
| reports.tar.gz | **244 B**（不一致时不再打包完整产物，避免把错配产物当恢复点） |
| 产物 | `total_bytes 8,042,635,586`；db sha256 `223fed4e8366cef6b1fb5a3a267bf9c2ae409dbe13821746cdfabfa75d6e9ce9` |

**结论**：`sqlite3.Connection.backup` 的在线快照在源被并发写入时会取到"旧 generation 的文件页"，而 reports 已经是新 generation——备份模块能识别这种"库旧产物新"的错配并标 invalid，而不是产出可恢复点。上一轮 raw63 出现的同类错配是"事后才发现"，本轮是**备份当场拒绝**。

### 11.2 自动重试与失败现场保留

- 失败现场：交叠那份备份写 `valid=false` + `FAILED` 标记（`{"kind":"inconsistent",...}`），**不产出可恢复点**；`backup.latest()` 与 `prune_old` 都只认 `is_valid()`，标 invalid 的目录永不删除、也不占 7/4 保留名额。
- 自动重试：`cli.cmd_backup` 对不一致自动重试一次（间隔 2s），仍不一致则退出码 1。本轮的真实重试写在 `bk_conc/20261210T085959-conc-retry/`，只落了 `fundana.db` + journal —— **是操作者主动中断**（宿主 bind mount 实测 ~10MB/s，一次重试要 30 分钟），不是重试逻辑失败。该目录没有 manifest，`is_valid()` 返回 False，因此既不会被 prune 当保留份，也不能被 restore 使用。
- 干净状态下的可恢复点由体积卷实测证明：`create` **306.2s**、`total_bytes 8,016,230,935`、`valid=true`、`verify` **173.0s** / `problems=[]`。同一份机器在 bind mount 上要 21m40s（Stage 6.4 记录）→ 慢的是宿主盘，不是备份逻辑。
- 调度器接线（代码事实，未改）：`deploy/docker/scheduler.py` 只在 `bcode==0` 时刷新 `last_backup_at`；`check_health` 在 `last_backup_exit not in (None,0,-1)` 时报不健康；`backup_due()` 与 daily 成败解耦（最小间隔 20h）。

### 11.3 恢复点可用性（真实规模 restore + 恢复卷启动 API）

| 项 | 值 |
| --- | --- |
| restore 总耗时 | **215.4s**（含内部 `verify()` 173.0s） |
| 纯库复制 | `db_copy_s` **14.2s**（体积卷；同机器 bind mount 上 Stage 5.1 是 715s） |
| reports 解包 | `reports_extract_s` **2.9s**，`report_files` **8,293** = manifest `reports.file_count` **8,293**（逐文件数对齐） |
| 恢复点 | generation **96**、`nav_as_of 2026-12-09`、schema `0055_nav_fusion_retraction.sql`、`reports_generation 96`、`reports_consistent true` |
| 自检 | `problems=[]`、`startable=true`、DB `quick_check ok` |
| 恢复卷启动 API | 卷 `fundana-s65-rs` + rc32 镜像，8/8 接口 200 |

接口明细（`restore_api_check.json`，2026-12-10T09:25:42+08:00，容器 `s65api`）：

| 接口 | HTTP | 关键值 |
| --- | --- | --- |
| `/api/v1/healthz` | 200 | tables 76、status ok |
| `/api/v1/health/daily` | 200 | status warn，7 个 check 块齐全，last_run `20261210T005434-fusion65-8c444e` |
| `/api/v1/funds/000003` | 200 | 中海可转债债券A |
| `/api/v1/publications/current` | 200 | publication_id `25b882d6…`、run `20261209T073753-screen-a6bbca`、gate warning |
| `/api/v1/report/current` | 200 | 384,745B、schema 3、同一 run |
| `/api/v1/rankings` | 200 | 50 行 |
| `/api/v1/universe/coverage` | 200 | bond_funds 9,215 |
| `/api/v1/operations/status` | 200 | 10 个 run |

**操作陷阱（一次真实踩到，必须写进手册）**：镜像里 `/app/var`、`/app/reports` 是真实目录，`ln -sfn /restore/var /app/var` 会在其中再建一层链接；`serve` 于是在镜像层新建空库并把 55 个迁移全跑一遍——`healthz` 返回 `tables=76/status=ok`，但 `fund=0`、`publications/current` 报 `publication_unavailable`。正确做法是 `rm -rf /app/var /app/reports` 后再建链接。**结论：恢复验证不能只看 healthz 的 tables/status，必须看 publication_id、report run_id 与排行榜行数。**

### 11.4 双口径说明（stale_publication 告警）

iso daily 的 gate `stale_publication` 是 **warn**：应披露池 8,742 / 已覆盖 7,817 = 89.42% < 90%。同一个 12-09 在`eligible` 分母下是 93.26%（7,817/8,382），选日用的就是这个分母。两个数字同时公开：
- 选日/发布资格 = eligible（冻结成员，排除 unknown_lifecycle 319 / pending / stale）；
- 健康页与 gate 告警 = should_disclose 全量。

这不是"调分母过门禁"：门禁本身没改（仍是 90%），只是把"应披露池"与"可判定池"两个口径同时列出，由 `pools_json.conflicts.denominator_gap` 显式记录差 925 只。**残留风险**：若长期靠 eligible 分母达标而 should_disclose 不足，会出现"账面上有发布、实际披露面偏窄"，因此该 warn 必须持续可见，不得降级为 pass。

### 11.5 provenance 的边界

- gate `provenance_integrity` 本轮 **pass**，但它只核对 `raw_sha256` 在 `raw_object` **有行**（`data_health.provenance_audit` 的 SQL 只做 EXISTS），**不校验文件存在与内容哈希**，且按 `nav_since = as_of-90d` 只看近 90 天。
- 文件级校验在 `raw_evidence` 阶段：iso daily scanned 500 / missing 500 / refetch 20（ok 12 / failed 8）。
- 全库历史：`raw_object` 91,973 行，净值引用 8,738 个 sha 中 8,051 个无文件（92.14%）。**不得**用 gate 的 pass 推断"历史原始证据完整"。

### 11.6 本轮新发现的缺陷 F-45（P1，已修未部署）

reports 根是符号链接时（隔离演练/把大盘挪到别的卷），`tarfile.add()` 不跟随根符号链接：`reports.tar.gz` 只有 **243B**、内容是一个绝对路径链接，而 manifest 仍标 `valid=true`；`restore` 解包时直接抛 `tarfile.AbsoluteLinkError: 'reports' is a link to an absolute path` —— 一个"既不能恢复、又看起来正常"的假恢复点。

修复（`fundana/backup.py`）：
1. `create()` 先 `Path(cfg.report_root).resolve()` 再 tar，并在 manifest 记 `reports.file_count`；
2. `file_count <= 0` → `consistency.reports_empty=true` 且 `valid=false`；
3. `verify()` 增 `reports_archive_empty: file_count=N`；
4. `restore()` 捕获 `TarError/OSError` 记 `reports_restore_failed`，解出 0 文件记 `reports_restore_empty`，文件数与 manifest 不符记 `reports_file_count_mismatch`。

测试：`tests.test_batch_e` 52 项 OK（新增 `test_empty_reports_archive_is_invalid`；`test_symlinked_reports_root_is_dereferenced` 在 Windows 宿主因无建链接权限 skip，镜像内 Linux 实际执行并通过）。

### 11.7 最终候选身份的复证（rc34 镜像内代码，不挂工作树）

上面的 create/restore 由工作树 patched 代码经 rc32 运行时执行。为把结论绑到最终候选身份，rc34 镜像（`sha256:f1cb8da6...`，133 个 py 与工作树全等）在**不挂载工作树**（`sys.path=/app`）的情况下对同一恢复点 `20261210T091146-fast-consistent` 重跑了一遍：

| 项 | 结果（`backup_rc34_result.json`） |
| --- | --- |
| verify | **139.2s**、`ok=true`、`problems=[]` |
| 错配注入 | manifest `reports.generation=97` vs db 96 → `ok=false`、`reports_db_generation_mismatch: reports=97 db=96`；`is_valid()` 变 False，还原 manifest 后恢复 True |
| restore | **218.2s**、`ok=true`、`db_copy_s 15.6`、`reports_extract_s 2.9`、`report_files 8,293`、`problems=[]` |
| 恢复点 | generation 96、`nav_as_of 2026-12-09`、schema `0055_nav_fusion_retraction.sql`、`reports_generation 96`、`reports_consistent true` |

恢复卷 `fundana-s65-rs3` 上用 rc34 起 API（容器 `s65api34`，18095），8/8 接口 200（`restore_api_check_rc34.json`，2026-12-10T09:48:36+08:00）：healthz tables 76 / health/daily warn（7 个 check 块）/ funds/000003 200 / publications/current **publication_id `25b882d6...`、run `20261209T073753-screen-a6bbca`、generation 96** / report/current 384,745B / rankings **50 行** / universe/coverage bond_funds 9,215 / operations/status 200。**内容级字段与生产当前发布完全一致**，证明恢复出来的不是能启动的空壳。

**仍未覆盖**：本轮备份未启用 `--include-raw`，因此恢复出的 raw 是否与 DB 引用同源、逐内容哈希是否匹配这半条要在二.1 落地后补（raw63 那次含 raw 的备份正是倒在 reports 与 DB 的一致性上，已作为历史证据保留）。

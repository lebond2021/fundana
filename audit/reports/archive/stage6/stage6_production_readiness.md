# Stage 6.2 / 6.3 生产就绪评估（stage6_production_readiness）

> **Stage 6.3 更新（2026-12-09 17:15，rc26）——判定改为 NO-GO。** 本文主体仍是 Stage 6.2（rc22）证据，保留作历史；Stage 6.3 的新事实与判定见文末「## Stage 6.3 更新」。
>
> 变化要点：候选改为 rc26 `sha256:018fa245283eb9977f34e6306d2046cfefd683473793486f53aedaf3dd3c9dd6`（含 F-30 第一层、F-37、`--business-date`，RC26_IDENTICAL，宿主 1,234 OK / skipped 11、镜像 1,234 OK / skipped 12）；真实 0050 副本 0051+0052 迁移与 API 10 接口通过；**但「有实质变化时成功发布」被新缺陷 F-38 阻断（date_issue 22% > 5%）**，且第五阶段自然窗口仅 1/6 → G1/G3/G6/G7 未满足，1.0.2.1 不升级。

- 日期：2026-12-09 15:55 CST（Stage 6.2 修订版，替代 Stage 6.1 版本）；Stage 6.3 更新 17:15
- 判定（Stage 6.2）：**GO（可提交上线审批）/ 本轮不执行部署**。m08764 §十一 明令本轮停止在正式升级审批前；本文只提供证据与方案，生产变更仍为 0。
- 本轮生产变更：**0**（未迁移、未切镜像、未改配置、未写 canonical、未启停生产容器；所有验证跑在隔离卷 `fundana-p62` / `fundana-p62-reports`）
- 生产现状：`fundana-api` / `fundana-scheduler` = `sha256:83446bf28205a9e4b3b049285a529dded083e3cc810eecaed0ebf967be041821`（rc13，LABEL 1.0.2-rc13），schema `0050`，generation **96**，nav=metric **2026-12-08**，池 8,228 / 覆盖 7,502 = **91.18%**

## 0. 最终候选与生产身份

| 项 | 值 |
|---|---|
| 最终候选镜像 | `fundana:1.0.2.1-rc22` = `sha256:8bd91e52724eeadca52ce6fbe2b8941cbb13586d1ae4a0d3f99afc2e4a2a4c92` |
| LABEL | `org.opencontainers.image.version=1.0.2.1-rc22`、`revision=stage62-rc22`、`created=2026-12-09T15:50:00+08:00`（构建参数） |
| 代码等价 | 132 个文件（131 个 `fundana/**/*.py` + `deploy/docker/scheduler.py`）与工作树 **sha256 全等**（RC22_IDENTICAL） |
| 镜像内回归 | **Ran 1,214 / skipped 12 / 通过 1,202（99.626s，0 FAIL/0 ERROR）** |
| 迁移目标 | `0051_gap_schedule_state.sql`（唯一新增迁移；0046–0050 已在生产生效） |
| 生产库 | schema `0050_publication_recovery.sql`、75 张表、DB 7,607,840,768B + WAL 437,352,512B |
| 生产配置 hash | `abad5e6704bd73f61e83f1c08fb96bb0a2339076d77bd75fd1cc882292956200` |
| 生产挂载 | `fundana-var:/app/var`、`fundana-reports:/app/reports`、`./backups:/backup` |

## 1. 上线条件逐条判定（m07338 §六 + m08764）

| 条件 | 判定 | 证据 |
|---|---|---|
| 第五阶段连续三个交易日验收通过 | **未满足（1/6 窗口）** | 12-09 07:30 已通过（auto、force=False、554.1s、gen96）；21:30 与 12-10/12-11 共 5 个窗口未发生 |
| 新源独立性确认 | **限 EID** | EID 官方披露 = `INDEPENDENT_CHANNEL`；DJ-03 与 TX-01 与东财同上游未证实 → `DIFFERENT_VENDOR_UNVERIFIED`，按 m07700 §八 不得算独立跨源 |
| 实际增量覆盖或容灾价值 | **有限** | 当日增量：三源对 30 只 missing 样本均 0；never_nav 并集 +5 只（+0.06pp）；历史缺口抽样 0/48 **不代表全部不可补**（抽样只覆盖 48 个缺口日期） |
| 日期语义与原始证据契约 | **满足** | `NavObservation` 强校验（`value_kind`、`date_evidence`、raw_sha256）+ `nav_obs_v2` 只追加 + 数值命中只能 `suspected` |
| 影子与故障切换测试 | **满足** | 72 项 source6 + 16 项 failover；隔离 daily 四轮（含 publish_skip 判定） |
| 现有完整回归通过 | **满足** | 宿主 1,214 收集 / 11 跳过 / **1,203 通过**（84.6s）；rc22 镜像 1,214 / 12 / **1,202**（99.6s） |
| 开关 / 禁用 / 回滚方案 | **满足** | §5、§6 |

## 2. 代码与验证三态（代码实现 / 隔离验证 / 生产生效）

| 模块 | 代码 | 隔离验证 | 生产生效 |
|---|---|---|---|
| `source6/`（contracts/parsers6/store/chain/obslog/sampling/dj） | ✓ | ✓ 72 项测试 + 影子运行 + EID 证据落库 | ✗（`IsolationTest` 守护：生产代码不 import） |
| 五级独立性 `validate/cross.py` | ✓ | ✓ 25 项 taxonomy | ✗ |
| 披露日历 `navcadence.py` + 0051 缺口状态 | ✓ | ✓ 22 项 + 8 项队列 + 生产副本重分类 | ✗（生产未迁移） |
| 缺口公平调度 `plan_gaps` | ✓ | ✓ 生产副本 6 轮消费 215 条 | ✗ |
| F-30 第一层（采集后签名判定） | ✓ | ✓ 真实 0050 副本 daily4 → publish_skip | ✗ |
| F-30 第二层 `publish/signature.py`（去掉 context_id） | ✓ | ✓ 10 项签名测试 + daily3/4 对照 | ✗ |
| F-31 `post_form` raw 身份 | ✓ | ✓ chinabond ok 6,235 行 | ✗（生产 index 阶段仍 NameError） |
| F-32 `board_members` 回退 `screen_pick` | ✓ | ✓ 9 项签名测试 | ✗（生产仍 `signature_error`） |
| F-33 非交易日快照日期 | ✓ | ✓ 17 项测试 | ✗ |
| F-34 tracker 指针语义（BY-DESIGN + detail 标记） | ✓ | ✓ tracker 测试 | ✗ |
| F-35 generation DB/state 最大值 + 不一致硬拦截 | ✓ | ✓ 5 项 + iso63 端到端 | ✗ |

## 2.1 候选镜像文件差异（rc16 → rc17 → rc18 → rc19 → rc20）

按「镜像内 134 个 `fundana/**/*.py` + `deploy/docker/scheduler.py` 的 sha256」逐文件比对（`docker run --entrypoint sh <img> -c "find … | xargs sha256sum"`）。

| 对比 | 差异文件 | 内容 |
|---|---|---|
| rc16 → rc17 | **仅 `fundana/validate/cross.py`** | 非交易日短路顺序：rc16 在 `a_nav is not None and non_trading` 处直接判 `undetermined`；rc17 改为先看 `alt_hits`，只有无命中才判 `undetermined/non_trading_snapshot_date`（`cross.py:575-580`）。rc16 里 F-35 只有 `MAX(generation)`（`commit.py:75`），**没有** `generation_state_mismatch` 拦截 |
| rc17 → rc19 | **9 个文件** | `deploy/docker/scheduler.py`（备份默认 `--include-raw`）、`fundana/api/server.py`（`_coverage` 增 disclosure 四口径）、`fundana/backup.py`（`state.tar.gz`、`_copy_db` 只读回退、`_reports_facts`/`_same_gen`、`protect`）、`fundana/cli.py`（`--no-state`）、`fundana/daily.py`（签名带 business_date）、`fundana/publish/commit.py`（F-35 DB/state 不一致硬拦截）、`fundana/publish/signature.py`（`input_digests`）、`fundana/source6/store.py`（`eid_evidence`，生产不 import）、`fundana/tracker.py`（`prev_basis`/`prev_business_date`） |
| rc18 → rc19 | **仅 `fundana/publish/signature.py`** | `input_digests` 的 universe 段删掉 `context_id`（`context_id = sha1("ctx|run_id|bd")` 每轮都变，导致同日重跑永远 material_change）；对应 `tests/test_publish_signature.py` 断言与新增 `test_context_id_change_alone_is_not_material` |

| rc19 → rc20 | **0 个 Python 文件** | 只改 `compose.yaml`（镜像引用参数化 + `FUNDANA_IMAGE`/`FUNDANA_IMAGE_ID` 注入）与 `tests/test_batch_e.py`（新增 `test_manifest_records_image_identity_from_env`）；132 个运行期文件 sha256 与 rc19 逐位相同 |
| rc20 → rc22 | **仅 `fundana/db.py`** + `tests/test_migration_atomic.py` | `migrate()` 改为「`sqlite3.complete_statement` 切分 + 单事务逐条执行 + 失败整份回滚 + 迁移记录同事务写入」；rc22 追加 `conn.in_transaction` 守卫（调用方已在事务里时不重复 BEGIN，迁移加入外层事务）；测试 7 项 |

rc16/rc17 属 Stage 6.1 历史候选（`1.0.2-rc*`），rc18–rc22 属 Stage 6.2（`1.0.2.1-rc*`）。**最终候选是 rc22**；rc19/rc20 与它的差异只有 compose 参数化、两条测试与 `db.py` 迁移原子性；rc16/rc17 的隔离结论（0045→0051、iso63 端到端）只能作历史证据，不能替代 0050→0051 + rc22 的验收（m08764 §三）。

## 3. 真实生产副本上的 0050→0051 迁移（m08764 §三.8）

**基线**：卷 `fundana-p62` 由生产 `fundana-var:ro` 复制（DB + WAL + SHM + freeze + state + raw，复制后 `chown -R 10001:10001`），reports 卷 `fundana-p62-reports` 由 `fundana-reports:ro` `cp -a`（522MB）。**不是 0045 备份库**——0045→0051 的 iso62/iso63 演练保留为历史证据，不替代本项。

| 步骤 | 结果 |
|---|---|
| 迁移前 | `wal_checkpoint(TRUNCATE)` → `[0,0,0]`；`quick_check=ok`；`PRAGMA foreign_key_check` → 0 行；schema 0050；75 表 |
| 迁移前关键行数 | publication 95 / screen_run 131 / run_context_v2 2 / universe_scope_v2 18,430 / fund 9,215 / fund_nav_daily 10,442,779 / fund_metric 218,052 / fund_metric_daily 315,792 / validation_batch 4 / nav_cross_check 438,081 / publication_attempt 8 / screen_pick 41,124 / nav_gap_queue 2,111 / market_index_daily 21,180 / raw_object 91,973 / source_state 100,874 / screen_threshold 2,401 / screening_snapshot 16 |
| 迁移命令 | `docker run --rm -v fundana-p62:/app/var -v fundana-p62-reports:/app/reports --entrypoint python fundana:1.0.2.1-rc19 -m fundana bootstrap --migrate` |
| 输出 | `config_hash=abad5e67…`、`迁移: ['0051_gap_schedule_state.sql']`、`表数量: 73`（bootstrap 自身统计口径） |
| 迁移后 | schema **0051**；`quick_check=ok`；FK 0；75 表；**上述行数逐项不变**；publication_top / run_context_top / attempts / gap_reasons 全等 |
| 幂等 | 再次 `--migrate` → `迁移: 无新增` |
| 联合一致性 | `python -m fundana verify --db` → **ok=true**（指针 = DB gen96） |

**未单独计时**：0051 只做加列，命令返回为秒级（0045→0051 六文件全量迁移在 iso62 上实测约 2 秒）；m08764 §八 要求维护窗口按「备份 + 验证 + 迁移 + 启动 + 必要恢复」计算，本文按最保守的备份耗时估算，见 §5。

## 3.1 无 `--force` 隔离 daily 四轮（同一份 0050 生产副本）

| 轮次 | 镜像 | 耗时 | 结果 | 关键数字 |
|---|---|---|---|---|
| daily1 | rc18 | 313.8s | 27/27 阶段 ok，发布 **gen97** `4072dc0e99e044da966c058bffe9a9a5`，publish_verify ok | 快照 7,771 行 / 池 8,228 / 覆盖 91.2%；缺口入队 2,096（当天 500 / 历史 1,473 / 从未 137）；0051 重分类见 §3.3；cross_check 17,070 行 0 不一致 336 缺一侧；tracker prev=gen94、entered 5 / held 32 / returned 19 / exited 16 |
| daily2 | rc18 | 175.0s | **发布 gen98** `90879908…`，reason=material_change、changed=[inputs] | **缺陷暴露**：`duplicate_of_current` 警告同时出现——`context_id` 被算进指纹，同日重跑必判「有变化」 |
| daily3 | rc19 | 186.9s | 发布 **gen99** `05d7f6d793b7463cb3dce8ad220e49f6` | 旧格式签名与新格式不一致，属预期 |
| daily4 | rc19 | 187s 级 | **publish_skip / reason=no_material_change / previous_generation=99** | 签名 `46f3876b…`；`max(generation)=99 / count=98`，**无新增发布**；board_sizes stable 56 / core 38 / core10 10 / watch 62 / locked 8 / rookie 30 |

签名稳定性另做直接验证：重算签名与已存一致 → `should_skip=True`；把一只基金 `unit_nav` +0.0001 → 签名变化、`diff.changed=["inputs"]`、`should_skip=False`。合法修订不会被误杀。

## 3.2 全量状态包演练（rc19 执行，rc20 等价；含 reports + raw + freeze/state）

> 本节数字由 **rc19** 跑出。rc20 与 rc19 的 132 个运行期文件 sha256 **逐位相同**（§2.1），差异只有 `compose.yaml` 参数化与一条测试，因此备份/恢复/接口结论对 rc20 直接成立；正式窗口内用 rc20 重跑一次即得同源账。

**目的**：证明 m08764 §三 要求的「完整一致性状态包」在真实规模上可生成、可校验、可恢复；不用 `--no-reports` 作回滚依据。

**状态包生成**（rc19，源 = 真实 0050 生产副本卷 `fundana-p62` + `fundana-p62-reports`，目标 = 宿主 `fund/backups`）：

```bash
docker run --rm -v fundana-p62:/app/var -v fundana-p62-reports:/app/reports \
  -v "C:/Users/nick/Documents/fund/fund/backups:/backup" --entrypoint python fundana:1.0.2.1-rc19 \
  -m fundana backup --out /backup --label rc19-rehearsal --include-raw --no-prune
```

结果：**14:00:43 → 14:24:30（1,427s ≈ 23.8 分钟）**，total **8,338,282,777B**。

| 产物 | 字节 | 说明 |
|---|---|---|
| `fundana.db` | 7,991,685,120 | 在线快照 + `journal_mode=DELETE` + quick_check |
| `reports.tar.gz` | 63,773,367 | 发布产物全量（8,873 文件）+ 指针 + `publication_state.json` |
| `state.tar.gz` | 189,090,524 | `var/freeze` + `var/state`（m08764 §三.4 新增） |
| `raw.tar.gz` | 93,714,070 | `--include-raw`（m08764 §二.1） |
| `config/*.yaml` ×3 | — | app / source_registry / field_policy |

manifest 事实：db generation **99**、schema **0051_gap_schedule_state.sql**、quick_check ok、funds 9,215、nav_rows 10,442,800、latest_run `20261209T140019-screen-4b9a5a` success；reports generation **99**、publication `05d7f6d793b7463cb3dce8ad220e49f6`、`pointer_matches_state=true`、`consistent_with_db=true`；`out_inside_production_volume=false`（确认落在生产卷外）。

`backup --verify` → **ok=true / problems=[]**（8.3GB 逐文件 size+sha256 + 库 quick_check + generation 与 reports 交叉核对，约 11 分钟）。

**隔离恢复**（新卷 `fundana-p62-restore`）：

`{"ok": true, "problems": [], "restore_s": 795.7, "db_copy_s": 601.5, "reports_extract_s": 4.1, "state_extract_s": 1.9, "recovery_point": {"generation": 99, "nav_as_of": "2026-12-08", "schema_version": "0051_gap_schedule_state.sql", "reports_generation": 99, "reports_consistent": true}, "report_files": 8873, "startable": true}`

坑：恢复目标卷默认 root:root 而容器是 uid 10001 → 必须先 `docker run --user 0 ... mkdir -p /restore/var/db && chown -R 10001:10001 /restore`，否则 `PermissionError: '/restore/var'`。

**恢复后真实 HTTP**（rc19，端口 18091，指向恢复卷；`/app/var`、`/app/reports` 软链到恢复卷）：

| 接口 | 码 | 关键内容 |
|---|---|---|
| `/api/v1/healthz` | 200 | tables 73 |
| `/api/v1/health/daily` | 503 | **唯一 fail 项 = scheduler 心跳 83 分钟未更新**（隔离容器没有调度器）；run/nav/publish 均 ok，gap 2,087 / raw 425 为 warn |
| `/api/v1/funds/000003` | 200 | 中海可转债债券A |
| `/api/v1/rankings` | 200 | 榜单可读 |
| `/api/v1/publications/current` | 200 | publication `05d7f6d7…` |
| `/api/v1/report/current` | 200 | run `20261209T135646-screen-54a57e` |
| `/api/v1/research/shadow_rank` | 200 | v10/v9 对照 |
| `/api/v1/universe/coverage` | 200 | bond_funds 9,215 |
| `/api/v1/operations/status` | 200 | 运行历史可读 |
| `/api/v1/api-health` | 200 | 18 源注册表 |

即「DB + reports + 指针 + publication_state」在恢复体上一致可读，唯一 503 由缺调度器解释，不是数据不一致。

**镜像身份记录（m08764 §二.3，已实现）**：`compose.yaml` 的 `x-fundana` 与 scheduler 环境块都注入 `FUNDANA_IMAGE` / `FUNDANA_IMAGE_ID`（默认 `unknown`），manifest `app` 段原样记录；部署时 `.env` 里 `export FUNDANA_IMAGE_ID=$(docker image inspect -f '{{.Id}}' fundana:1.0.2.1)`。单测 `tests/test_batch_e.py::test_manifest_records_image_identity_from_env`。本次演练未传该变量，故演练包 `app.image/image_id` 为空 —— 属演练环境未注入，非模块缺陷。

**维护窗口实测口径**：状态包 24 分钟 + verify 11 分钟 + 恢复 13 分钟 + API 校验 2 分钟 ≈ **50 分钟**，再加迁移（秒级）与切镜像启动（5 分钟）≈ **55–60 分钟**，另留 30 分钟回滚余量。

## 3.3 缺口重分类与队列公平消费（0051，生产副本）

`refresh_gap_states`：**not_expected 1,362 / not_due 510 / due 215**；其中 historical_gap 的 weekly+not_expected = **1,349**（伪缺口主因），daily due 88 / irregular 20 / unknown 94 / weekly 13。

| 取数方式 | historical_gap | missing_on_as_of | never_nav | 合计 |
|---|---|---|---|---|
| 旧 `ORDER BY priority, gap_date, attempts, fcode LIMIT 200` | **0** | 200 | **0** | 200 |
| 新 `plan_gaps`（配额 50/30/20 + 等待加权） | **110** | 57 | 48 | **215** |

第 3–6 轮 `eligible=0`（进入退避），`gave_up=0`，`max_attempts=2`，`resolved_7d=26`。

## 3.4 回归数字（同源、分别记录）

| 环境 | 命令 | 结果 |
|---|---|---|
| 宿主工作树（Python 3.12.10 venv） | `python -m unittest discover -s tests -t .` | Ran **1,214** / skipped 11 / 通过 **1,203**（84.6s） |
| rc22 镜像（最终候选） | `docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app fundana:1.0.2.1-rc22 -m unittest discover -s tests -t .` | Ran **1,214** / skipped 12 / 通过 **1,202**（99.6s，0 FAIL/0 ERROR） |

口径：1,205/1,206 是**收集数**，通过数是收集数减去 skipped；镜像多跳过 1 项（宿主有 zstd 命令行、镜像没有），不是失败。镜像内跑套件必须 `--entrypoint python -w /app`，且不能挂宿主源码（否则测的是宿主代码）。

## 3.5 迁移原子性与失败恢复（m08764 §三.9，rc21 新增 / rc22 复证）

**问题（rc20 及以前）**：`fundana/db.py` 的 `migrate()` 用 `conn.executescript(sql)`。`executescript` 在执行前会**隐式 COMMIT** 已有事务，脚本内每条语句各自自动提交 —— 一份多语句迁移中途失败会留下半套 schema，而 `schema_migration` 里没有记录，重跑直接撞 `duplicate column name`。这正是本次要跑的 0051（4 条 `ALTER TABLE` + 1 条 `CREATE INDEX`）会踩的坑。

**修复（rc21 引入，rc22 补事务守卫）**：新增 `split_statements()`，用 `sqlite3.complete_statement` 切分（正确处理字符串里的分号、纯注释文件）；`migrate()` 对每份文件 `BEGIN` → 逐条 `conn.execute` → 写 `schema_migration` → `COMMIT`，异常 `rollback()` 后抛出。

**证据（真实 8GB 生产副本卷 `fundana-p62`，非生产库）**：

| 步骤 | 结果 |
|---|---|
| 复位到 0050 状态（`DROP INDEX idx_nav_gap_state` + 4 次 `ALTER TABLE … DROP COLUMN` + `DELETE FROM schema_migration WHERE version LIKE '0051%'`） | 列 16 → 12、索引 5 → 4、行数 2,113 不变 |
| rc21 `bootstrap --migrate` | `迁移: ['0051_gap_schedule_state.sql']`，**1.081s**；schema `0051`、四列回归、`idx_nav_gap_state` 重建、行数 2,113、`quick_check=ok`、`verify --db` **ok=true** |
| rc22 同流程复证 | `迁移: ['0051_gap_schedule_state.sql']`，**1.125s**；幂等、`verify --db` ok=true、失败注入后 `t_bad_mig` 不存在 / `schema_migration` 无 0099 / 行 2,113 列 16 `quick_check=ok` |
| 再跑一次 | `迁移: 无新增`（幂等） |
| 失败注入（`/s/badmig/0099_bad.sql`：建表 + 两次加同名列） | `OperationalError: duplicate column name: y`；`t_bad_mig` **不存在**、`schema_migration` 无 0099、`nav_gap_queue` 仍 **2,113 行 / 16 列**、`quick_check=ok` |
| 单测 `tests/test_migration_atomic.py` | **6 项 OK**：正常应用 + 幂等 / 失败整份回滚 / 修好后可重跑 / 字符串内分号不切 / 纯注释文件仍记账 / 切分顺序 |

**限定**：原子性只覆盖「单份迁移文件内部」。跨文件仍是逐份提交 —— 这是期望语义：已成功应用的迁移不应因后续文件失败而回退。

## 4. 已知阻断与非阻断问题

| 编号 | 级别 | 内容 | 处置 |
|---|---|---|---|
| F-29 | P3 | 备份对整份 7.6GB 副本重复算 sha256 | 暂缓（m08764 §一.7）；功能正确，`verify()` 依赖该 sha |
| F-21 | DEFERRED | Docker Desktop 随用户登录启动 | 暂缓（m08764 §一.8） |
| — | 限制 | EID 仅 HTTP、无披露时刻字段 | 永久 `ARBITER_ONLY`；无记录 ≠ 未披露 |
| F-30 第一层 | P2 | controlled_skip 决策分母与发布分母仍不同源 | 已被更强的第二层兜住；统一分母属后续决策（m08764 §五 已批准方向，实现未做） |
| F-31/F-33 | P2 | 生产 index 阶段仍每日抛 `NameError`（中债指数靠缓存 + tx 兜底，序列停在 12-07） | 随 rc22 部署生效；部署后首轮补齐 12-08 起序列 |
| 策略有效性 | — | IC/DSR 未过验收线，榜单未被证明能稳定筛出未来优质债基 | 与工程可靠性分开验收（m08764 §十）；本轮不调策略 |

## 5. 上线方案（若获批准）

**前置身份**：`fundana:1.0.2.1` 必须与 `sha256:8bd91e52…`（rc22）逐位一致；部署前记录 `docker image inspect` 的完整 ID、`config_hash`、三个挂载点、生产 schema/generation/publication。**不得只打 tag 就 `compose up`**：`compose.yaml` 的镜像引用已参数化为 `${FUNDANA_IMAGE:-fundana:1.0.2}`，切换必须显式给出变量并核对渲染结果：

```bash
export FUNDANA_IMAGE=fundana:1.0.2.1
export FUNDANA_IMAGE_ID=$(docker image inspect -f '{{.Id}}' fundana:1.0.2.1)
docker compose config | grep -E 'image:|FUNDANA_IMAGE'   # 期望 3 处 image 与 3 处 FUNDANA_IMAGE 均为 1.0.2.1
docker image inspect -f '{{.Id}}' "$FUNDANA_IMAGE"       # 必须等于 sha256:8bd91e52724eeadca52ce6fbe2b8941cbb13586d1ae4a0d3f99afc2e4a2a4c92
```

`FUNDANA_IMAGE_ID` 会进容器环境并被备份 manifest 的 `app` 段记录，使每份状态包自带镜像身份。

| # | 步骤 | 停止条件 |
|---|---|---|
| 1 | 记录生产身份（镜像 ID / schema / generation / publication / config hash / 挂载） | 任一项读不到即停 |
| 2 | 停 scheduler，等正在运行的 daily 安全结束（`daily_lock.released_at` 非空），确认无 CLI/一次性容器在写库 | 锁未释放或仍有写入入口 → 停 |
| 3 | 用 rc22 生成**完整状态包**：DB 一致性副本 + reports 归档 + `publication_state.json` + 指针 + config 三件套 + freeze/state + raw，`--no-prune`，label `pre-1.0.2.1` | verify 任一项失败 → 停 |
| 4 | 状态包移到宿主卷外目录并标记 PROTECTED（不参与 prune） | 仍在生产卷内 → 停 |
| 5 | 隔离卷恢复该状态包 + 启动 API + 真实 HTTP 校验（healthz / health/daily / funds / rankings / publications/current） | 任一接口非 200 或发布读取不一致 → 停 |
| 6 | 用**生产副本**执行 0050→0051 迁移（`bootstrap --migrate`），核对行数与 `verify --db` | 行数变化 / verify 失败 → 停 |
| 7 | 停 api，切镜像到 `sha256:8bd91e52…`（rc22），启动 api | 启动失败或 health 非 ok/warn → 停 |
| 8 | 校验 schema 实为 0051、历史发布可读、`verify --db` ok、指针/state 一致 | 任一失败 → 停 |
| 9 | 启动 scheduler（`FUNDANA_DAILY_AT=07:30`，catch-up 窗口内不重复已完成的 07:30） | 心跳不更新 → 停 |
| 10 | 按正常分支跑一次 daily（不带 `--force`、不关门禁、不强制新 generation），观察自然窗口 | 出现未处理阻断 → 按 §6 回滚 |

**维护窗口估算（按 §3.2 实测）**：状态包 24 分钟 + verify 11 分钟 + 隔离恢复 13 分钟 + API 校验 2 分钟 + 迁移秒级 + 切镜像启动与接口 5 分钟 ≈ **55–60 分钟**，另留 30 分钟回滚余量。若批准把「恢复演练」挪到窗口前预先完成（用同一份状态包），窗口内可压到 **40 分钟**。

## 6. 回滚方案

**禁止**：只恢复数据库而保留不匹配的新版 reports；在旧镜像与 0051 兼容性未验证前先启动旧版正式写入；用向前重发代替原始归档恢复；直接改 generation / 删 publication / 只改符号链接。

**步骤**：①停新版所有写入（scheduler + api）②保留失败现场与新版新增数据证据（复制当前 DB 与 reports 到 `post-failure` 目录）③把 §5 步骤 3 的状态包恢复到**独立卷** ④`backup.verify` + `verify --db` 联合校验（DB / reports / 指针 / state / generation 五方）⑤`chown -R 10001:10001` ⑥启动与恢复点相符的旧镜像（rc13）⑦记录实际恢复点与数据损失范围（恢复点之后的新增净值、发布与榜单需重新采集/重发）。

**兼容性事实**（Stage 5.1 §九 实测）：1.0.1 可读 0050，但用 `--force` 会产出 `context_id NULL` 的发布并让再升级被 `validation_context` / `validation_batch` / `validation_hard_block` 拦死 → 因此回滚一律走状态包恢复，不走「旧镜像直接跑在新库上」。

## 7. 结论

**GO（可提交审批）**：代码身份可验证（132 文件 sha256 全等）、真实 0050 副本迁移与无 force 发布已通过、完整状态包方案可执行、回归 1,194 通过。

**NO-GO（本轮不部署）**：①A 轨连续三个交易日未完成（1/6 窗口）②按 m08764 §十一 本轮停在审批前。

**待用户批准的动作**：①在 12-09 21:30 与 12-10/12-11 窗口继续记账 ②批准后按 §5 执行升级 ③确认日常备份默认 `--include-raw` ④确认外置/NAS 备份目标 ⑤确认 F-30 第一层是否随 1.0.2.1 一并统一分母。

## 数字来源

- 迁移前后事实：`.hashtmp/p62_pre.json` / `.hashtmp/p62_post.json`（容器内只读查询）

## Stage 6.3 更新（2026-12-09 17:15，rc26）

| 项 | Stage 6.2（rc22） | Stage 6.3（rc26） |
|---|---|---|
| 最终候选 | `sha256:8bd91e52…` | `sha256:018fa245283eb9977f34e6306d2046cfefd683473793486f53aedaf3dd3c9dd6` |
| LABEL | 1.0.2.1-rc22 / stage62-rc22 | 1.0.2.1-rc26 / stage63-rc26 |
| 代码等价 | 132 文件全等 | 131 个 fundana py 全等 + scheduler.py `29cc0bc7…` |
| 回归 | 宿主 1,214/11/1,203；镜像 1,214/12/1,202 | 宿主 1,234/11/1,234；镜像 1,234/12/1,234 |
| 迁移目标 | 0051 | 0051 + 0052 |
| 真实副本迁移 | 0050→0051 1.081–1.125s | 0050→0051+0052（表 73，二次幂等）；0045→0052 一次应用 7 个 |
| 无 force daily | rc19 时点验证过发布 | gen96 副本两次 `controlled_skip / no_new_effective_date`（F-30 第一层生效） |
| 有变化时发布 | 未验证 | 一度被 F-38 阻断（`validation_date_alignment`，date_issue 22.15–22.95%）；**定位根因为 F-39 并修复后，rc27 回放发布 gen95 成功，date_issue 0.38%** |
| 无变化时跳过 | 未验证 | **rc27 回放第三轮 `publish_skip / no_material_change`**（signature `6b32879a…`，prev gen96） |
| 判定 | GO | **NO-GO**（G1 只有 1/6 窗口、G6 未走完；G3 已随 rc27 通过） |

**Stage 6.3 收口补正（2026-12-09 17:55，rc27）**：最终候选由 rc26 改为 **rc27** `sha256:99440f115408937fc29cf799677019e945a5ca71da9532c511d3dc7e339ed932`（RC27_IDENTICAL，宿主回归 1,238 OK / skipped 11 / 89.1s）；新增 F-39 采集层守卫（快照 showday 标签超前一天）。F-38 作为其症状关闭，不再需要新增 `snapshot_lag` 分类——原待批准的①项作废。G3（真实副本迁移+失败恢复+端到端）已满足；G1 仍差 5 个自然窗口。

**Stage 6.3 待用户批准**：①升级窗口 12-12 09:00–11:00 是否有效（需先补满 G1）②含 raw 日常备份是否默认开启（隔离实测 26m17s / 7.86GB，raw 部分仅 7.8MB，因隔离副本 raw 很小）③外置备份目标 ④多源接入申请时点 ⑤F-39 是否随 1.0.2.1 一起上线（建议是，属 P1 数据正确性）。

阻断项与最小路径见 `stage6_audit_report.md` §6 与 `stage6_next_phase_plan.md` P0。

- 四轮 daily：`.hashtmp/p62_daily1.log` … `.hashtmp/p62_daily4.log`
- 备份/恢复：`.hashtmp/p62_backup.log`、`backups/20261209T140043-rc19-rehearsal`、`backups/.../manifest.json`
- 队列公平消费：`.hashtmp/gap_fair2.py` 输出
- 回归：宿主 `.hashtmp/reg62.log`、镜像 `.hashtmp/rc19_reg.log`
- 生产只读巡检：`production_acceptance_log.md` §12

---

## Stage 6.4 追加（2026-12-09 21:20）

### 结论更新：仍为 NO-GO（G1 未满足），但阻断面已收窄

| 门 | Stage 6.3 | Stage 6.4 | 变化原因 |
| --- | --- | --- | --- |
| G1 三个真实交易日 | FAIL（1/6、0/3） | **FAIL（1/6、0/3）** | 时间未到，无变化 |
| G2 身份明确 | PASS | **PASS** | 候选改为 rc30 `sha256:b3f15ad8…`（manifest `674b28ad…`） |
| G3 真实副本端到端 | PASS | **PASS** | 新增场景 A（0050→0052 + gen97 + skip）与场景 B（0043→0052 + nav 推进 + gen95/96） |
| G4 镜像全量回归 | PARTIAL（用 rc26 数） | **PASS** | rc30 镜像内 1,266 / skipped 12 / passed 1,254 / 0 fail |
| G5 状态包一致性+恢复 | PARTIAL | **PASS（机制）** | rc30 restore 含 raw 930 文件 / 90.4MB / 364s；raw63 被 F-40 标无效 |
| G6 窗口/顺序/停止/回滚 | PARTIAL | **PARTIAL** | 方案与预算已重算（80–100min，含回滚 115–135min）；0052 未获批 |
| G7 无阻断性数据正确性问题 | PARTIAL | **PARTIAL** | F-39 关闭；F-42（部分披露阻断）未决策；F-44 未修 |
| G8 窗口足够 | PENDING | **PENDING** | 建议扩到 180min |

### 新候选 rc30 的身份与验证

- tag `fundana:1.0.2.1-rc30`，image id `sha256:b3f15ad8d4506d649bc40f9f475f11036b31d614f21766cdfd7399f919b7a178`，manifest `sha256:674b28adc624f68530253cfc3ca4c29c61682a918b47f0267115f5c94457b55e`，LABEL `1.0.2.1-rc30 / stage64-rc30`。
- 132 个源码文件（131 fundana py + `deploy/docker/scheduler.py`）与工作树 SHA256 全等；migrations 到 0052；构建期 hygiene 门禁 problems []。
- 镜像内全量回归 1,266 / skipped 12 / passed 1,254；宿主 1,266 / skipped 11 / passed 1,255。

### 本轮新增的两个阻断项

1. **F-42（P1）**：部分披露窗口 `date_issue` 6.61% → `validation_date_alignment` 阻断。canonical 未被写错，但 21:30 窗口会长期失败。三个候选（A 采集侧标未披露 + 分母隔离 / B 21:30 只采集不发布 / C 接受阻断）待用户裁决。
2. **F-43（P2）**：`input_digests` 对 `covered` +2 只即判 `material_change` → 同日多一次 generation（榜单不变）。

### 未变

F-21（Docker Desktop 随登录）DEFERRED；F-29（备份哈希 13min/7.77GB）暂缓但计入窗口预算；完整历史 PIT 仍不可宣称；EM-03、主动债基自建估值、策略参数搜索继续冻结。生产变更数量 **0**。

---

## Stage 6.5 收口（2026-12-10 09:50，最终候选 rc34）

> 本文主体是 Stage 6.2/6.3 的历史证据，保留不删；Stage 6.5 的结论以本节为准。**判定：Normal Production Readiness = NO-GO；Corrective Upgrade Readiness = READY_FOR_APPROVAL；Production Deployment = NOT_AUTHORIZED。生产变更 0。**

### 1. 最终候选身份

| 项 | 值 |
| --- | --- |
| tag | `fundana:1.0.2.2-rc34` |
| image id | `sha256:f1cb8da62d5c3ddbe743c3efef6bcd091920bf8864c46260c5e3feda8523760c` |
| LABEL | version `1.0.2.2-rc34`、revision `stage65-rc34`、created `2026-12-10T09:40:00+08:00` |
| 身份核对 | 133 个 `fundana/**/*.py` 与工作树 sha256 全等（diff 0 行）；`deploy/docker/scheduler.py` `29cc0bc7...`；`tests/test_batch_e.py` `a33da445...` |
| 回归 | 宿主 **1,319 / skipped 12 / OK（132.1s）**；镜像内 **1,319 / skipped 12 / OK（180.4s）**，0 FAIL / 0 ERROR |
| 谱系 | rc31（测试缺 tearDown）/ rc32（不含 F-45）/ rc33（symlink 探针过强致 1 failure）依次被取代；rc33 已含 F-45 修复代码，rc34 只改测试断言 |

### 2. 发布门状态（G1-G8）

| 门 | 状态 | 依据 |
| --- | --- | --- |
| G1 连续三个真实交易日 | **FAILED（0/3）** | 已发生 3 窗口：12-09 07:30 ok / 12-09 21:30 failed / 12-10 07:30 skipped |
| G2 生产一致性状态包 | **PASS（历史）/ 需重做** | Stage 5.1 的 7.62GB 包 PROTECTED；升级前须按 rc34 重做且含 raw |
| G3 独立恢复 + 真实 API | **PASS** | rc34 复证 restore 218.2s / 8,293 文件；恢复卷起 API 8/8 接口 200 |
| G4 0050→0055 迁移 | **PASS** | 隔离副本一次应用 0051-0055；幂等、quick_check ok、FK 0 |
| G5 回归 | **PASS** | 1,319 / skipped 12 / 0 fail（宿主与镜像内各一次） |
| G6 无 force 端到端 | **PASS（隔离）** | iso daily `20261210T083117-daily-7d0820` 28 阶段 ok、gen97、`verify --db ok` |
| G7 备份一致性 + 回滚 | **PASS** | 交叠被拒 + 注入被识别 + rc34 复证恢复；L1/L2/L3 见 next_phase_plan |
| G8 部署授权 | **BLOCKED** | 用户未批准，维护窗口未定 |

### 3. 本轮关闭/未关闭

- 关闭：F-37（日期下界 + 指标前断言）、F-42（方案 D 采集/发布分离）、F-44（指标失效与撤源重算）、F-45（备份 reports 符号链接假成功）、F-31（rc13 独有 POST raw 形参缺失，候选已修）。
- 部分：F-39（行级证据已落，flat_unproven 仍占 canonical 行位）、F-10（新增采集完整，历史 8,051 sha 缺文件）。
- 未变：F-29（哈希性能，暂缓）、F-30（same_day_revisions 依赖 revision 表，误跳过风险）、F-21（Docker Desktop 随登录，DEFERRED）。

### 4. 阻断与退出

1. **G8 未授权**：不部署则生产持续停滞（12-10 仍 as_of 12-04，无新发布）。
2. **生产指标已被事故改写**：`fund_metric` end=12-04 74,331 行、12-08 当前行仅 9 行；需部署 0054 后归档并重算，不得手改。
3. **F-39 残留**：需对 1,043 只多日同值基金做样本级历史接口核验，把未证比例压到告警线下。
4. **备份未含 raw**：二.1 落地前，恢复只能保证 DB/reports/state/pointer 同源。

### 5. 待裁决（D-1 至 D-5）

| 编号 | 事项 | 建议 |
| --- | --- | --- |
| D-1 | 是否批准按 rc34 执行 0050→0055 升级（≥180 分钟窗口） | 建议批准；G1 先例保留为 FAILED，升级后重新起算 |
| D-2 | 是否把日常备份改为默认 `--include-raw` | 建议先在隔离卷做一次含 raw 的恢复演练再定 |
| D-3 | 生产 12-04 basis 指标如何处置 | 部署后归档 fund_metric_invalid + 以 12-09 输入重算 |
| D-4 | 外置/NAS 备份目标 | 待用户给路径 |
| D-5 | DJ-03/TX-01 影子运行安排 | 建议独立容器连续 5 个交易日 + 每日 compare 落库 |

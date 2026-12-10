# Stage 4 · 生产备份可恢复性 + R3 发布回滚演练

- 日期：2026-12-08（演练时点 13:5x–14:1x）
- 范围：只读验证 `fund/backup/20261208T1320/` 两个 tar；所有解包/迁移/演练均在新建卷 `fundana-restore-var` / `fundana-restore-reports` 内完成
- 未触碰：生产容器 `fundana-api` / `fundana-scheduler`、生产卷 `fundana-var` / `fundana-reports`（只以 `:ro` 读取）、生产代码
- 证据文件：`fund/audit/2026-12-api-audit/stage4/` 下 `rollback_precheck.json`、`rollback_postcheck.json`、`rollback_drill.out`、`rollback_drill2.out`、`rollback_check_db.py`、`rollback_check_reports.py`、`rollback_check_raw.py`、`rollback_check_raw2.py`、`rollback_drill.py`、`rollback_drill2.py`

## 0. 结论

| 项目 | 结论 | 关键证据 |
| --- | --- | --- |
| 备份可用性 | **可用**。两个 tar 解包 RC=0，库 `integrity_check=ok`/`quick_check=ok`，reports 与 DB 完全对得上 gen 93 | 解包 61s+3s；`rollback_precheck.json` |
| 备份时点 schema | **0043**（不是 0044）：`0044/0045` 是 13:24 部署时才应用，13:20 的备份自然停在 0043 | `schema_migration` 最高 `0043_publication_attempt.sql` |
| 0043 → 0045 迁移 | **可迁移**。`fundana:1.0.1` 对恢复库 `db.migrate` 0.4s 应用 0044+0045，迁移后 integrity ok、计数不变 | `applied=["0044…","0045…"]` |
| raw 一致性 | **94.3% 可恢复，5.7% 永久丢失**：5,729 个 `last_raw_sha256` 在 `raw_object` 与 raw 目录同时缺失（T08 原样复现） | 5,729/100,789，其中 5,272 行 `last_status=ok` |
| reports 一致性 | **完全一致**：指针指向 gen 93 revision 存在、`validated.json` 8 个榜 counts 与 `screen_pick` 逐一相等、254 个文件 0 缺失、属主 10001 保留 | `counts_match_db=true`、`validated_files_missing=0` |
| R3 回滚能力 | **无官方能力**：无 `rollback`/`restore` 命令，无回滚函数；只有 `pointer.write` 原语 + `--allow-older`（只放行单调性门禁） | 全仓 grep；`cli.py:737` |
| R3 演练 | **`fundana verify` 发现不了，`guard.verify_committed` 能发现**。只回指针后 verify 仍 `ok=true`，guard 报 5 条不一致 | `rollback_drill.out` |
| 回滚后 DB 是否要同步改 | **必须**。publication 表无 current 标志，当前 = `max(generation)`；指针+state 都改了仍报 `generation_mismatch/publication_id_mismatch/publication_run_mismatch` | `rollback_drill2.out` |
| 镜像回退 1.0.0 | **可读 0045 库，无报错**。`db.migrate` 返回 `[]`（不降级），publication/screen_pick 读取正常；但 1.0.0 缺 T08 修复 | 见 §7 |
| 最大缺口 | ①备份不含 13:27 的 gen 94（RPO 落后一轮发布）②raw 文件层只有 308 个 gz，不能当 raw 备份用 ③无回滚命令、`fundana verify` 校验盲区 ④解包后属主/权限需修，否则 `db.connect` 直接失败 | 见 §8 |

## 1. 备份完整性与解包

| 项 | 值 |
| --- | --- |
| `fundana-var-20261208T1320.tar.gz` | 2,088,448,214 B，sha256 `1ffcfeda456afce9d9cdb31ce070adbafceb5ad8d3c82ae35c72782714eeb90d` |
| `fundana-reports-20261208T1320.tar.gz` | 36,742,653 B，sha256 `078aabf80905a51c95843d530ecc7103753247cf879957eb4880018718ddd117` |
| var tar 内容 | 单文件 `db/fundana-backup-20261208T1320.db`（7,388,958,720 B）+ `raw/sha256`(308 gz) + `freeze` + `state` + `logs` |
| reports tar 内容 | `analysis/ publication_state.json .publication_current(symlink) runs/ screen/` |
| 解包 var（alpine:3 + tar -xzf） | RC=0，**61s**，解包后 `du -sb` = 7,609,368,079 B |
| 解包 reports | RC=0，**3s**，`du -sb` = 456,008,585 B |
| 总恢复到可启动 | 解包 64s + 库文件复制 7s + 迁移 0.4s ≈ **71s**（校验另计） |

**解包权限陷阱（重要）**：busybox tar 以 root 解出后目录为 `root:root 755`，容器以 uid 10001 启动时 `db.connect` 执行 `PRAGMA journal_mode=WAL` 会直接抛
`sqlite3.OperationalError: attempt to write a readonly database`（`fundana/db.py:48`）。
必须 `chown -R 10001:10001` 且 db 目录可写（生产是 777）才能启动。首次迁移就踩到，修正后通过。

**符号链接保真**：`.publication_current` 解出后仍是符号链接（内容正确），但属主变成 `root:root`（busybox tar 不对 symlink 做 lchown）。功能无影响，属保真缺口。

## 2. 数据库校验

### 2.1 备份原样（immutable=1 只读，`rollback_precheck.json`）

| 检查 | 结果 |
| --- | --- |
| `PRAGMA integrity_check` | **ok** |
| `PRAGMA quick_check` | **ok** |
| page_count / freelist / journal_mode | 1,803,945 / 0 / `delete` |
| schema_migration 最高 | **0043_publication_attempt.sql** |
| publication 最新 | generation **93**，`63ca7dd660cc45368fed0be0a4e5b3df`，run `20261204T213226-screen-238bb0`，nav_as_of 2026-12-04 |
| publication 行数 | 92（generation 1..93，**缺 87**） |
| 表数 | 65 |
| `run_context` / `universe_scope` | **不存在**（0043 库） |
| `nav_cross_check` | 无 `pair_kind/basis/date_a/date_b` 列 |
| 计数 | screen_run 128、screen_pick 40,443、run 342、publication 92、raw_object 91,371、source_state 100,790、nav_cross_check 398,916、fetch_log 103,856 |
| 最新 screen_run | `20261208T073224-screen-75f289`（07:32）——13:27 那轮不在备份里 |

### 2.2 迁移到 0045（fundana:1.0.1）

```
connect_sec=0.0  migrate_sec=0.4
applied=["0044_run_context_and_cross_semantics.sql","0045_run_context_screen_link.sql"]
```

迁移后（`rollback_postcheck.json`）：

| 检查 | 结果 |
| --- | --- |
| integrity_check / quick_check | **ok / ok** |
| journal_mode / page_count | `wal` / 1,806,517 |
| schema 最高 | **0045_run_context_screen_link.sql** |
| 表数 | 67 |
| `run_context` | 存在，**0 行**；列含 `screen_run_id`（0 个非空） |
| `universe_scope` | 存在，**0 行** |
| `nav_cross_check` | 新增 4 个可空列，既有 398,916 行不变 |
| publication / screen_pick | 与迁移前**完全一致**（93 / 40,443） |

结论：**「0044 的备份 + 0045 迁移」不成立，实际是「0043 的备份 → 0044 → 0045」一次补齐两版**，新镜像可正常迁移，且迁移是纯增量（新表 + 可空列），不动既有数据。

## 3. raw 一致性（复现 T08）

统计口径：`source_state.last_raw_sha256` 非空行 × `raw_object` 表 × `raw/sha256/<前2位>/<sha>.gz`。

| 组合 | 行数 | 占比 |
| --- | --- | --- |
| DB 有 + 文件有 | 210 | 0.21% |
| DB 有 + 文件无 | 94,850 | 94.11% |
| **DB 无 + 文件无** | **5,729** | **5.68%** |
| DB 无 + 文件有 | 0 | 0 |

- `raw_object` 共 91,371 行（gz blob 在库里，**在备份里，可恢复**）；raw 目录只有 **308 个 gz**（63.5 MB），与生产当前 361 个（72.4 MB）同源——T08 报告里的「308 个 gz，64 MB」即此。
- **文件层不是 raw 备份**：`put_raw`（`fundana/db.py:157`）同时写库与文件，但盘上只剩 308 个，说明历史上被清理过；恢复 raw 内容只能依赖 `raw_object` 表（在 DB 内）。
- 5,729 个彻底丢失的分布：
  - 按源：`em_zqcc_year` 2,318、`csrc_lifecycle_pdf` 1,564、`csrc_lifecycle` 730、`em_gmbd` 589、`em_jjfl` 144、`em_jjjl` 119、`em_pzd` 109、`em_zqcc` 73
  - 按状态：**`ok` 5,272**（会走 T08 的永久缓存失败路径）、`parse_failed` 348、`provider_null` 109
- 样例：`em_rank / -` sha `a00d0e6e…b395`、`em_pzd / 000108` sha `3b20843a…d17e2`（多个 key 共用同一 sha，后端收费份额的空响应）。

结论：备份本身没坏，T08 的洞在**备份之前就存在**；1.0.1 的 `_cached_body`（`fundana/fetch/http.py:100`）会把缺失对象当未命中回落网络，所以 5,272 行不会永久卡死——但**回滚到 1.0.0 就会重新踩坑**（见 §7）。

## 4. reports 与 DB 一致性（`rollback_check_reports.py`）

| 检查 | 结果 |
| --- | --- |
| `.publication_current` 是否符号链接 | **是**，目标 `runs/20261204T213226-screen-238bb0/revisions/63ca7dd660cc45368fed0be0a4e5b3df` |
| `publication_state.json` | gen 93 / `63ca7dd6…` / run `20261204T213226-screen-238bb0` / committed_at 2026-12-04T21:33:06+08:00 / file_count 254 |
| 指针目标目录存在 | **是** |
| `validated.json` 存在 / schema_version | 是 / 1 |
| `validated.json` 文件清单缺失 | **0**（254 个全在） |
| counts vs DB `screen_pick` | **8 个榜逐一相等**（core 47、core10 10、enhanced 12、stable 36、long 20、watch 108、locked 11、rookie 30）→ `counts_match_db=true` |
| publication 表 top3 的 `revision_path` 是否都在 reports 卷 | 93/92/91 **全部存在** |
| 属主 | 目录/文件/`validated.json` = **10001:10001** 保留；仅 symlink 变 root:root |

**gen 94 说明**：备份库里没有 generation 94（备份 13:20 < 发布 13:27），恢复出的 reports 卷里也没有 `runs/20261208T132728-screen-4553f3`。gen 94 的 revision `48069f312c1548bea388553e2815cfc2` **只存在于生产 reports 卷**，不在备份集内。因此「var+reports 成对恢复」得到的是自洽的 gen 93 系统，代价是丢掉今天 13:27 的那次发布。

## 5. R3 发布回滚演练

### 5.1 代码里有什么（`fund/fundana/publish/`）

- **没有** `rollback` / `restore` 子命令，也没有同名函数（`cli.py` grep 仅命中注释与 `--allow-older` 文案）。
- 唯一原语：`pointer.write(root, name, rel)`（`publish/pointer.py`）——tmp + `os.replace` 原子切换，`read()` 带逃逸/存在性校验。
- `commit.commit(cfg, built, run_id, conn, allow_older=False)`（`publish/commit.py:42`）：gate blocked 拒绝；`check_nav_asof_monotonic` 禁旧 as_of 覆盖（文案「如需回滚请显式 --allow-older」）；generation = 读 `reports/publication_state.json` 旧值 + 1；写指针 → 写 state → `INSERT publication … ON CONFLICT(publication_id) DO UPDATE`。
- `verify.verify(cfg, full=True)`（`publish/verify.py:39`）：**只**校验当前指针指向 revision 的 `validated.json`（schema_version==1、逐文件 size/sha256、gate 状态），**不读 DB**。
- `guard.verify_committed(conn, cfg, run_id, revision_id=None)`（`publish/guard.py:137`）：回读指针 → manifest，比 publication_id/run_id/各榜 counts，再比 `publication` 表 `max(generation)` 行、`publication_state.json` 的 generation/publication_id、nav_as_of。只读。
- `publication` 表无 current 标志（`migrations/0001_init.sql:427`），**「当前发布」= `ORDER BY generation DESC LIMIT 1`**。

### 5.2 演练 A：只把指针指回上一代（`rollback_drill.out`）

环境：恢复库（已迁 0045）gen 93，指针写回 gen 92 `47431e32232e4647a481b9fbfdbec99d`。

| 校验 | 结果 |
| --- | --- |
| `verify(full=True)` @ 回滚后 | **`ok=true`**，checked 247，problems `[]` ← **发现不了指针/DB 漂移** |
| `guard.verify_committed(…, run93)` | `ok=false`，5 条：`pointer_points_elsewhere`、`manifest_run_mismatch`、`count_mismatch[bond_core] db=47 validated=45`、`[bond_enhanced] 12 vs 11`、`[bond_locked] 11 vs 12`、`[bond_stable] 36 vs 33`、`[bond_watch] 108 vs 104` |
| `guard.verify_committed(…, run92)` | `ok=false`：`publication_run_mismatch`（DB 仍指 93 的 run）、`publication_nav_as_of_mismatch`（db=2026-12-04 vs screen_run=2026-12-03） |
| 指针写回 93 | `guard` 恢复 `ok=true`，counts 与 93 一致 |

### 5.3 演练 B：指针 + `publication_state.json` 都同步（`rollback_drill2.out`）

| 校验 | 结果 |
| --- | --- |
| `guard.verify_committed(…, run92)` | 仍 `ok=false`：`generation_mismatch: state=92 db=93`、`publication_id_mismatch: state=47431e… db=63ca7d…`、`publication_run_mismatch`、`publication_nav_as_of_mismatch` |

→ **指针、state、DB 三者缺一不可**；只改文件系统（指针/state）而不动 `publication` 表，guard 一定报错。

### 5.4 最小安全做法（未在生产执行）

1. **冻结**：停 `fundana-scheduler`，确保没有并发 `commit`（`pointer.write` 原子但 state 与 DB 是分开写的，中间态不自洽）。
2. **留底**：`readlink .publication_current`、`cp publication_state.json`、`sqlite3 .backup` 只导 `publication`/`publication_gate`/`publication_attempt` 三表。
3. **切指针**：`pointer.write(root, cfg 的 commit_pointer, <目标 revision_path>)`（原子，失败不动原指针）。
4. **同步 state**：按目标 revision 的 `validated.json` + `publication` 行重写 `publication_state.json`（generation/publication_id/run_id/revision_path/committed_at/file_count）。
5. **同步 DB（必须）**，三选一：
   - **E1 追加新行（理论上最优，实际不可行）**：`publication_id` 是主键，不能重插旧行；`commit()` 的 `ON CONFLICT(publication_id) DO UPDATE` 也只更新同一 id。用新 uuid 追加会让 `validated.json` 里的 publication_id 对不上（传 revision_id 时 guard 报 `pointer_points_elsewhere`）。
   - **E2 提升旧行（改动最小，推荐给「回滚后仍要能通过 guard」的场景）**：`UPDATE publication SET generation=(SELECT MAX(generation)+1 FROM publication) WHERE publication_id=<目标>`，state 的 generation 同步改成新值。代价：generation 序号不再按时间单调，`screening_snapshot.generation` 会与 publication 不一致（需 `tracker.rebuild`）。
   - **E3 删除式**：`DELETE FROM publication WHERE generation > N`，state 回到 N。简单，但抹掉审计链（`publication_attempt` 仍在），且 tracker 的快照/事件需一并回退。
6. **验收**：`guard.verify_committed(conn, cfg, <目标 run_id>, <目标 publication_id>)` 必须 `ok=true`；再跑 `publish.verify(full=True)` 确认文件自洽。
7. **反向**：把第 2 步的留底写回，重跑 guard。

> 本次演练**未**修改恢复库的 `publication` 表（按要求），所以只验证到「不同步 DB 必被抓」为止。

### 5.5 官方替代路径：向前重发（forward re-publish）

`fundana publish --run-id <旧 run> --allow-older --allow-republish`：
- 生成**新 generation**（不回退序号），指针指到新 revision → DB/指针/state 天然自洽，不需要 §5.4 的外科手术；
- 但 `build` 是从**当前 DB** 重新生成产物，**不是**归档 revision 的字节级复制（revision_id 是新的 uuid）；
- `--allow-older` 只放行 nav_as_of 单调性门禁；`--allow-republish` 只放行同一 run 重复发布；
- `tracker.update_after_publish` 对早于最新快照的 business_date 直接 `skipped=older_business_date`，不会把跟踪榜倒回去。

**建议**：R3 的正式预案写「向前重发」，§5.4 的指针回退只作为「内容已被污染、必须先止血」的应急手段，且必须由 §5.4 第 6 步的 guard 验收。

## 6. 镜像回退：fundana:1.0.0 读 0045 库

```
applied_by_1.0.0= []                       # 1.0.0 自带迁移只到 0043，对 0045 库是 no-op（不降级）
publication_top= gen 93 / 63ca7dd6… / 20261204T213226-screen-238bb0
screen_pick= 40443   screen_run= 128
cross_cols= [... , 'pair_kind','basis','date_a','date_b']   # 新列可见但不被旧代码引用
schema_max= 0045_run_context_screen_link.sql
OK
```

- **无报错**：0044 只加 `universe_scope`/`run_context` 两张表 + `nav_cross_check` 4 个**可空**列；0045 只加 `run_context.screen_run_id`（可空）+ 索引 → 对 1.0.0 纯增量。
- 1.0.0 里所有 `nav_cross_check` 查询都是显式列名（`validate/cross.py`、`api/decision.py:406`、`api/quality.py:89`、`api/server.py:1150`），没有 `SELECT *` 按位置取值，新增列不会错位。
- **代价**：1.0.0 没有 `_cached_body`（T08 未修），回退后 `csrc_lifecycle_pdf` 等 5,272 个 `ok` 行的缓存命中会重新抛 `KeyError: raw_object 不存在`，生命周期阶段永久失败；同时 1.0.0 不会写 `run_context`/`universe_scope`（降级期这两张表保持空）。
- 结论：**镜像回退可行（不炸库），但不是无损回退**——它把 T08 的洞重新打开，且丢掉 0044/0045 带来的运行上下文记账。

## 7. 缺口清单

1. **RPO**：备份集停在 gen 93（2026-12-04 的榜），13:27 的 gen 94 及其 screen_run 不在备份里。若真回滚，对外内容会退 4 天。备份策略需明确「发布后立即补一次备份」或「备份前先确认无待发布 run」。
2. **raw 文件层不可当备份**：盘上只有 308 个 gz，而 `raw_object` 有 91,371 个。恢复 raw 只能靠 DB 内 blob；备份脚本若哪天排除 `raw_object` 表就彻底没救。
3. **5,729 个 sha 永久丢失**（5,272 行 `ok`）：T08 的因，1.0.1 的 `_cached_body` 只是止血；这些行的缓存命中要等下一次网络重抓才会自愈，且 `csrc_lifecycle_pdf`（1,564）`ttl_days=3650`，不主动触发就一直不会重抓。
4. **无回滚命令**：R3 预案不能写成「执行 rollback」，只能写成「向前重发」+ 应急手工指针回退（§5.4）。
5. **`fundana verify` 是校验盲区**：它只看文件自洽，指针/state/DB 三者漂移时依然 `ok=true`（演练 A 已证）。建议在 `verify` 里挂一个可选的 `--db` 分支调 `guard.verify_committed`。
6. **解包权限**：恢复流程必须含 `chown -R 10001:10001` + db 目录可写，否则容器起不来（`attempt to write a readonly database`）。
7. **符号链接属主**：busybox tar 不 lchown，`.publication_current` 变 root:root；如需严格保真，用 GNU tar 或解包后 `chown -h`。
8. **迁移版本假设有误**：任务书假设备份是 0044，实测 0043——验收清单里应写「备份的 schema 版本由备份时点决定，不预设」。

## 8. 实际执行的命令（关键部分）

```bash
# 1) 新建隔离卷
docker volume create fundana-restore-var
docker volume create fundana-restore-reports

# 2) 解包（源只读挂载，目标为新卷）
docker run --rm -v fundana-restore-var:/dst \
  -v "C:/Users/nick/Documents/fund/backup/20261208T1320:/src:ro" alpine:3 \
  sh -c 'time tar -xzf /src/fundana-var-20261208T1320.tar.gz -C /dst'      # RC=0 61s
docker run --rm -v fundana-restore-reports:/dst \
  -v "C:/Users/nick/Documents/fund/backup/20261208T1320:/src:ro" alpine:3 \
  sh -c 'time tar -xzf /src/fundana-reports-20261208T1320.tar.gz -C /dst'  # RC=0 3s

# 3) 备份库只读预检（immutable=1）
docker run --rm -v fundana-restore-var:/data:ro -v ".../stage4:/work:ro" \
  --entrypoint python fundana:1.0.1 /work/rollback_check_db.py \
  /data/db/fundana-backup-20261208T1320.db immutable

# 4) 复制成可写库并修权限，再迁移
docker run --rm -v fundana-restore-var:/data alpine:3 \
  sh -c 'cp /data/db/fundana-backup-20261208T1320.db /data/db/fundana.db; \
         chown 10001:10001 /data/db/fundana.db; chmod 777 /data/db'
docker run --rm -v fundana-restore-var:/app/var --entrypoint python fundana:1.0.1 -c \
  "from fundana.config import load_config; from fundana import db; \
   c=db.connect(load_config()); print(db.migrate(c))"

# 5) 迁移后复检 / reports 一致性 / raw 一致性
docker run --rm -v fundana-restore-var:/data -v ".../stage4:/work:ro" \
  --entrypoint python fundana:1.0.1 /work/rollback_check_db.py /data/db/fundana.db
docker run --rm -v fundana-restore-reports:/reports:ro -v fundana-restore-var:/data:ro \
  -v ".../stage4:/work:ro" --entrypoint python fundana:1.0.1 /work/rollback_check_reports.py
docker run --rm -v fundana-restore-var:/data:ro -v ".../stage4:/work:ro" \
  --entrypoint python fundana:1.0.1 /work/rollback_check_raw.py /data/db/fundana-backup-20261208T1320.db

# 6) R3 演练（指针回退 → guard 校验 → 复位）
docker run --rm -e PYTHONPATH=/app -w /app -v fundana-restore-var:/app/var \
  -v fundana-restore-reports:/app/reports -v ".../stage4:/work:ro" \
  --entrypoint python fundana:1.0.1 /work/rollback_drill.py
docker run --rm -e PYTHONPATH=/app -w /app -v fundana-restore-var:/app/var \
  -v fundana-restore-reports:/app/reports -v ".../stage4:/work:ro" \
  --entrypoint python fundana:1.0.1 /work/rollback_drill2.py

# 7) 镜像回退：1.0.0 读 0045 库
docker run --rm -v fundana-restore-var:/app/var --entrypoint python fundana:1.0.0 -c \
  "from fundana.config import load_config; from fundana import db; ..."

# 8) 备份文件校验
sha256sum /c/Users/nick/Documents/fund/backup/20261208T1320/*.tar.gz
```

演练结束后恢复卷状态：`fundana-restore-var`（库已迁 0045）、`fundana-restore-reports`（指针已复位到 gen 93，`publication_state.json` 已还原）。

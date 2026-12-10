# 第五阶段备份与恢复验证报告（stage5_backup_restore_report）

生成时间：2026-12-08 17:25（Asia/Shanghai）
范围：`fundana/backup.py`、`deploy/docker/scheduler.py` 的备份接线、`compose.yaml` 的 `./backups` 卷、真实规模备份与隔离恢复演练。
**本阶段未对生产卷写入、未停生产容器、未迁移生产库。**

## 1. 结论

| 项 | 结果 | 证据 |
| --- | --- | --- |
| 卷外备份 | 通过 | 宿主 `fund/backups/`，`paths.out_inside_production_volume=false` |
| 备份完整性 | 通过 | 逐文件 size+sha256、`quick_check=ok`、manifest 与副本逐项比对 |
| **备份自洽性（reports↔DB）** | 通过（本次新增） | `reports.consistent_with_db=true`，两侧 generation 同为 93 |
| 恢复可启动 | 通过 | `restore()` 返回 `startable=true`、`report_files=7860` |
| 恢复后联合校验 | 见 §4.2 | 错配体 `ok=false`（按预期拦住），一致体恢复后 `ok=true` |
| 自动备份接线 | 通过（逻辑测试） | `SchedulerBackupTest` 4 项 + 健康三判据 |
| 保留策略 | 逻辑通过，真实规模待观察 | `prune_old` 单测；生产首轮后核对 7 日/4 周 |

一句话：**备份能产出、能校验、能从卷外恢复；并且现在会主动拦截「库旧产物新」这种自相矛盾的备份。**

## 2. 备份能力（代码事实）

`fundana/backup.py`（338 行）：

- `create(cfg, out_root, keep_daily=7, keep_weekly=4, include_raw=False, include_reports=True, label=..., prune=True)`
  - 库：`sqlite3` 在线备份 API（`_copy_db`），不阻塞采集；副本落盘后 `PRAGMA journal_mode=DELETE` 清 WAL 尾巴 + `quick_check`。
  - reports：`tar.gz`（compresslevel=3）；config：`app.yaml`/`source_registry.yaml`/`field_policy.yaml` 三件套。
  - manifest：`artifacts[{name,bytes,sha256}]`、`db` 事实（schema/generation/publication_id/status/nav_as_of/funds/nav_rows/latest_run/quick_check）、**`reports` 事实（§3）**、`app`（code_version/config_hash/镜像 tag 与 id/hostname）、`paths.out_inside_production_volume`。
- `verify(path)`：逐文件 size+sha256 → 库 `quick_check` → manifest 里的 generation 与副本实际 `MAX(generation)` 比对 → **reports generation 与库 generation 比对** → 备份落在生产卷内直接报警。
- `restore(path, target_dir, overwrite=False)`：先 `verify`，再复制库、解 reports，返回 `restore_s/db_copy_s/reports_extract_s/recovery_point{generation,nav_as_of,schema_version,reports_generation,reports_consistent}/report_files/startable`。
- `prune_old(out_root, keep_daily, keep_weekly)`：保留最近 7 份日备 + 最近 4 个 ISO 周（每周最后一份）。

调度与运维接线：

- `deploy/docker/scheduler.py`：`FUNDANA_BACKUP_DIR` 非空时，daily 退出码为 0 后立即跑 `python -m fundana backup`；`FUNDANA_BACKUP_MIN_INTERVAL_HOURS`（默认 20h）限频；心跳 `extra` 带 `last_backup_at/last_backup_exit/backup_dir`。
- `check_health`：从未成功备份 / 超过 `FUNDANA_BACKUP_STALE_HOURS`（默认 30h）/ `last_backup_exit` 非 0 且非 -1 → 不健康。
- `compose.yaml`：scheduler 挂 `./backups:/backup`；另有一次性服务 `fundana-backup`（`profiles: ["ops"]`）。
- CLI：`python -m fundana backup --out DIR [--label L] [--keep-daily N] [--keep-weekly N] [--include-raw] [--no-reports] [--no-prune]`、`--verify DIR`、`--restore DIR --target DIR`、`--latest`。

## 3. 本轮修掉的三个真缺陷（都由真实规模演练逼出来）

### 3.1 manifest 读的是活库，不是副本

首轮 `drill-real` 备份期间我并发迁移了源库，manifest 记 `schema_version=0050`，而副本里实际是 `0043` —— 备份把「自己不是的那个版本」写进了账。改为 `_db_facts(db_path)` 只读副本（`create()` 传 `dst_path`）。

### 3.2 备份没有 reports↔DB 交叉核对（会产生自相矛盾的备份）

`drill-real` 那份备份里：**库是 13:19 快照（generation 93）**，**reports 是当时生产在用的卷（generation 94，12-08 13:28 发布）**。恢复后指针指向 DB 里根本不存在的发布，`verify --db` 直接报：

```
run_mismatch: DB 20261204T213226-screen-238bb0 != manifest 20261208T132728-screen-4553f3
```

新增 `_reports_facts(report_root)`：读 `.publication_current`（symlink/文本）→ revision；revision 的 `validated.json` → publication_id/run_id；`publication_state.json` → generation（**生产 validated.json 里没有 generation 字段**）与 `pointer_matches_state`。写进 manifest 并与库 generation 比：`consistent_with_db`。`verify`/`restore` 遇到不一致直接 `ok=false`，问题码 `reports_db_generation_mismatch` / `reports_inconsistent_at_backup`。

### 3.3 只读挂载的 WAL 库连读都读不了

`-v fundana-var:/app/var:ro` 跑备份：`sqlite3.OperationalError: unable to open database file`。SQLite 读 WAL 库要写 `-shm`，`:ro` 挂载下 `mode=ro` URI 也一样失败（实测，两条路都失败）。
结论：**备份必须读写挂载 `/app/var`**（在线备份 API 与采集并发是安全的），`stage5_production_readiness.md` §2.1 的命令已按此更正，并把它列为前置条件 C6。`_copy_db` 保留 `mode=ro` 回退（对干净关闭的非 WAL 库仍有用）。

## 4. 真实规模演练

隔离卷 `fundana-drill`（7.4GB 库，来自第四阶段宿主 tar `fundana-var-20261208T1320.tar.gz`，解包后 `chown 10001`），reports 卷 `fundana-reports93`（同批次 `fundana-reports-20261208T1320.tar.gz`，指针 gen 93）。宿主 bind 挂载 `C:/Users/nick/Documents/fund/fund/backups`。

### 4.1 备份两次

| 批次 | 目录 | 耗时 | total_bytes | 库 generation | reports generation | consistent_with_db | verify |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 错配体（旧行为） | `20261208T154643-drill-real` | 22m2s | 7,440,270,929 | 93 | 94（生产在用卷） | 未记录 | `ok=true`（当时还没有交叉核对） |
| 一致体（修复后） | `20261208T165237-drill-consistent2` | 21m40s | 7,529,287,843 | 93 | 93 | **true** | **`ok=true`、problems=[]** |

一致体的 artifacts：`fundana.db` 7,480,721,408B、`reports.tar.gz` 48,546,934B、config 3 个；`db.quick_check=ok`、`funds=9215`、`nav_rows=10,434,860`、`nav_as_of=2026-12-07`；`reports.pointer_matches_state=true`、`generation_source=publication_state.json`。

耗时归因：宿主 bind mount 实测约 10MB/s（7.4GB 复制 ~12min），reports 打包 ~1min，其余为校验与 sha256。

### 4.2 恢复两次

**(a) 错配体 → 卷 `fundana-restore`**

```json
{"ok": true, "problems": [], "restore_s": 832.0, "db_copy_s": 715.2,
 "reports_extract_s": 3.9, "report_files": 7860, "startable": true,
 "recovery_point": {"generation": 93, "nav_as_of": "2026-12-07", "schema_version": "0050_publication_recovery.sql"}}
```

- 恢复后 `PRAGMA quick_check=ok`；副本实际 schema `0043`（manifest 写 0050 是 §3.1 的账错）。
- 在该卷上跑 `bootstrap --migrate`：应用 0044–0050，表数 73。
- 再跑 `verify --db`：**`ok=false`**，`run_mismatch: DB 20261204T213226-screen-238bb0 != manifest 20261208T132728-screen-4553f3`。
- 判读：恢复机制本身可用（能起、能迁移），但这份备份**本身是自相矛盾的**，联合校验按设计拦住了它。这条正是 §3.2 的修复动因。

**(b) 一致体 → 卷 `fundana-restore2`**

```json
{"ok": true, "problems": [], "restore_s": 770.6, "db_copy_s": 618.7,
 "reports_extract_s": 3.5, "report_files": 7597, "startable": true,
 "recovery_point": {"generation": 93, "nav_as_of": "2026-12-07",
                    "schema_version": "0050_publication_recovery.sql",
                    "reports_generation": 93, "reports_consistent": true}}
```

- 恢复后 `/restore/reports/.publication_current` → `runs/20261204T213226-screen-238bb0/revisions/63ca7dd6…`，`publication_state.json` generation 93，两侧一致。
- `bootstrap --migrate`：`迁移: 无新增`，表数 73（副本本来就是 0050）。
- `verify --db`：**`ok=true`**，指针/state/DB 三方 generation 93、publication_id `63ca7dd6…`、run `20261204T213226-screen-238bb0` 全部对齐。

### 4.3 恢复语义判读

| 备份 | 能恢复 | 恢复后自洽 | 结论 |
| --- | --- | --- | --- |
| 错配体（库 93 / reports 94） | 是（832s，可启动） | **否**（`run_mismatch`） | 恢复机制没问题，但这**不是一份可用的备份**；交叉核对上线后此类备份会在 `verify` 阶段就被拦住，不会等到恢复才发现 |
| 一致体（库 93 / reports 93） | 是（770.6s，可启动） | **是**（`verify --db ok=true`） | 可直接作为回退依据 |

**踩坑（已记录，避免下次重复）**：镜像里 `/app/var`、`/app/reports` 是**真实目录**，用 `ln -sfn /restore/var /app/var` 会变成 `/app/var/var` 嵌套符号链接 —— 迁移会**在镜像层里新建一个空库**（当时显示"应用 0001–0050、表数 73"），`verify --db` 则因为指针根本不在 `/app/reports` 而报 `publication_unavailable`。正确做法是先 `rm -rf /app/var /app/reports` 再建链接（或直接把卷挂到这两个路径）。

## 5. 恢复时间与恢复点

| 指标 | 错配体 | 一致体 |
| --- | --- | --- |
| 完整恢复（restore_s） | 832.0s ≈ 13m52s | 770.6s ≈ 12m51s |
| 其中库复制 | 715.2s | 618.7s |
| 其中 reports 解包 | 3.9s（7,860 文件） | 3.5s（7,597 文件） |
| 可启动 | 是 | 是 |
| 迁移到最新 schema | 应用 0044–0050（原库 0043） | 无新增（原库 0050） |
| 恢复后 `verify --db` | **ok=false**（`run_mismatch`，按设计拦住） | **ok=true** |
| 恢复点 generation | 93（2026-12-04 发布 / nav 12-07） | 93（同） |

> 宿主 bind mount 是这套数字的主要瓶颈；生产恢复若走本地卷 `docker cp`/卷内复制会明显更快。这里刻意按"最慢路径"取值。

## 6. 边界与未覆盖

- **同一台机器、同一块磁盘**：宿主 `fund/backups/` 与 Docker 卷在同一物理盘，属"出卷"但不是"异机/异地"。要抗磁盘故障必须外置（需你定目标：外置盘 / NAS / 对象存储）。
- **保留策略**：`prune_old` 只有单测（7 日 + 4 周、同日多份只留一份）；真实规模未跑到 7 天，等生产首轮后核对。
- **自动备份**：只有逻辑测试（`SchedulerBackupTest` 4 项）与健康三判据；生产真跑要等部署后。
- **raw 原始响应的备份**：`--include-raw` 未在真实规模演练（体积大）；默认不备份，raw 缺失由 `raw_evidence` 巡检兜底。
- **恢复后服务启动验证**：只验证了迁移 + `verify --db`，没有把 api 指到恢复卷上跑一次真实请求（避免与生产端口/卷混淆）。

## 7. 上线时的备份操作（已写进 readiness §2.1）

```bash
cd C:/Users/nick/Documents/fund/fund
docker run --rm --user 0 --entrypoint python \
  -v fundana-var:/app/var \                # 必须读写！WAL 需要 shm
  -v fundana-reports:/app/reports:ro \
  -v C:/Users/nick/Documents/fund/fund/backups:/backup \
  fundana:1.0.2-rc5 -m fundana backup --out /backup --label pre-1.0.2
docker run --rm --user 0 --entrypoint python \
  -v C:/Users/nick/Documents/fund/fund/backups:/backup \
  fundana:1.0.2-rc5 -m fundana backup --verify /backup/<时间戳>-pre-1.0.2
```

通过标准：`ok=true`、`problems=[]`、`reports.consistent_with_db=true`、`paths.out_inside_production_volume=false`。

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


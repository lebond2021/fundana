# 备份与回滚验证报告

- 演练环境：独立卷 `fundana-restore-var` / `fundana-restore-reports` + 独立容器，**未触碰生产卷**（生产库仅以 `:ro` 挂载读取）
- 演练依据：`fund/audit/2026-12-api-audit/stage4/rollback_notes.md`（含全部命令与输出）

## 1. 备份资产盘点（先说清楚「有什么」）

| 资产 | 事实 | 判定 |
|---|---|---|
| 数据库副本 | `/app/var/db/fundana-backup-20261208T1320.db`，7,388,958,720 B，创建 13:19（部署前） | 可用，但**与生产库同卷** |
| 该副本的 schema | `MAX(version)=0043_publication_attempt.sql` | 部署前状态，**不含 0044/0045** |
| 该副本的内容 | 最新 publication = **gen 93**（12-04 的榜），最新 screen_run = 12-08 07:32 失败轮 | **不含 gen 94**（13:27 才发布） |
| reports 归档 | 独立 tar，456,008,585 B，sha256 `078aabf8…ddd117` | 与 gen 93 对齐 |
| var 归档 | 独立 tar，7,609,368,079 B，sha256 `1ffcfeda…eeb90d` | 可解包 |
| 宿主 `fund/backup/20261208T1320/` | **空目录（0 字节）** | 状态包导出从未产出文件 |
| 自动备份任务 | scheduler 与 compose 中**无备份作业**；compose 的 `export` 服务只是「一次性作业」定义，未调度 | **无自动备份** |

**风险定性**：唯一一份数据库备份与生产库在**同一个命名卷**里。卷损坏、误删卷、Docker Desktop 重置 → 库与备份同时消失。RPO 现状 = 「上一次手工备份」= 12-08 13:19（已落后一次发布）。

## 2. 恢复演练（隔离卷，逐步计时）

| 步骤 | 耗时 | 结果 |
|---|---|---|
| 解包 var tar | 61 s | RC=0 |
| 解包 reports tar | 3 s | RC=0 |
| 复制库文件 | 7 s | RC=0 |
| `db.migrate` 到 1.0.1 | **0.4 s**，应用 `["0044…","0045…"]` | 成功 |
| **到可启动** | **≈71 s** | 可用 |
| 迁移后 `PRAGMA integrity_check` / `quick_check` | — | 均 `ok`，表计数不变 |

**踩到的坑（必须写进 runbook）**：busybox tar 解出的文件属主是 `root:root 755`；容器以 uid 10001 启动时 `db.connect` 的 `PRAGMA journal_mode=WAL` 直接抛 `sqlite3.OperationalError: attempt to write a readonly database`。**必须先 `chown -R 10001:10001` 并确保 db 目录可写**。另：`.publication_current` 符号链接解出后为 `root:root`（busybox 不 lchown symlink），功能无影响但属主不一致。

## 3. 数据完整性核对

### 3.1 reports 与数据库完全一致
- 指针指向 gen 93 的 revision 存在；
- `validated.json` 的 8 个榜单计数与 `screen_pick` **逐一相等**（`counts_match_db=true`）；
- 254 个文件 0 缺失，属主 10001 保留。

### 3.2 raw 层：94.3% 可恢复，5,729 个 sha 永久丢失
| 分类 | 数量 |
|---|---|
| DB 有 blob + 盘上有 gz | 210 |
| DB 有 blob + 盘上无 gz | 94,850（可回查，blob 在库内） |
| **DB 无 blob + 盘上无 gz** | **5,729** |
| DB 无 blob + 盘上有 gz | 0 |

丢失按源：`em_zqcc_year` 2,318、`csrc_lifecycle_pdf` 1,564、`csrc_lifecycle` 730、`em_gmbd` 589。其中 **5,272 行的 `last_status` 仍是 `ok`** —— 即 T08 的「raw 缺失」洞没有完全闭合：这些行在业务上被当作「已取到」，回查时才会 `KeyError`。

## 4. R3 发布回滚（重点复核）

### 4.1 现状：没有官方回滚能力
| 能力 | 事实 |
|---|---|
| `fundana publish` 参数 | `cli.py:737 cmd_publish` 只有 `--allow-republish` / `--allow-older`（后者仅放行 nav_as_of 单调性门禁） |
| 唯一原语 | `publish/pointer.py:write()`（tmp + `os.replace` 原子替换） |
| `fundana verify` | `publish/verify.py:39` 只校验「指针指向的 revision 里 `validated.json` 合法」，**不读数据库** |
| 真正的三方比对 | `publish/guard.py:137 verify_committed`（DB / 指针 / state 三方） |

### 4.2 演练 A：只回指针到 gen 92
- `verify(full=True)` 仍 **`ok=true`** → **校验盲区已证实**；
- `guard.verify_committed` 报 5 条：`pointer_points_elsewhere`、`manifest_run_mismatch`、`count_mismatch[bond_core] db=47 vs 45` 等；
- 拿 run 92 去比则报 `publication_run_mismatch` + `publication_nav_as_of_mismatch`；
- 写回 93 → `ok`。

**结论：只改符号链接不算回滚，且 `verify` 发现不了。**

### 4.3 演练 B：指针 + `publication_state.json` 同步到 92
`guard` 仍失败：`generation_mismatch: state=92 db=93`、`publication_id_mismatch`、`publication_run_mismatch`。

**根因**：「当前发布」= `max(generation)`，表里没有 current 标志，因此**必须改 publication 表**。三种改法（均未在恢复库执行）：

| 方案 | 做法 | 代价 |
|---|---|---|
| E1 追加新行 | 新 uuid 指向旧 revision | **不可行**：`publication_id` 是主键，新 uuid 与 manifest 内的 id 冲突 |
| **E2（推荐）** | `UPDATE publication SET generation=max+1 WHERE publication_id=<目标>` | generation 序号不再按时间单调；`screening_snapshot.generation` 需 rebuild |
| E3 删除 | `DELETE FROM publication WHERE generation>N` | 简单，但**抹掉审计链** |

验收一律用 `guard.verify_committed(conn, cfg, run_id, publication_id)` 必须 `ok`。

### 4.4 官方替代：向前重发（推荐作为正式预案）
`fundana publish --run-id <旧run> --allow-older --allow-republish` → 产生**新 generation**，DB/指针/state 天然自洽。代价：`build` 从当前 DB 重新生成，**不是归档 revision 的字节级复制**；tracker 对更早 business_date 会直接 `skipped=older_business_date`。

> **R3 正式预案应写「向前重发」；指针回退只作止血手段，且必须同时改 publication 表并用 guard 验收。**

## 5. 镜像回退

| 检查 | 结果 |
|---|---|
| 1.0.0 打开 0045 库 | 可读；`migrate()` 返回 `[]`（不降级、不报错）；publication / screen_pick 读取正常 |
| 兼容性依据 | 0044/0045 只新增 4 个可空列 + 2 张新表；旧代码全为显式列名，无 `SELECT *` 位置取值 |
| **代价** | 1.0.0 无 `_cached_body`（`fetch/http.py:100` 是 1.0.1 才有）→ 回退后 5,272 个 `ok` 行重新抛 `KeyError: raw_object 不存在`，生命周期阶段永久失败；降级期 `run_context`/`universe_scope` 保持空 |

**判定：镜像回退「可启动、非无损」，只在必须回滚且接受 raw/生命周期退化时使用。**

## 6. 结论（对应第十二节问题 7）

备份**经过真实隔离恢复验证**：71s 到可启动、迁移 0.4s、integrity ok、reports 与 DB 完全对齐。但存在三个硬缺口：
1. 备份与生产**同卷**，且**无自动备份**，宿主 `backup/` 为空 → 单点故障 + RPO 无保证；
2. 备份停在 **gen 93 / schema 0043**，恢复即丢失 gen 94（内容退 4 天）；
3. **R3 无官方回滚**，`verify` 有盲区，指针回退必须连带改 publication 表；raw 层 5,729 个 sha 已永久丢失。

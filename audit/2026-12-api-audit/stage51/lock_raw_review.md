# 锁租约与 raw 证据身份审查（stage51）

审查对象：`fund/fundana/lock.py`、`fund/fundana/daily.py`、`fund/fundana/publish/{commit,guard,gate}.py`、`fund/fundana/audit/raw_evidence.py`、`fund/fundana/fetch/http.py`、`fund/fundana/db.py`、`fund/fundana/migrations/0046_run_snapshot_immutable.sql`、`fund/fundana/migrations/0049_raw_evidence_gap.sql`、`tests/test_daily_lock.py`。
只读审查，未改动源码；L3 与 L1/L2/L4 两组结论用临时库/内存库实测复现（脚本见附录，均不落仓库）。

---

## 0 结论摘要

| # | 问题 | 结论 | 严重度 |
|---|---|---|---|
| L1 | 租约被接管后旧进程还能不能写库/提交 publication | 能，而且完全不受阻：无 fence/epoch/持有者校验，publication 与指针照写（实测已复现） | 高 |
| L2 | 旧进程 release() 会不会误释放新持有者的锁 | 不会：owner 唯一 + `WHERE owner=?`，命中 0 行返回 False | 安全 |
| L3 | 心跳失败会不会自我接管后继续跑完并提交 | 比这更糟：心跳线程在本工程里从未成功过一次（跨线程复用 sqlite 连接被拒），heartbeat_at 永不推进，1800s 后任何进程都能合法接管，旧进程继续跑完并提交 | 高（实际必然触发） |
| L4 | set_run_id 有没有持有者校验 | 没有：`WHERE lock_name=? AND released_at IS NULL`，任何调用者都能改写新持有者的 run_id（实测已复现） | 中 |
| L5 | 手动 publish / recovery.forward_republish 取不取锁 | 不取：两个提交入口完全不参与互斥，与 daily 并发即双写 | 高 |
| R1 | 重抓响应是否与旧对象共用 sha256、是否覆盖旧记录 | 内容寻址：字节相同就得到同一个 sha（不是"新身份"，与模块 docstring 自述相反）；字节不同则新 sha、旧行不动。put_raw 有 exists 短路，不覆盖 | 中 |
| R2 | refetch 后旧记录状态如何标、能否区分原始/替代 | 标 recovered + refetched_sha，但该标记单向粘滞：原 sha 回来了也仍是 missing/recovered；raw_object 侧无任何"替代"标记，替代请求的 url/as_of/http_status 也未记 | 中高 |
| R3 | 两张表语义是否支持"替代响应"身份 | 只支持"一次性指针"，不支持身份：无 as_of、无实际请求 URL、无反向索引，refetched_sha 被后一次覆盖 | 中 |
| G1 | formal_total>0 时单榜计算失败会不会被掩盖 | 会：gate 层 formal 是两榜求和，单榜为 0 只出 warn（增强榜）或不查（稳健榜），board_ratio 显式 not_applicable 跳过 | 中高 |
| G2 | 合法空榜与计算失败怎么区分 | formal_total>0 时完全不区分：emptycheck.classify 只在 formal_total==0 时被调用 | 中高 |

---

## 一、锁丢失后的执行保护

### 1.1 机制现状

**表结构没有版本号。** `fundana/migrations/0046_run_snapshot_immutable.sql:86-96`：

```sql
CREATE TABLE IF NOT EXISTS daily_lock(
  lock_name    TEXT PRIMARY KEY,
  owner        TEXT NOT NULL,
  run_id       TEXT,
  host         TEXT,
  pid          INTEGER,
  acquired_at  TEXT NOT NULL,
  heartbeat_at TEXT NOT NULL,
  ttl_seconds  INTEGER NOT NULL,
  released_at  TEXT
);
```

没有 fence/epoch/version 列。grep 全仓 fence|fencing|epoch，在 fundana/ 下只命中 `fundana/ops_health.py:566`（时间戳归一化注释）与 `fundana/fetch/parsers.py:691`（毫秒时间戳）——这个工程里不存在 fencing token 这个概念。

**acquire 是"过期即抢"，不产生新纪元。** `fundana/lock.py:100-112`：

```python
    cur = conn.execute(
        "INSERT INTO daily_lock(lock_name, owner, run_id, host, pid, acquired_at,"
        " heartbeat_at, ttl_seconds, released_at) VALUES(?,?,?,?,?,?,?,?,NULL)"
        " ON CONFLICT(lock_name) DO UPDATE SET"
        "   owner=excluded.owner, run_id=excluded.run_id, host=excluded.host,"
        "   pid=excluded.pid, acquired_at=excluded.acquired_at,"
        "   heartbeat_at=excluded.heartbeat_at, ttl_seconds=excluded.ttl_seconds,"
        "   released_at=NULL"
        " WHERE daily_lock.released_at IS NOT NULL"
        "   OR datetime(daily_lock.heartbeat_at, '+' || daily_lock.ttl_seconds"
        "        || ' seconds') <= datetime('now')",
```

`fundana/lock.py:113-121`：`if not cur.rowcount: conn.commit(); raise LockHeld(name, prev)`，否则记 stolen/acquired 并返回 owner。owner 形如 host:pid:uuid8（`fundana/lock.py:56-58`：`return "%s:%s:%s" % (socket.gethostname() or "host", os.getpid(), tag or uuid.uuid4().hex[:8])`），每次获取都不同——这点决定 1.3 的结论。

**Lease 只做心跳与退出释放，没有"我还持有吗"的出口。** `fundana/lock.py:177-214`：

```python
    def _beat(self) -> None:
        while not self._stop.wait(self.interval):
            try:
                if not heartbeat(self.conn, self.name, self.owner or ""):
                    self.lost = True
                    return
            except Exception:                                # noqa: BLE001
                continue
```

**daily 拿到 lease 后就不再管它。** `fundana/daily.py:109-125`：

```python
    ttl = 1800
    try:
        ttl = int((cfg.get("daily", default={}) or {}).get("lock_ttl_seconds", 1800))
    except Exception:                                        # noqa: BLE001
        ttl = 1800
    lease = lock_mod.Lease(conn, lock_mod.DAILY_LOCK, ttl=ttl)
    try:
        lease.__enter__()
    except lock_mod.LockHeld as exc:
        ...
    try:
        return _run_inner(cfg, conn, types=types, force=force,
                          skip_publish=skip_publish, verbose=verbose, source=source)
    finally:
        lease.__exit__(None, None, None)
```

lease 没有传给 _run_inner，_run_inner 及其下游没有任何一处读 lease.lost（grep \.lost 全仓只命中 `fundana/lock.py:188/203/214`）。`config/app.yaml`、`config/source_registry.yaml`、`config/field_policy.yaml` 均无 lock_ttl_seconds，故 TTL 恒为 1800s（`fundana/lock.py:32-33`：`DEFAULT_TTL = 1800` / `DEFAULT_HEARTBEAT = 30.0`）。

**写入点清单（全部无持有者校验）**

| 写入点 | 位置 | 内容 |
|---|---|---|
| revision 目录 | `fundana/publish/builder.py:286` 起 | 榜单/报告目录树，构建阶段落盘 |
| 指针切换 | `fundana/publish/commit.py:71` | `pointer_mod.write(root, pointer.name, rel)`；pointer.write 见 `fundana/publish/pointer.py:56-84`，tmp + os.replace 无条件覆盖 |
| publication_state.json | `fundana/publish/commit.py:77-78` | `fsio.durable_write_text(state_path, ...)` |
| publication 表 | `fundana/publish/commit.py:80-91` | INSERT ... ON CONFLICT(publication_id) DO UPDATE SET status/nav_as_of/metric_as_of |
| tracker | `fundana/daily.py:544` | `tracker.update_after_publish(...)` |
| run 终态 | `fundana/daily.py:575` | `db.finish_run(conn, run_id, "success")` |
| freeze 输入 | `fundana/daily.py:465` | `cli._write_freeze(...)` |
| forward cohort | `fundana/daily.py:627-628` | `forward_mod.create_cohort(...)` |
| shadow forward | `fundana/daily.py:657-658` | `shadow_forward.record(...)` |
| raw 巡检/重取 | `fundana/daily.py:602-606` | `raw_evidence.scan / refetch_missing`（会发网络请求） |

### 1.2 Q1：租约被接管后，旧进程还能不能继续写库、提交 publication

**能，没有任何一道闸。** 三条，逐条有据：

1. commit 的签名里没有身份参数，`fundana/publish/commit.py:42-43`：
   ```python
   def commit(cfg, built: dict[str, Any], run_id: str, conn,
              allow_older: bool = False) -> dict[str, Any]:
   ```
   函数体内唯一前置校验是门禁状态（`commit.py:45-48`）与 nav_as_of 单调性（`commit.py:58`），都与"这一轮是谁在跑"无关。
2. publication 唯一键是 publication_id，generation 无唯一约束，`fundana/migrations/0001_init.sql:427-435`：`publication(publication_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, generation INTEGER NOT NULL, ...)`。旧进程与新进程可各自提交，落成两条同 generation 的行，或后写者覆盖前者的 status/nav_as_of/metric_as_of（`commit.py:84-86`）。
3. generation 是"读文件 + 1"的 TOCTOU，`fundana/publish/commit.py:60-66`：`generation = int(json.loads(state_path.read_text(encoding="utf-8")).get("generation", 0))` … `generation += 1`。两个进程同时读到 45 就都写 46。

另有一条比"旧进程"更现实的口子：另两个提交入口根本不取锁——`fundana/cli.py:761`（cmd_publish 全程无 Lease）、`fundana/publish/recovery.py:156`（forward_republish 同样无）。"daily 正在跑"与"人手动 publish 一次"今天就能并发提交，不必等 TTL 过期。

### 1.3 Q2：旧进程 release() 会不会错误释放新持有者的锁

**不会。** `fundana/lock.py:143-153`：

```python
def release(conn, name: str, owner: str, detail: str | None = None) -> bool:
    ...
    cur = conn.execute("UPDATE daily_lock SET released_at=? WHERE lock_name=?"
                       " AND owner=? AND released_at IS NULL", (_now(), name, owner))
```

owner 每次 acquire 都换新，旧持有者的 UPDATE 必然命中 0 行。`fundana/lock.py:208-214` 的 __exit__ 即使 lost=True 也照调 release()，结果只是返回 False，安全。force_release（`lock.py:156-166`）不带调用者身份，但它是人工兜底，不在自动路径上。

**同一张表上还有第二个洞**：`fundana/lock.py:124-130`

```python
def set_run_id(conn, name: str, run_id: str) -> None:
    ...
    conn.execute("UPDATE daily_lock SET run_id=? WHERE lock_name=? AND released_at IS NULL",
                 (run_id, name))
```

没有 owner 条件。实测中旧进程 A 在 B 接管后仍能改写 run_id（见 1.5 输出 `set_run_id by stale A clobbered B's run_id -> runA-stale`），后果是 lock.status() 把人引向错误的 run 排查，事件流水与 run 对不上号。

### 1.4 Q3：长任务心跳失败（DB 短暂锁住）会不会导致自我接管后继续跑完并提交

**问题不是"会不会"，而是"每次日更都这样"。** 心跳线程复用了主线程创建的 sqlite 连接：

- 连接：`fundana/db.py:43-52` 用 `sqlite3.connect(cfg.db_path, timeout=...)`，未传 check_same_thread=False（默认 True）；
- 线程：`fundana/lock.py:194-196` `threading.Thread(target=self._beat, name="lock-heartbeat", daemon=True)`，_beat 在另一线程对 self.conn 执行 execute；
- 吞异常：`fundana/lock.py:205-206` `except Exception: continue`。

实测（.venv python，:memory: 库，Lease(ttl=4, interval=0.2)，等 1.5s）：

```
heartbeat advanced: False | lost flag: False
  before: 2026-12-08T20:36:18+08:00
  after : 2026-12-08T20:36:18+08:00
Lease.owner: Link-windows:80180:c9b74755
events: [('released', None), ('acquired', None)]
```

底层异常是本机实测过的 sqlite3.ProgrammingError：SQLite objects created in a thread can only be used in that same thread.

后果链固定成立：

1. heartbeat_at 停在 acquire 时刻（`fundana/lock.py:137-138` 那条 UPDATE 从未成功执行）；
2. 到 acquired_at + 1800s，`fundana/lock.py:108-110` 的 WHERE 成立，任何进程——包括同一调度器 30 分钟后的下一轮——都能合法接管，并记一条 stolen；
3. 旧进程 lost 永远 False（异常走 continue，不是 lost=True），`fundana/daily.py:122` 的 _run_inner 跑到底；
4. `fundana/daily.py:536` 照常 publish.commit，`fundana/daily.py:575` 照常 finish_run(..., "success")。

**测试为什么没抓到**：`tests/test_daily_lock.py:130-141` 的 test_long_running_task_is_not_reclaimed 在主线程手动调 `lock_mod.heartbeat(...)`，从未让 Lease 的心跳线程跑过一次——它验证的是那条 SQL 对不对，于是恒绿，生产恒坏。

### 1.5 实测：接管后旧进程照样写库

两个连接（同一临时库文件，模拟两进程）：A ttl=1 获取，1.6s 后 B 接管，然后 A 继续写、A 释放、A 写 run_id：

```
A acquired: hostA:111:aaaa
B took over  : hostB:222:bbbb | holder now: hostB:222:bbbb
A wrote publication AFTER takeover: rows = 1
A release('lost_heartbeat') returned: False
B still holds after A release: True hostB:222:bbbb
set_run_id by stale A clobbered B's run_id -> runA-stale
events: [('stolen', 'hostB:222:bbbb', 'prev=hostA:111:aaaa'), ('acquired', 'hostA:111:aaaa', None)]
```

与代码判断一致：写不受阻（L1）、release 不误放（L2）、set_run_id 可被旧进程改写（L4）。

### 1.6 Q4：最小修复方案（只描述，不改代码）

原则：fence 放进锁表，写路径 fail-closed；不要靠"心跳正常"来保证互斥。

**M1 表加纪元列（一条迁移）**

```sql
ALTER TABLE daily_lock ADD COLUMN fence INTEGER NOT NULL DEFAULT 0;
CREATE UNIQUE INDEX IF NOT EXISTS ux_publication_generation ON publication(generation);
```

acquire 的 UPSERT 增加 `fence = daily_lock.fence + 1`（只在这一分支递增，故每次成功获取——含接管、含释放后重取——都得到新值），并回读/返回 (owner, fence)；Lease 记 self.fence。set_run_id 增加 AND owner=? AND fence=?。

**M2 一个断言函数，所有写入点共用**

```sql
SELECT 1 FROM daily_lock
 WHERE lock_name=:name AND owner=:owner AND fence=:fence AND released_at IS NULL
   AND datetime(heartbeat_at, '+' || ttl_seconds || ' seconds') > datetime('now')
```

0 行即"租约已失去"。新增 `lock.assert_fence(conn, name, owner, fence)` 与异常 `LockLost(RuntimeError)`（与 LockHeld 区分：一个是没抢到，一个是抢到了但现在不是你的）。

**M3 写入点接线（按优先级）**

1. `commit.py:71` 切指针之前先 assert_fence（对外可见性唯一入口，最先做）；
2. `commit.py:80-91` 改成条件 INSERT，让 DB 自己拒绝：
   ```sql
   INSERT INTO publication(...)
   SELECT ?,?,?,?,?,?,?,?,?,?,?
    WHERE EXISTS(SELECT 1 FROM daily_lock WHERE lock_name='daily' AND owner=? AND fence=? AND released_at IS NULL);
   ```
   rowcount=0 即抛 LockLost，不切指针、不写 state；
3. `commit.py:74-78` 写 publication_state.json 前 assert_fence；
4. `commit.py:60-66` generation 改为库内自增（INSERT ... SELECT COALESCE(MAX(generation),0)+1），唯一索引兜底；文件里的 generation 降级为展示值；
5. `daily.py:544` tracker 前后各断言一次（tracker 写 first_seen_date，重复写不可逆）；
6. `daily.py:627-628` forward cohort、`daily.py:657-658` shadow：cohort 表加 fence 列并断言，避免重复评估样本；
7. `daily.py:602-606` raw 巡检/重取：锁断开后禁止发起网络重取（会写替代证据，见第二章），scan 只读可继续；
8. `daily.py:465` freeze 写入前断言；`daily.py:575` 只在全部断言通过后写 "success"，否则写 "aborted_lock_lost" 并把 owner/fence 记进 run.notes 或 publication_attempt.detail。

**M4 心跳必须真的能跑**

两条路选一条：心跳线程持有专属连接（`sqlite3.connect(cfg.db_path, timeout=..., check_same_thread=False)`，只在该线程使用；Lease 需拿到 db_path，故要在 daily 里传或改构造签名），或去掉线程改成"阶段边界续期 + 断言"（每个 stage 开头 renew()，内部 heartbeat()+assert_fence()，对 30 分钟量级足够）。无论哪条，except 不能再 continue：计连续失败数，达到 max(3, ttl/interval/2) 即置 lost=True，此后所有写入点抛 LockLost。

**M5 失败策略：中止，不要降级为只读续跑**

- 抛出点：下一次写入检查失败处；
- 已落盘：revision 目录保留（证据），但不切指针、不写 publication、不写 tracker，指针保持上一次成功发布；
- run 终态：aborted_lock_lost（不是 failed，避免与数据问题混淆），publication_attempt 记 status=failed, stage=lock_lost, detail=owner/fence；
- 只读动作可继续（报告渲染到临时目录、诊断、日志），它们不改对外状态。

**M6 三入口统一**：`cli.py:761` 与 `recovery.py:156` 必须在 build 之前取同一把 daily_lock，否则 fence 再严也挡不住手动发布与日更并发。

**M7 测试补两条**：Lease 真线程心跳（跑 3×interval 后断言 heartbeat_at 前进、lost 为 False）；接管后旧 lease 写库必须失败（A 取锁 → 等 TTL → B 接管 → A 调 publish.commit/assert_fence 抛 LockLost，且 publication 行数与指针均未变）。

### 1.7 Q5：验证过的事实（文件:行号 + 原文）

| # | 位置 | 关键事实/原文 |
|---|---|---|
| 1 | `fundana/migrations/0046_run_snapshot_immutable.sql:86-96` | daily_lock 九列，无 fence/epoch |
| 2 | `fundana/lock.py:32-33` | `DEFAULT_TTL = 1800` / `DEFAULT_HEARTBEAT = 30.0` |
| 3 | `fundana/lock.py:56-58` | `return "%s:%s:%s" % (socket.gethostname() or "host", os.getpid(), tag or uuid.uuid4().hex[:8])` |
| 4 | `fundana/lock.py:100-112` | UPSERT 仅凭 `released_at IS NOT NULL OR datetime(heartbeat_at,'+'||ttl_seconds||' seconds') <= datetime('now')` 抢占 |
| 5 | `fundana/lock.py:113-116` | `if not cur.rowcount: conn.commit(); raise LockHeld(name, prev)` |
| 6 | `fundana/lock.py:117-119` | `stolen = bool(prev and not prev.get("released_at") and prev.get("owner") != who)`，只记事件不拦 |
| 7 | `fundana/lock.py:124-130` | set_run_id 无 owner 条件 |
| 8 | `fundana/lock.py:137-140` | heartbeat 带 `AND owner=? AND released_at IS NULL`，rowcount 决定返回值 |
| 9 | `fundana/lock.py:143-153` | release 带 `AND owner=?`，不匹配返回 False |
| 10 | `fundana/lock.py:199-206` | _beat 里 `except Exception: continue`，异常不置 lost |
| 11 | `fundana/lock.py:194-196` | 心跳线程复用主线程 self.conn |
| 12 | `fundana/db.py:43-52` | sqlite3.connect(cfg.db_path, timeout=...) 未传 check_same_thread=False |
| 13 | `fundana/daily.py:109-125` | ttl 默认 1800；lease 只在 enter/exit 出现，不传 _run_inner |
| 14 | `fundana/daily.py:536` | `committed = publish.commit(cfg, built, screen_run, conn)` |
| 15 | `fundana/daily.py:544` | `tracker.update_after_publish(conn, built["revision_id"], as_of, screen_run, picks, generation=committed["generation"])` |
| 16 | `fundana/daily.py:575` | `db.finish_run(conn, run_id, "success")` |
| 17 | `fundana/publish/commit.py:42-43` | `def commit(cfg, built, run_id, conn, allow_older=False)` —— 无 owner/fence 参数 |
| 18 | `fundana/publish/commit.py:60-66` | generation 读文件后 +1，非 CAS |
| 19 | `fundana/publish/commit.py:71` | `pointer_kind = pointer_mod.write(root, pointer.name, rel)` |
| 20 | `fundana/publish/commit.py:80-91` | INSERT INTO publication ... ON CONFLICT(publication_id) DO UPDATE SET status/nav_as_of/metric_as_of |
| 21 | `fundana/migrations/0001_init.sql:427-435` | publication(publication_id PK, run_id, generation INTEGER NOT NULL, ...)，generation 无 UNIQUE |
| 22 | `fundana/publish/pointer.py:56-84` | write() 先 symlink+os.replace，失败退化文本指针，均无条件覆盖 |
| 23 | `fundana/cli.py:761` | `out = publish.commit(cfg, built, run_id, conn, allow_older=args.allow_older)`，cmd_publish 未取 daily_lock |
| 24 | `fundana/publish/recovery.py:156` | `out = commit_mod.commit(cfg, built, run_id, conn, allow_older=allow_older)`，forward_republish 未取锁 |
| 25 | `tests/test_daily_lock.py:130-141` | test_long_running_task_is_not_reclaimed 主线程手动 heartbeat，未覆盖 Lease 线程 |
| 26 | 实测 | `heartbeat advanced: False | lost flag: False`（Lease(ttl=4, interval=0.2) 等 1.5s） |
| 27 | 实测 | 接管后 A 仍可 INSERT INTO publication；A 的 release 返回 False；A 的 set_run_id 覆盖 B 的 run_id |

---

## 二、raw 证据身份（raw_object / raw_evidence_gap / raw_refetch_log）

### 2.1 身份机制：内容寻址 + 短路写入

`fundana/db.py:157-172`：

```python
def put_raw(conn: sqlite3.Connection, cfg, body: bytes, url: str, http_status: int | None,
            content_type: str | None, encoding: str) -> str:
    sha = hashlib.sha256(body).hexdigest()
    exists = conn.execute("SELECT 1 FROM raw_object WHERE sha256=?", (sha,)).fetchone()
    if not exists:
        blob = gzip.compress(body, compresslevel=6)
        conn.execute(
            "INSERT INTO raw_object(sha256, bytes_gz, raw_size, content_type, encoding, url, http_status, fetched_at)"
            " VALUES(?,?,?,?,?,?,?,?)",
            (sha, blob, len(body), content_type, encoding, url, http_status, now_iso()),
        )
        target = cfg.raw_dir / sha[:2] / f"{sha}.gz"
        ...
    return sha
```

`fundana/migrations/0001_init.sql:23-32`：`raw_object(sha256 TEXT PRIMARY KEY, bytes_gz, raw_size, content_type, encoding, url, http_status, fetched_at)` —— 没有"这次抓取属于谁、覆盖哪个业务时点、是不是替代品"的任何字段；fetched_at 是唯一时间戳，且只在 INSERT 时写。

模块自述的立场是错的，`fundana/audit/raw_evidence.py:9-10`：

```
重取只能生成**新的证据身份**：新 sha256、新 fetched_at、新 fetch_log 行。
原始 sha 的缺失标记永久保留，不允许把新响应回填成旧 sha。
```

"新 sha256"只在字节不同时成立。实测（put_raw 三连）：

```
same body twice -> sha equal: True | rows: 1 | fetched_at: 2026-12-08T20:37:47+08:00
after delete + refetch -> same sha: True | new fetched_at: 2026-12-08T20:37:47+08:00
different body -> new sha: True | rows: 2
```

### 2.2 Q1：重抓响应是否与旧对象共用 sha256 身份、会不会覆盖旧记录

- 不覆盖：`fundana/db.py:160-161` 的 exists 短路保证"同 sha 不重写"，原有 fetched_at/url/http_status 保留。这一点是对的，不用改。
- 但"共用身份"是常态：字节相同就得到同一个 sha、同一行 raw_object。行被删（或只在磁盘留文件）后重抓，put_raw 会以同一 sha 重新插入、fetched_at 变成今天——"被救回的原件"与"今天补抓的替代品"在库里完全同形，无法区分（实测第二行即此情形）。
- 字节不同（源端数据已更新，最常见）→ 新 sha，旧行不动：身份分离正确，但没有任何地方记录"这一份是那一份的替代"（见 Q2）。

### 2.3 Q2：refetch 后旧记录状态怎么标、能否区分原始与替代

标记本身，`fundana/audit/raw_evidence.py:149-161`：

```python
        conn.execute("INSERT INTO raw_refetch_log(original_sha, new_sha, source_id, key, url,"
                     " status, detail, at) VALUES(?,?,?,?,?,?,?,?)",
                     (r["sha256"], (res.raw_sha256 if res else None), r.get("source_id"),
                      r.get("key"), r.get("url"), status, detail, now))
        if status == "ok":
            ok += 1
            conn.execute("UPDATE raw_evidence_gap SET state='recovered', refetched_sha=?,"
                         " refetched_at=?, note=COALESCE(note,'')||'refetched', updated_at=?"
                         " WHERE sha256=?", (res.raw_sha256, now, now, r["sha256"]))
        else:
            failed += 1
            conn.execute("UPDATE raw_evidence_gap SET note=?, updated_at=? WHERE sha256=?",
                         (detail, now, r["sha256"]))
```

能区分到"原始 sha 缺失、有一份替代品"这一层，靠的是 raw_evidence_gap.refetched_sha。但有四个缺陷使"替代响应"只是指针、不是身份：

1. 单向粘滞，状态会撒谎。scan 的筛选是 `raw_evidence.py:44-50` 里的 `LEFT JOIN raw_object ro ON ro.sha256=fl.raw_sha256 ... WHERE fl.business_ok=1 AND fl.raw_sha256 IS NOT NULL AND ro.sha256 IS NULL`：一旦原 sha 又能解析（外部文件恢复，或字节相同的重抓回填），这条 gap 行再也不被扫描到，永远停在 missing。而健康页只数 missing：`fundana/ops_health.py:680-685` `missing = int((st.get("by_state") or {}).get("missing") or 0)`、` "status": "ok" if missing == 0 else "warn"`。结果：证据已齐也永久报 warn；反之 recovered 不计入 warn，替代品是否够用也不影响任何判断。
2. raw_object 侧没有"替代"标记。按 sha 读证据的读者（db.get_raw、`fundana/fetch/http.py:100-114` 的 Fetcher._cached_body、报告回放）拿到的都是同构对象，不知道它是不是替代品、是哪一次替代。
3. 替代请求的元数据没记。raw_refetch_log.url 写的是原 gap 行的 url（r.get("url")），不是这次实际请求的 URL（fetcher.build_url 会按源拼参数）；也没有 http_status、as_of（替代响应覆盖的业务时点）、run_id。对时序源（净值、快照类接口），"今天的响应"补"三天前的洞"业务含义完全不同，库里看不出来。
4. note 既无分隔符又会被覆盖：`note=COALESCE(note,'')||'refetched'` 重复后变成 refetchedrefetched；失败分支直接 `SET note=?`，历史失败原因丢失。

另两条工程事实：

- 重取是每轮日更自动执行的：`fundana/daily.py:600-614`，scan(limit=raw_gap_limit=500)，只要 missing 非空就 refetch_missing(limit=raw_refetch_limit=20)，异常只记 stage（`daily.py:615-617`）不阻断发布。"用今天的响应替换历史证据"是默认行为，每天最多 20 条。
- 重取走普通 `Fetcher.get(force=True, allow_cache=False)`（`raw_evidence.py:143`），替代品会写一条正常 fetch_log（business_ok=1, status='ok'，`http.py:179-183`），与当天真实采集在流水里完全同形，只能靠 started_at 是今天反推；若补的是当天的洞，连这个区别都没有。

### 2.4 Q3：两张表的语义是否支持"替代响应"这一身份

`fundana/migrations/0049_raw_evidence_gap.sql:7-36`：

```sql
CREATE TABLE IF NOT EXISTS raw_evidence_gap(
    sha256        TEXT PRIMARY KEY,
    ...
    state         TEXT NOT NULL DEFAULT 'missing',   -- missing|external_file|recovered|unrecoverable
    attempts      INTEGER NOT NULL DEFAULT 0,
    last_attempt_at TEXT,
    refetched_sha TEXT,
    refetched_at  TEXT,
    note          TEXT,
```
```sql
CREATE TABLE IF NOT EXISTS raw_refetch_log(
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    original_sha  TEXT,
    new_sha       TEXT,
    ...
    status        TEXT NOT NULL,       -- ok|failed
    detail        TEXT,
    at            TEXT NOT NULL
);
```

**部分支持：支持"指针"，不支持"身份"。**

- 能表达：A(原) 缺失 → 用 B 补过一次（gap 一行 + refetch_log 一行）。
- 不能表达：B 是哪一次抓取的 B（同 sha 可被反复抓，refetched_sha 单值、后一次覆盖前一次）；B 覆盖哪个业务时点（缺 as_of）；B 是否可替代（时序源不可回溯时应为 unrecoverable，但没有判据）；反向查"A 的所有替代品"要全表扫，且只有 at 索引（`0049:37`），没有 (new_sha) 索引；missing 与 external_file 原本是巡检时的瞬时判断，写进表却成了终身状态（见 2.3-1）。

### 2.5 Q4：最小修复方案（只描述）

**R1 把"替代"做成一等字段**

```sql
ALTER TABLE raw_object ADD COLUMN captured_run_id TEXT;   -- 哪一轮抓的
ALTER TABLE raw_object ADD COLUMN as_of TEXT;             -- 这份响应覆盖的业务时点（可空）
CREATE TABLE IF NOT EXISTS raw_substitute(
  sha256       TEXT PRIMARY KEY,      -- 替代品 sha（字节相同时等于原 sha，仍要单独记录"这次替换发生过"）
  original_sha TEXT NOT NULL,
  source_id    TEXT, key TEXT,
  request_url  TEXT,                  -- 实际请求 URL，不是旧 gap 行的 url
  http_status  INTEGER,
  as_of        TEXT,
  run_id       TEXT,
  at           TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_raw_sub_original ON raw_substitute(original_sha);
```

**R2 put_raw 增加来源参数**：`put_raw(..., *, kind="original", substitute_for=None, run_id=None)`。kind="original" 保持现状（同 sha 短路、不覆盖）；kind="refetch" 时无论 sha 是否已存在都要写 raw_substitute 一行（"这次替代抓取"本身是事实），raw_object 仍按内容寻址去重。这一步是核心：现在字节相同时在 `db.py:160-161` 直接 return，"替代发生过"被丢掉。

**R3 状态机改成可复核**：scan 除查 `ro.sha256 IS NULL`，再复核 raw_evidence_gap 里 state in ('missing','recovered') 且原 sha 现在能被 db.get_raw 解析的行，改为 restored（原物已回）；健康页 `ops_health.py:680` 的 missing 口径改为"DB 与磁盘都取不到"；状态取值收敛为 missing / external_file / recovered（有替代）/ restored（原物已回）/ unrecoverable，写进迁移注释而不是只写在 docstring 里。

**R4 判"可替代性"**：`config/source_registry.yaml` 每源加 replayable: true|false（接口能否按日期/参数回取历史时点）。replayable=false 的源，重抓只能落 unrecoverable + 替代记录，不得把新 sha 当作该时点证据；replayable=true 的源，重抓必须带 as_of 去要那个时点的响应，并把 as_of 写进 raw_substitute.as_of。现在 refetch_missing 只按 (source_id, key) 抓"当前值"（`raw_evidence.py:143`），对任何源都等价于用今天的数据补昨天的洞。

**R5 记账细节**：raw_refetch_log.url 改为实际请求 URL（取 res.url），补 http_status/run_id/as_of；note 改为 ";refetch:%s@%s" 形式追加，失败另设 last_error 列而不覆盖 note；避免 refetched_sha 被下一次静默覆盖。

**R6 读者侧**：报告/回放引用 raw 时若有 raw_substitute 行，必须显式标注"该段证据为替代响应，采集于 X，原始缺失"，不得当原件用。

---

## 三、顺带确认：gate.py 的 formal board 异常逻辑

**会掩盖。** 三层都掩盖：

1. gate 层把两个正式榜合成一个数，`fundana/publish/gate.py:409-411`：
   ```python
       formal = conn.execute(
           "SELECT COUNT(*) AS n FROM screen_pick WHERE run_id=? AND board IN (?,?)",
           (run_id,) + FORMAL_BOARDS).fetchone()["n"]
   ```
   no_formal_members 只在 formal == 0 时 block（`gate.py:430-432`）。稳健 40 / 增强 0 与 稳健 40 / 增强 40 在 gate 眼里只差覆盖率分母。
2. 单榜为 0 时专门检查被关掉：`gate.py:155-177` 的 board_ratio_stats 在任一榜为 0 时返回 applicable=False；`gate.py:1137-1141` 于是 `_check("board_ratio", "block", "not_applicable", "正式双榜有一侧为空，比例约束不适用", ratio_stats)` —— status="not_applicable" 既不进 blocks 也不进 warnings（`gate.py:1268-1269` 只按 status 过滤），等于没事。enhanced_empty（`gate.py:477-479`）只是 warn。稳健榜为 0 而增强榜非 0 时，gate 里没有任何专门检查（grep 只有 enhanced_empty，没有 stable_empty）。
3. guard 层定性为"可以接受"，`fundana/publish/guard.py:119-125`：
   ```python
       else:
           # 正式榜整体非空，但某个正式榜单独为 0：不拦（可能确实没有稳定型），
           # 只记 warning，避免下一轮悄悄变成"只有一个榜在出东西"。
           for board, n in sorted(formal_counts.items()):
               if n == 0:
                   warnings.append("formal_board_empty[%s]: 另一侧正式榜有 %d 只，"
                                   "该榜 0 只" % (board, formal_total))
   ```
   文案里"另一侧正式榜有 %d 只"用的是 formal_total（两榜之和），本身写错，读日志的人会以为另一侧真有这么多。

**结论：formal_total>0 时，单个正式榜计算失败 = 一条 warning（或什么都没有），发布照常 commit。**

**合法空榜与计算失败怎么区分：现在分不了。** emptycheck.classify 是唯一归因器（`fundana/publish/emptycheck.py:111`），只在 formal_total == 0 时被调用（`guard.py:112-115`）；且它自己的 gate_picks > 0 分支（`emptycheck.py:165-169`）直接返回 ok，连分榜都不看。BOARD_ANOMALY（`emptycheck.py:204-209`）要求 formal>0 且 gate_picks==0，在 formal_only=True 下也只有两榜皆空才进得去。

**最小改法（描述）**：

- `gate.py:409-411` 改为 per-board 计数（SELECT board, COUNT(*) ... GROUP BY board），每个正式榜单独出 check，severity 由证据决定；
- 判据用"该榜本来应该有货"的证据，而不是猜：screen_run.l9_pass_count（`fundana/screen/engine.py:2360/2395`，与 formal_count 同值落库）、board_trim_json 里的折叠原因、screen_decision.scores_json 的相对门槛命中；
  - 决策层显示"该风格无人达门槛"（base_pass>0、drop 原因只有业务规则、相对门槛命中为 0）→ 合法空榜：保留 warning，报告里写明；
  - "候选存在但落库 0 只"（例：board_trim_json 里该榜被 enhanced_total_quota / enhanced_style_quota 全吃，或 l9_pass_count 与 published_count 对不上）→ 计算/配额故障，升 block；
- emptycheck.classify 加 board= 参数，把 formal_only 的整体归因下沉到单榜；guard.precheck 在 formal_total>0 时也对 0 只的那一榜调一次，把 class 写进 warning；
- 顺手修 `guard.py:124` 的文案（用 formal_total - n）。

---

## 四、最小修复清单（按上线风险排序）

**P0（上线前必须做，都是小改动）**

1. 迁移：daily_lock 加 fence；publication(generation) 加 UNIQUE。
2. lock.acquire 返回 (owner, fence)，UPSERT 里 fence = daily_lock.fence + 1；Lease 保存 fence。
3. 新增 lock.assert_fence(conn, name, owner, fence) 与 LockLost；set_run_id 加 owner/fence 条件。
4. Lease 心跳改为专属连接或阶段边界续期，异常不得 continue；连续失败达阈值置 lost=True。
5. publish.commit 增加 owner/fence 参数；`commit.py:71` 切指针前、`commit.py:80-91` 条件 INSERT、`commit.py:77-78` 写 state 前各断言；失败抛 LockLost，不切指针、不写库。
6. daily._run_inner 接入 lease：`daily.py:465/544/575/602-606/627-628/657-658` 前断言；锁丢失 → aborted_lock_lost，禁止写 success。
7. cli.cmd_publish（`cli.py:761`）与 recovery.forward_republish（`recovery.py:156`）提交前取同一把 daily_lock。
8. 测试两条：Lease 真线程心跳推进；接管后旧 lease 写库失败且不产生 publication 行。

**P1（同批，防证据被替换成"看起来对的数据"）**

9. raw_object 加 captured_run_id/as_of；新建 raw_substitute（original_sha 索引）。
10. db.put_raw 增加 kind/substitute_for/run_id，kind="refetch" 时无论 sha 是否存在都写 raw_substitute。
11. raw_evidence.scan 复核 missing/recovered 是否已能 get_raw 解析（restored）；ops_health 的 missing 口径改为"DB 与磁盘都取不到"。
12. raw_refetch_log 记实际请求 url/http_status/run_id/as_of；note 加分隔符、失败原因不覆盖。
13. source_registry 加 replayable；非可回放源的重抓只能落 unrecoverable + 替代记录，不得冒充原时点证据。

**P2（本轮跟进）**

14. gate 正式榜拆分为 per-board check，单榜 0 只按"有无候选证据"区分合法空榜/计算故障；emptycheck.classify 支持 board= 单榜归因；修 guard.py:124 文案。
15. publication.generation 改为库内自增（或 INSERT 失败重试），publication_state.json 仅作展示。
16. 三个发布入口统一走 publish.commit 的 fence 参数；对 fence=None 直接 raise，作为"忘了接线"的兜底。

---

## 附录：复现脚本（临时库/内存库，未写仓库）

**A. Lease 心跳是否推进**

```python
import sys, time, sqlite3
sys.path.insert(0, r"C:\Users\nick\Documents\fund\fund")
from fundana import lock as L
conn = sqlite3.connect(":memory:"); conn.row_factory = sqlite3.Row
conn.execute("CREATE TABLE daily_lock(lock_name TEXT PRIMARY KEY, owner TEXT NOT NULL, run_id TEXT, host TEXT, pid INTEGER, acquired_at TEXT NOT NULL, heartbeat_at TEXT NOT NULL, ttl_seconds INTEGER NOT NULL, released_at TEXT)")
conn.execute("CREATE TABLE daily_lock_event(id INTEGER PRIMARY KEY AUTOINCREMENT, lock_name TEXT NOT NULL, action TEXT NOT NULL, owner TEXT, run_id TEXT, detail TEXT, at TEXT NOT NULL)")
conn.commit()
with L.Lease(conn, L.DAILY_LOCK, ttl=4, interval=0.2) as lease:
    h1 = L.holder(conn, L.DAILY_LOCK)["heartbeat_at"]
    time.sleep(1.5)
    h2 = L.holder(conn, L.DAILY_LOCK)["heartbeat_at"]
    print("heartbeat advanced:", h1 != h2, "| lost flag:", lease.lost)
```

输出：heartbeat advanced: False | lost flag: False

**B. 接管后旧进程仍可写库 / release 不误放 / set_run_id 被覆盖**

```python
owner_a = L.acquire(a, L.DAILY_LOCK, ttl=1, owner="hostA:111:aaaa")
time.sleep(1.6)
owner_b = L.acquire(b, L.DAILY_LOCK, ttl=60, owner="hostB:222:bbbb")   # 接管成功
a.execute("INSERT INTO publication VALUES('revA','runA',7,'...')")      # 旧进程照写
print(L.release(a, L.DAILY_LOCK, owner_a))                             # False
L.set_run_id(a, L.DAILY_LOCK, "runA-stale")                            # 覆盖 B 的 run_id
```

输出见 1.5。

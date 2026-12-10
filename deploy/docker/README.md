# Docker Compose 部署

容器里跑 Fund-ANA：代码进镜像，运行期数据进命名卷，主机只提供「状态包输入 + HTTP 端口」。
这样 Windows 主机上的换行符、权限位、符号链接、大小写不敏感这些问题都碰不到运行中的服务。

## 0. 前置：本机必须有容器运行时

```bash
docker version           # 客户端 + 服务端都要有输出
docker compose version    # 需要 Compose v2（docker compose，不是 docker-compose）
```

Windows 上原生没有容器运行时，需要先装（**需要管理员 + 一次重启**）：

```powershell
# 管理员 PowerShell
winget install -e --id Docker.DockerDesktop
# 如果 WSL2 尚未安装：
wsl --install -d Ubuntu
# 重启后确认
docker version
```

> 装 Docker Desktop 会启用 WSL2 或 Hyper-V 后端。这条路线跟「原生 Windows + Python」
> 是**两套互不干扰的运行方式**：容器内的数据在命名卷里，原生那份在仓库的 `var/`、`reports/`，
> 两边不要指向同一个目录（SQLite 跨文件系统共享会踩锁与 WAL 的坑）。

## 1. 导入状态包

状态包是 `manifest.json` + `state-YYYYMMDDTHHMMSS.part.aa|ab|...`。放进 `inbox/`：

```bash
mkdir -p inbox
cp /path/to/state-*.part.* manifest.json inbox/
docker compose --profile init run --rm import
```

* `inbox/` 是**只读**挂载（`./inbox:/inbox:ro`），导入过程中容器不会删你的原始分片；
* 导入按 tar 流式解压，峰值磁盘 ≈ 解压后体积（约 5.7 GB）；
* 导入结束会打印 `{"ok": true, "members": ..., "links": ...}`。

### 1.1 从「已经在跑的宿主目录」迁移（不走状态包）

机器上已经有一份可用的 `var/` + `reports/`（比如原来用 [deploy/windows/](../windows/README.md) 的计划任务在跑），
没必要再压缩/解压 5.4GB：直接拷进命名卷，**保真**（个人自选、`data_health.json`、发布指针原样保留）。

```bash
# 0) 先停掉宿主那套（SQLite 单写者），并让 WAL 落盘
python -c "import sqlite3;c=sqlite3.connect('var/db/fundana.db');print(c.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone());c.close()"

# 1) 让 compose 先建卷（带 project 标签；否则 up 时会告警 was not created by Docker Compose）
docker compose create

# 2) 拷贝 + 改属主（容器里是 uid 10001，root 拷进去的话 fundana 用户写不了库）
docker run --rm -u root \
  -v fundana-var:/dst/var -v fundana-reports:/dst/reports \
  -v "$PWD/var:/seed/var:ro" -v "$PWD/reports:/seed/reports:ro" \
  --entrypoint sh fundana:1.0.0 -c \
  'cp -a /seed/var/. /dst/var/; cp -a /seed/reports/. /dst/reports/; chown -R 10001:10001 /dst'

docker compose up -d
docker compose exec -T api python -m fundana verify --fast   # 期望 checked>0、problems []
```

> 拷贝方向必须"只进不出"：迁移完就把宿主的 `var/`、`reports/` 删掉（或改名留档），
> 否则两份库各自跑起来就是双写，见第 4 节的单写者说明。

## 2. 起服务

```bash
docker compose up -d
docker compose ps                 # 等 healthy
curl -s http://127.0.0.1:8091/api/v1/healthz
```

打开 <http://127.0.0.1:8091/>。

| 变量 | 默认 | 说明 |
| --- | --- | --- |
| `FUNDANA_BIND` | `127.0.0.1` | 宿主监听地址；局域网访问设 `0.0.0.0` |
| `FUNDANA_PORT` | `8091` | 宿主端口 |
| `FUNDANA_ALLOW_EMPTY` | `0` | `1` = 没有状态包时先 `bootstrap --migrate` 起空库 |
| `FUNDANA_DAILY_AT` | `07:30,21:30` | `scheduler` 每天哪几个时刻跑日更（容器时区，逗号分隔可给多个） |
| `FUNDANA_CATCHUP_HOURS` | `12` | 容器重启后，当天这一轮错过了多少小时内要补跑；`0` = 不补 |

本机覆盖项写在仓库根的 `.env`（compose 自动读取，已进 `.gitignore`），例如
`FUNDANA_BIND=0.0.0.0` 打开局域网访问。改完 `docker compose up -d` 重建容器才生效。

### 2.1 日更调度器（scheduler）

`docker compose up -d` 起两个常驻服务：

| 服务 | 干什么 | 健康检查 |
| --- | --- | --- |
| `api` | 网页 + REST（8091），数据在命名卷 | HTTP `/api/v1/healthz` |
| `scheduler` | 每天按窗口（默认 07:30 + 21:30）跑 `python -m fundana daily --quiet` | 心跳文件 `var/state/scheduler-heartbeat.json`，`scheduler.py --check`（四判据） |

为什么不用宿主 cron / Windows 计划任务：容器里没有 init，宿主也不该被牵扯进来；`daily` 又带
`profiles: ["jobs"]`（避免每次 `up -d` 都跑一轮）。于是让 `deploy/docker/scheduler.py` 常驻按墙钟判断时间：

- 每 30 秒刷心跳，`restart: unless-stopped` 兜崩溃；进程被 kill 也不会丢状态（下次起看完心跳算要不要补跑）；
- 容器重启后，若某个窗口已过点、该窗口之后还没跑、且距它没过 `FUNDANA_CATCHUP_HOURS`，立刻补跑（逐窗口判断：早上跑过晚上仍会跑）；
- 睡眠用「短睡 + 重算墙钟」，宿主休眠 / 改时区 / 改 `FUNDANA_DAILY_AT` 都只需 `docker compose up -d`；
- 单次 daily 默认 7200 秒超时（`FUNDANA_DAILY_TIMEOUT`），卡死不会拖到第二天；
- 同一天重复跑是安全的，`daily` 自带 `controlled_skip` 守卫（晚间窗口没有新净值时就跳过）；
- `--check` 是四判据健康检查：心跳新鲜、`next_run` 没停在过去、最近一轮不超过 2 天、最近一轮 `exit=0`。

```bash
docker compose logs -f scheduler                        # 看 "next run at ..."
docker compose run --rm scheduler --once                 # 立刻补跑一轮（不常驻）
docker compose exec scheduler cat /app/var/state/scheduler-heartbeat.json
docker compose exec scheduler python deploy/docker/scheduler.py --check
```

> 之前用宿主计划任务（Windows `FundANA-Daily` → `docker compose run daily`）的机器，直接删掉那个任务即可，
> 容器版与它完全等价，且不依赖"用户已登录"。

## 3. 常用作业

```bash
# 手工补跑日更（平时由 scheduler 自动跑；CI 里也用它）
docker compose --profile jobs run --rm daily

# 导出当前状态（分片 + manifest.json 落到 ./backup）
docker compose --profile init run --rm export

# 看日志 / 停
docker compose logs -f api scheduler
docker compose down            # 保留卷
docker compose down -v         # 连数据一起删（慎用）
```

## 4. 为什么不做「源码 bind mount」

| 直接挂载源码 | 本方案 |
| --- | --- |
| Windows 侧 CRLF 的 `*.sh` 进容器 → `bad interpreter` | 代码在镜像里，构建期就统一成 LF |
| 宿主文件权限位/属主映射到 Linux，写 `reports/` 可能 EACCES | 数据在命名卷，属主是容器内 `fundana(10001)` |
| Windows 上建不了符号链接，`reports/.publication_current` 直接崩 | 卷在 Linux 文件系统里，`publish` 照旧用目录符号链接 |
| 5 GB SQLite 跨 9p/virtiofs 读写，慢且锁行为不确定 | SQLite 只在卷内，本机 ext4 语义 |

## 5. 排障

| 现象 | 原因 / 处理 |
| --- | --- |
| `unhealthy` 且日志 `数据卷里还没有 var/db/fundana.db` | 还没导入状态包：`docker compose --profile init run --rm import` |
| `permission denied: /app/var/...` | 卷被 root 占过：`docker compose down -v` 后重来，或 `docker run --rm -u root -v fundana-var:/v alpine chown -R 10001:10001 /v` |
| 端口占用 | `FUNDANA_PORT=8092 docker compose up -d` |
| 页面能开但接口 503 `publication_unavailable` | 状态包里没有当前发布指针，跑一次 `daily` 或重新 `publish` |
| 时区显示 UTC | 别覆盖 `TZ`；镜像里已装 tzdata 并链接 `/etc/localtime` |

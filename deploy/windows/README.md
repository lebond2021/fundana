# 原生 Windows 常驻（没有 Docker 时的等价方案）

这套文件解决一件事：**这台 Windows 上没有 Docker 运行时，但 fund 需要常驻网页 + 每天按窗口（默认 07:30 + 21:30）跑一轮。**

> **现状（2026-11-20）**：本机 Docker Desktop 已装好，服务已迁到 [compose.yaml](../../compose.yaml)
> （路径 D），这里的两个**原生**任务用 `uninstall-tasks.ps1` 卸载、`var/` 与 `reports/` 已删除。
> **日更也已搬进容器**（`compose.yaml` 的 `scheduler` 服务），宿主不再需要任何计划任务，见下面第〇节。
> 文件全部保留：没有 Docker 的机器、或者要从容器退回来时，照下面原样装回去即可。
> 退回来之前先导出容器里的最新库（`docker compose --profile init run --rm export`），否则本机库停在迁移那天。

它用两个「当前用户的计划任务」+ 仓库内的 venv 顶替 `compose.yaml` 里的 `api` 与 `daily` 两个服务：

| compose 服务 | 这里的等价物 | 触发方式 |
| --- | --- | --- |
| `api` | 计划任务 `FundANA-Web` → `serve.cmd` → `python -m fundana serve` | 登录时启动，常驻 |
| `daily` | 计划任务 `FundANA-Daily` → `daily.cmd` → `python -m fundana daily --quiet` | 每天 07:30 + 21:30（一个任务挂两个触发器） |

数据仍然落在仓库里的 `var/` 与 `reports/`（compose 里那两个命名卷的等价物），
**所以两套方案不能同时跑**，见最后一节。

---

## 〇、Docker 版日更：已经搬进容器了（2026-11-20 起）

这里原本有个 `FundANA-Daily` 计划任务，专门调 `docker compose run daily`。现在不需要了：
`compose.yaml` 里新增常驻服务 **`scheduler`**（`deploy/docker/scheduler.py`），
它自己按墙钟等到 07:30 与 21:30，在容器里跑 `python -m fundana daily --quiet`，跑完继续等下一个窗口。
双窗口的理由：基金净值当晚才披露，07:30 盘前只能用昨日净值，21:30 能吃到当天净值；晚间没有新净值时 daily 自己 `controlled_skip`。

- 那个计划任务已 `Unregister-ScheduledTask` 删除，`daily-docker.ps1` / `install-docker-task.ps1` 两个脚本也删了；
- 宿主上现在**没有任何 fund 相关的计划任务**（`schtasks /Query /TN FundANA-Daily` 会报找不到）；
- 看日更：`docker compose logs -f scheduler`，或读心跳 `docker compose exec scheduler cat /app/var/state/scheduler-heartbeat.json`；
- 手工补跑：`docker compose run --rm scheduler --once`（等价于原来的 `--profile jobs run --rm daily`）。

本目录剩下的 `install-tasks.ps1` / `serve.cmd` / `daily.cmd` **只服务于没有 Docker 的机器**
（路线 B），照下面第二、三节原样使用。

---

## 一、装（一次）

```powershell
cd C:\path\to\fund
powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\install-tasks.ps1
```

它做四件事：注册 `FundANA-Web`（登录自启）、注册 `FundANA-Daily`（每天 07:30 + 21:30 两个触发器）、
立刻启动网页、轮询 `http://127.0.0.1:8091/api/v1/healthz` 直到 `ok:true`。

参数（都可省）：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `-TaskPrefix` | `FundANA` | 任务名前缀，改它可以让两套并存（不推荐，会争同一个库） |
| `-DailyAt` | `07:30,21:30` | 日更时刻，逗号分隔可给多个（本地时间，每个时刻一个触发器） |
| `-Port` | `8091` | healthz 探测端口；改端口同时要改 `config/app.yaml` 的 `api.port` |
| `-NoStart` | — | 只注册，不立刻启动 |

不需要管理员：任务是「当前用户 + 仅登录时运行」，不写系统目录。

## 二、看

```powershell
schtasks /Query /TN FundANA-Web   /FO LIST
schtasks /Query /TN FundANA-Daily /FO LIST
Get-Content var\logs\web.log   -Tail 50 -Wait
Get-Content var\logs\daily.log -Tail 50
Get-ScheduledTaskInfo -TaskName FundANA-Daily | Format-List LastRunTime,LastTaskResult,NextRunTime
```

`LastTaskResult` 为 `0` 才是成功；`0x41301` 表示「正在运行」。

## 三、启停

```powershell
Stop-ScheduledTask  -TaskName FundANA-Web      # 停网页
Start-ScheduledTask -TaskName FundANA-Web      # 起网页
Start-ScheduledTask -TaskName FundANA-Daily    # 立刻跑一轮日更（不用等窗口）
```

卸载（保留 `var/`、`reports/`，只删任务）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\uninstall-tasks.ps1
```

## 四、前台调试（不走计划任务）

```powershell
cd C:\path\to\fund
.venv\Scripts\python.exe -X utf8 -m fundana serve --host 127.0.0.1 --port 8091
.venv\Scripts\python.exe -X utf8 -m fundana daily --quiet
```

前台跑之前先把 `FundANA-Web` 停掉，否则 8091 被占用（`OSError: [WinError 10048]`）。

## 五、局域网访问

`serve` 默认绑 `0.0.0.0:8091`（`config/app.yaml` 的 `api.host`），但 Windows 防火墙默认
不放行入站，别的机器打不开。需要时用**管理员** PowerShell 加一条只给自己网段的规则：

```powershell
netsh advfirewall firewall add rule name="FundANA 8091" dir=in action=allow ^
      protocol=TCP localport=8091 remoteip=192.168.1.0/24
```

只想本机用就把 `api.host` 改成 `127.0.0.1`，别加防火墙规则。

## 六、和 Docker Compose 的关系

| | 原生（本目录） | `compose.yaml` |
| --- | --- | --- |
| 运行时 | 宿主 venv（Python 3.12） | 容器内 Python 3.12 + tzdata |
| 数据位置 | 仓库内 `var/\`、`reports/\` | 命名卷 `fundana-var`、`fundana-reports` |
| 时区 | 依赖宿主 `TZ`；`daily` 用本地时间 | 容器内 `TZ=Asia/Shanghai` |
| 自启 | 计划任务（登录时） | `restart: unless-stopped`（守护进程随系统起） |

**同一时刻只能有一方在写库**：SQLite 是单写者（`db.py` 用 WAL + `busy_timeout=15s`，
读可以并发，写会互等甚至 `database is locked`）。两套方案的数据目录还不相通 —— 原生写的是
`var\`，compose 写的是命名卷，各存一份、互不覆盖，但你会看到两份不同步的库。

切换（原生 → compose）：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File deploy\windows\uninstall-tasks.ps1
```

```bash
# 想保留原生这边的最新数据：先导出状态包，再让容器导入
python -m fundana state export --root . --out backup   # 或者 scripts/state_bundle.py export
mkdir -p inbox && cp backup/state-*.part.* backup/manifest.json inbox/
docker compose --profile init run --rm import
docker compose up -d
```

反方向（compose → 原生）：`docker compose --profile init run --rm export` → 把 `backup/` 里的
分片放进 `inbox/` 之外的目录 → `python scripts/state_bundle.py import --root . --src <目录>`
→ 再 `install-tasks.ps1`。

## 七、已知差异（别指望它和 systemd 一样）

1. **只在登录后运行**：任务触发器是「登录时」，注销/重启未登录时不服务；要开机即服务得改成
   `-AtStartup` + 存密码或以 SYSTEM 运行（需要管理员），本脚本没做。
2. **崩溃不自愈**：进程挂了不会自动重启（systemd 的 `Restart=on-failure` 没有等价物）。
   要自愈就再加一个每 5 分钟的看门狗任务探测 healthz —— 未实现，按需再加。
3. **睡眠/关机即停**：与 Docker Desktop 相同，笔记本合盖就断。
4. **日志不轮转**：`var/logs/web.log` 会一直长（正常量级每天几 MB）。需要时手工截断：
   `Clear-Content var\logs\web.log`（先停任务，Windows 上被占用的文件不能截断）。
5. **控制台编码**：`serve.cmd` 用 `-X utf8` 起 Python，日志是 UTF-8；用记事本看中文正常，
   在 `cmd` 里 `type` 可能显示乱码，用 `Get-Content -Encoding UTF8`。

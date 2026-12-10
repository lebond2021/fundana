# Windows 迁移与开发指南

> 这份文档回答一件事：**把仓库搬到 Windows 之后，哪些能跑、哪些不能、怎么绕开。**
> 部署/排障的完整口径不在这里，见 [README](../README.md) 与 [runbook.md](runbook.md)。

---

## 0. 先看结论

| 场景 | 原生 Windows | WSL2 / Linux | Docker Compose |
| --- | --- | --- | --- |
| 改代码、跑单测、契约自检 | ✅ | ✅ | ✅ |
| 读库、跑 `fuse`/`metrics`/`screen`、看 CSV | ✅ | ✅ | ✅ |
| 只读网页 `serve` | ✅ | ✅ | ✅ |
| `publish`（原子提交点） | ✅ 自动退化成**文本指针** | ✅ 目录符号链接 | ✅ |
| `scripts/*.sh`（serve/daemon/scheduler/ci） | ⚠️ 需 Git Bash，且 `python3` 名字多半不存在 | ✅ | ✅（容器里就是 Linux） |
| 状态包 `import`/`export` | ✅ 装 `zstandard` 即可，不必装 `zstd` 命令行 | ✅ | ✅ |
| 长期日更（scheduler/systemd） | ✅ 计划任务，见 [deploy/windows/](../deploy/windows/README.md) | ✅ | ✅ `compose.yaml` 的 `scheduler` 容器（宿主不需计划任务） |

**结论：原生 Windows 已经能跑完整流程；要长期常驻就优先 Docker Compose（[路径 D](../README.md#35-路径-ddocker-composewindows--linux-同一套)），
没有 Docker 就用 `deploy/windows/` 的两个计划任务，别再手工拼 systemd 的等价物。**

> **本机现状（2026-11-20）**：Docker Desktop 就位后已整体切到路径 D——容器 `fundana-api`（`fundana:1.0.0`）
> 常驻 `127.0.0.1:8091`（`.env` 里改成 `0.0.0.0` 可局域网访问），数据在命名卷
> `fundana-var` / `fundana-reports`；两个**原生**计划任务已卸载，仓库内 `var/`、`reports/` 已删除。
> 日更也不再依赖宿主：`compose.yaml` 里常驻一个 `scheduler` 服务，自己在容器里等到 07:30 / 21:30 跑
> `python -m fundana daily --quiet`（宿主上已无任何 fund 计划任务），见
> [deploy/docker/README.md](../deploy/docker/README.md#21-日更调度器scheduler)。
> 迁移步骤与三个坑见 [README §3.5.1](../README.md#351-本机迁移记录2026-11-20windows-11)。
> 下表保留，作为"没有 Docker 时能退到哪"的对照。

### 指针：为什么不再必须用 WSL2

老版本靠 `reports/.publication_current` 这个**目录符号链接**指向当前 revision，于是原生 Windows 卡在两处：

1. 未开「开发者模式」时 `os.symlink(..., target_is_directory=True)` 抛
   `OSError: [WinError 1314] 客户端没有所需的特权`；
2. 即便开了开发者模式，`os.replace()` 覆盖**目录符号链接**在 `MoveFileExW` 上不可靠
   （按 API 语义推断；本机没开发者模式，无法走到这一步实测）。

现在这层抽到了 `fundana/publish/pointer.py`：

* `write()` 先照旧建符号链接（tmp + `os.replace`，原子）；
* 建不出来（无权限，或覆盖目录链接失败）就退化成**同名文本指针**：文件内容是一行相对
  `report_root` 的目标路径，写入同样是 tmp + `os.replace`（`fsio.durable_write_text`）；
* `read()` 两种形态都接受，并做逃逸校验：绝对路径、`..` 越界、目标目录不存在、
  指针位置是真实目录（不覆盖）都直接抛 `PointerError`；
* `commit()` 的返回值带 `pointer_kind`（`symlink` / `file`），`verify` 不区分形态。

实测（本机 2026-11-20）：状态包 import 之后指针落成文本文件
`reports/.publication_current`（79 字节，内容 `runs/20261117T073217-screen-cc3f77/revisions/9df2bb2c…`），
`python -m fundana verify --fast` 通过（276 个文件、`problems: []`）；
`tests/test_pointer.py`（9 项）与 `tests/test_publish.py`（含 `test_commit_and_verify`）在原生 Windows 全绿。

> 跨平台注意：文本指针里的路径统一用 `/`，Linux 读 Windows 写的指针也能解析。
> 但**不要把同一个 `reports/` 同时挂给 Windows 和 WSL**——符号链接与权限位会互相破坏。
> 两边各留一份，用状态包（`scripts/state_bundle.py`）传递。

---

## 1. 解包与放置

```text
⚠️ 目标路径要短：解到 C:\fund，不要解到 C:\Users\<你>\Documents\...\fund-20261117\
⚠️ 不要放在 OneDrive / 坚果云 / SMB / NAS 上：SQLite 的 WAL 依赖本地文件锁，
   网络盘上会出现 database is locked、WAL 损坏、import 校验偶发失败
```

推荐的落位：

| 用途 | 路径 |
| --- | --- |
| 原生 Windows 开发 | `C:\fund` |
| WSL2 运行 | `~/fund`（在 WSL 的 ext4 里，不要用 `/mnt/c/fund`） |

长路径：revision 目录形如
`reports/runs/20261117T073217-screen-cc3f77/revisions/9df2bb2c24fa4c96afad410295264282/decisions/000032.json`
（约 130 字符），解压根目录再深 60 字符就会撞上 260 的 `MAX_PATH`。用 `C:\fund` 最省事；
确需更深的路径就开注册表 `LongPathsEnabled=1`（管理员 PowerShell）：

```powershell
New-ItemProperty -Path 'HKLM:\SYSTEM\CurrentControlSet\Control\FileSystem' -Name LongPathsEnabled -Value 1 -PropertyType DWord -Force
```

---

## 2. 路线 A：WSL2（推荐，全功能）

```powershell
wsl --install -d Ubuntu-24.04
```

进 WSL 后：

```bash
sudo apt update && sudo apt install -y python3-venv python3-pip zstd poppler-utils
cd ~/fund                     # 仓库从这里开始，不要把库放 /mnt/c
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
```

**恢复数据（把状态包解回仓库根）**：

```bash
# import 会边解边删 src 里的分片，想留底就先复制一份
cp -r data/state /tmp/state-import
python3 scripts/state_bundle.py import --root . --src /tmp/state-import
python3 -m fundana verify --fast
python3 -m unittest discover -s tests
python3 -m fundana serve --port 8091      # 浏览器开 http://localhost:8091
```

Windows 侧访问文件：`\\wsl$\Ubuntu\home\<user>\fund`；用 VS Code 就装 Remote-WSL 扩展直接打开
`~/fund`——**别用 Windows 编辑器去改 `/mnt/c` 下的仓库**，那样又回到跨文件系统的问题。

WSL2 里 `scripts/daemon.sh`、`scripts/scheduler.sh`、`scripts/ci.sh` 全部照旧可用；
`systemd` 若要在 WSL 里启用，在 `/etc/wsl.conf` 写：

```ini
[boot]
systemd=true
```

---

## 3. 路线 B：原生 Windows（可用，全流程）

```powershell
# Python 3.13（3.10+ 均可；CI 用 3.13）
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

`requirements.txt` 里带了 `tzdata>=2024.1; sys_platform == "win32"`：Windows 没有系统时区库，
而 `fundana/db.py:13` 在模块导入时就执行 `ZoneInfo("Asia/Shanghai")`，
**不装 tzdata 连 `import fundana` 都会抛 `ZoneInfoNotFoundError`**。Linux/macOS 上这行会被 marker 跳过。

冒烟：

```powershell
python -m fundana bootstrap --verify-config     # 配置自检；库不存在时不要加 --migrate
python -m unittest discover -s tests            # 本机 671 项，约 65 秒（skip 11：缺 zstd 命令行）
python scripts\check_ui_contract.py             # 前后端契约
```

全链路直接跑就行——`publish` 的指针会自动退化成文本文件（§0）：

```powershell
python -m fundana daily --quiet
```

只想算不发（不产生新 revision）时加 `--skip-publish`：

```powershell
python -m fundana daily --skip-publish --quiet
```

网页：

```powershell
python -m fundana serve --port 8091
```

要它常驻 + 每天按窗口（默认 07:30 + 21:30）自动跑，别手搓脚本，用 `deploy/windows/`。

装了 Docker Desktop（现在这条路径）：

```bash
docker compose up -d          # api（网页）+ scheduler（每天 07:30 + 21:30 跑日更）
docker compose ps             # 两个都 healthy 才算正常
docker compose logs -f scheduler
```

日更完全在容器里，宿主不挂计划任务；容器重启后当天那一轮没跑会补（`FUNDANA_CATCHUP_HOURS`，默认 12 小时）。

没有 Docker 的机器：`install-tasks.ps1` 注册 `FundANA-Web`（登录自启）与 `FundANA-Daily`（跑仓库内 venv），
并立刻探测 healthz。详见 [deploy/windows/README.md](../deploy/windows/README.md)。

---

## 4. 已知差异清单

| 项 | 症状 | 处理 |
| --- | --- | --- |
| 符号链接 | `WinError 1314`（建 `reports/.publication_current` 时） | 已被 `pointer.py` 兜住：自动退化为文本指针；想用真符号链接就开「设置 → 隐私和安全性 → 开发者选项 → 开发者模式」 |
| `os.replace` 覆盖目录链接 | 第二次 `publish` 失败 | 同上，退化路径不碰 `os.replace(链接)`，改成先 rename 旧链接为 `.prev` 再写文本 |
| tar 内的目录符号链接 | import 时 `PermissionError` | `scripts/state_bundle.py:_materialize_link`（第 579 行）已退化：建不了符号链接就写文本指针。本机实测 5949 个成员、1 个链接成员，全部落盘成功 |
| 时区 | `ZoneInfoNotFoundError: No time zone found with key Asia/Shanghai` | `pip install tzdata`（requirements 已内置） |
| `zstd` | `FileNotFoundError: [WinError 2] 系统找不到指定的文件` | `winget install --id Facebook.Zstandard` 或 scoop `scoop install zstd`，确认 `zstd --version` 可用 |
| `scripts/*.sh` | `bad interpreter` / `python3: command not found` | 用 Git Bash 并把 `python3` 链接到 `python`，或者干脆别在原生 Windows 用这些脚本 |
| CRLF | `.sh` 报 `$'\r': command not found` | 仓库已加 `.gitattributes` 固定 LF；本地再设 `git config core.autocrlf false` |
| 控制台编码 | 中文输出乱码或 `UnicodeEncodeError` | `chcp 65001`；或 `set PYTHONUTF8=1`；PowerShell 用 Windows Terminal |
| 路径分隔符 | 代码里拼路径的地方已全用 `pathlib`，理论上没问题；但任何写死 `/` 的脚本都要在 WSL 跑 | — |
| SQLite WAL | 网络盘/同步盘上 `database is locked`、`disk I/O error` | 只放本地 NTFS/APFS/ext4 |
| 单写者 | 网页 `serve` 与 `daily` 同时跑会锁库 | 和 Linux 一样：同一时刻只跑一个写库任务 |

---

## 5. 数据恢复的细节（两种平台通用）

状态包内容（本次导出）：

| 项 | 值 |
| --- | --- |
| 分片 | `state-20261117T143735.part.aa`（1,407,576,928 B） |
| sha256 | `7e1856f4ee1948c34003e612a264f45fe59cde854c12bd4642c1b066bc1f689f` |
| 库内大小 | 5,387,522,048 B（瘦身 + VACUUM 后） |
| generation / nav_as_of | 87 / 2026-11-16 |
| 打包内容 | `var/db/fundana.db`、`reports/publication_state.json`、`reports/.publication_current`、最近 20 期 `revisions/`、最近 5 次 `reports/screen/` |

导入前先校验（Windows 用 `certutil` 或 PowerShell `Get-FileHash`）：

```powershell
Get-FileHash .\state-20261117T143735.part.aa -Algorithm SHA256
```

```bash
sha256sum -c SHA256SUMS.txt --ignore-missing
```

磁盘峰值：分片 1.4 GB + 解出的库 5.4 GB ≈ **7 GB 余量**（import 边解边删分片，结束后只剩库）。
**import 成功后源分片会被删除**——要留底就先 `cp` 一份。

包里**没有**的东西（按设计就不带）：

- `var/raw`（1.6 GB 原始响应镜像）：库里 `raw_sha256` 仍指向它们，缺了不影响计算，只影响离线重放；
- `var/freeze`（历史冻结快照）、`var/state`（运行日志/心跳）、`reports/screenshots`、`reports/analysis`；
- 老的 `reports/runs`（只保留最近 20 期发布）。

需要这些时回原机器单独拷，不要指望状态包。

---

## 6. 再打包回传

在 WSL 或原机器上：

```bash
cp var/db/fundana.db var/db/fundana.bootstrap.db       # export 要独占，先停 serve/scheduler
python3 scripts/state_bundle.py export --root . --db var/db/fundana.bootstrap.db --slim --out dist/state
rm -f var/db/fundana.bootstrap.db
```

`export` 默认**清空 `fund_watchlist`**（自选 + 备注）。本机私有备份要保留就加 `--keep-personal`。
实测：8.9 GB 库 → 5.39 GB（瘦身）→ 1.42 GB 分片，约 3 分钟。

---

## 7. 排障表

| 症状 | 原因 | 处理 |
| --- | --- | --- |
| `ZoneInfoNotFoundError` | 缺 tzdata | `pip install tzdata` |
| `os.symlink` `WinError 1314` | 没开发者模式 | 正常现象：指针退化文本文件即可；想要真链接就开开发者模式 |
| import 到一半 `PermissionError` / `tarfile` 报错 | tar 里的目录符号链接无法创建 | 同上；或先在 WSL2 解包，再从 Windows 访问 `\\wsl$` |
| `PointerError: 指针位置是真实目录，拒绝覆盖` | `reports/.publication_current` 被解压或手工建成了目录 | 删掉那个目录再 publish/import；不要把 junction 塞进这个位置 |
| `verify --fast` 报 `publication_unavailable` | 指针文件缺失，或内容是绝对路径/越界路径 | 重新 import 状态包；指针内容必须是一行相对 `reports/` 的路径 |
| `database is locked` | 两个写任务并行，或文件在同步盘 | 串行执行；迁到本地盘 |
| `zstd exited 127` | PATH 里没有 zstd | 装 zstd 并重开终端 |
| 中文 CSV 在 Excel 里乱码 | UTF-8 无 BOM | 用「数据 → 从文本/CSV」并选 UTF-8；不要双击打开 |

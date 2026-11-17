# Windows 迁移与开发指南

> 这份文档回答一件事：**把仓库搬到 Windows 之后，哪些能跑、哪些不能、怎么绕开。**
> 部署/排障的完整口径不在这里，见 [README](../README.md) 与 [runbook.md](runbook.md)。

---

## 0. 先看结论

| 场景 | 原生 Windows | WSL2（Ubuntu） |
| --- | --- | --- |
| 改代码、跑单测（660 项）、契约自检 | ✅ | ✅ |
| 读库、跑 `fuse`/`metrics`/`screen`、看 CSV | ✅ | ✅ |
| 只读网页 `serve` | ✅ | ✅ |
| `publish`（原子提交点） | ⚠️ 首次可用，**第二次起会失败** | ✅ |
| `scripts/*.sh`（serve/daemon/scheduler/ci） | ❌ 需 Git Bash，且 `python3` 名字多半不存在 | ✅ |
| 状态包 `import`/`export` | ⚠️ 需要 `zstd`，且 tar 内的目录符号链接要提权 | ✅ |
| 长期日更（scheduler/systemd） | ❌ | ✅ |

**结论：开发用哪边都行，跑全流程用 WSL2。**

原生 Windows 的两个硬伤，都是 `.publication_current` 这个**目录符号链接**造成的：

1. `fundana/publish/commit.py:70` 用 `os.symlink(..., target_is_directory=True)` 建指针，
   没有「开发者模式」就抛 `OSError: [WinError 1314] 客户端没有所需的特权`；
2. `commit.py:71` 用 `os.replace()` 覆盖旧指针。CPython 在 Windows 上走 `MoveFileExW`，
   替换目录符号链接会失败（**按 API 语义推断，未在真 Windows 上逐条实测**），
   所以即便开了开发者模式，也可能第一次 publish 成功、第二次开始失败。
   `verify` 的 `current_revision()` 又硬要求 `pointer.is_symlink()`（`fundana/publish/verify.py:25`），
   换成 junction 也过不了。

要彻底支持原生 Windows，得把「当前发布指向哪个 revision」抽象成可替换的指针（symlink / 文本文件 / 目录重命名任选），
这会动 `commit.py`、`verify.py`、`scripts/state_bundle.py` 与 `tests/test_state_bundle.py`——**目前没做**。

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

## 3. 路线 B：原生 Windows（只做开发）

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
python -m unittest discover -s tests            # 660 项，约 10 秒
python scripts\check_ui_contract.py             # 前后端契约
```

改了代码要跑全链路时，**不要**直接 `python -m fundana daily`：它最后一步 `publish` 会撞符号链接。
先用只算不发的姿态验证算法层：

```powershell
python -m fundana daily --skip-publish --quiet
```

网页（只读，够看）：

```powershell
python -m fundana serve --port 8091
```

---

## 4. 已知差异清单

| 项 | 症状 | 处理 |
| --- | --- | --- |
| 符号链接 | `WinError 1314`；import 解 tar 时报 `PermissionError` | 开「设置 → 隐私和安全性 → 开发者选项 → 开发者模式」；或全部改走 WSL2 |
| `os.replace` 覆盖目录链接 | 第二次 `publish` 失败 | 无解，走 WSL2 |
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
| `os.symlink` `WinError 1314` | 没开发者模式 | 开开发者模式或走 WSL2 |
| import 到一半 `PermissionError` / `tarfile` 报错 | tar 里的目录符号链接无法创建 | 同上；或先在 WSL2 解包，再从 Windows 访问 `\\wsl$` |
| `verify --fast` 报「不是符号链接」 | 指针被解压成了普通文件/junction | 重新 import；不要手工用 `mklink /J` 代替 |
| `database is locked` | 两个写任务并行，或文件在同步盘 | 串行执行；迁到本地盘 |
| `zstd exited 127` | PATH 里没有 zstd | 装 zstd 并重开终端 |
| 中文 CSV 在 Excel 里乱码 | UTF-8 无 BOM | 用「数据 → 从文本/CSV」并选 UTF-8；不要双击打开 |

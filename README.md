# Fund-ANA V2 · 债券型基金研究与可信发布系统

> 以**可信数据**为基础的辅助投资决策系统：从数千只债券型基金里，按可复核的指标与规则筛出候选，并把"当时看到什么、为什么入选、后来表现如何"完整留痕。
>
> 本系统**不预测收益、不构成投资建议**。所有榜单都带证据等级与数据可信度，未通过前瞻验证的策略只标为研究/观察。

[![tests](https://img.shields.io/badge/tests-1,570%20passed-brightgreen)](#测试与验证)
[![schema](https://img.shields.io/badge/schema-0064-blue)](#架构与目录)
[![image](https://img.shields.io/badge/image-fundana%3A1.0.22-informational)](#维护升级与恢复)

---

## 1. 简介

Fund-ANA V2 是一个**单机可跑、生产可运维**的基金研究系统。它做四件事：

1. **采集**：多源抓取净值、持仓、费率、公司行为、生命周期公告，逐行留 raw 证据与哈希；
2. **计算**：在冻结的公式契约下算九周期风险收益指标（收益/波动/回撤/Sharpe/Sortino/Calmar/VaR/CVaR…）；
3. **筛选**：规则化 L1–L10 漏斗 + 分榜（稳健/核心/增强/长期/观察…），每个入选都带理由与反证；
4. **发布**：把一轮结果原子提交为不可变 publication，之后用真实净值做前瞻跟踪，全程可回溯。

工程上有两条硬约束贯穿全仓库：

* **不可变优先**：发布记录、运行上下文、覆盖证据都只追加不改写；修正走"向前重发"而不是改历史；
* **门禁不可降**：覆盖率/日期证据/契约一致性不达标时，宁可保持上一版发布、等下一次披露。

## 2. 核心功能

| 能力 | 说明 | 入口 |
|---|---|---|
| 多源采集 | 天天基金 / 腾讯 / 蛋卷 / 中债 / 证监会 EID，逐源隔离、可撤源 | `fundana collect` |
| 净值融合 | 只填空档、逐行写证据、支持整源撤回（`fund_nav_retracted`） | `fundana nav-fuse` |
| 指标计算 | 九周期（30/90/180/365/730/1095/1825…）风险收益指标，公式契约版本化 | `fundana metrics` |
| 规则筛选 | L1–L10 漏斗、八张榜、动态阈值与冻结证据 | `fundana screen` |
| 不可变发布 | `publication` 原子提交 + 校验 + 追踪榜 + 前瞻 cohort | `fundana publish` |
| 覆盖证据 | 同日同快照冻结：分母/分子/模式/阻断原因，API 与 UI 一致展示 | `GET /api/v1/coverage/status` |
| 数据集日期语义 | 冻结值 / 当前横截面 / 落库时间三分离，禁止互相回填 | `GET /api/v1/meta/datasets` |
| 前瞻验证 | 按 cohort 冻结，30/90/180/365 天真实净值评价 | `fundana forward` |
| 研究能力 | 影子榜、IC/DSR、组合诊断、幸存者偏差、容量曲线 | `fundana shadow-rank` 等 |
| 生产守卫 | 迁移与重大写入的技术前置条件（恢复点台账） | `fundana migrate` / `guard-check` |
| Web 界面 | 16 个视图，普通 / 研究 / 专业三层 | `http://127.0.0.1:8091/` |

## 3. 界面展示

> 截图取自本机生产实例，数据为公开基金代码与指标，无账号、无密钥。

| 概览 | 榜单 | 基金详情 |
|---|---|---|
| ![概览](docs/images/overview.png) | ![榜单](docs/images/rankings.png) | ![详情](docs/images/fund.png) |

概览顶部只有**一条**状态栏：正式净值日、指标日、覆盖状态、陈旧度。点开才看到每个数据集的 as_of / available_at / 是否冻结——这三个值不允许互相回填。

## 4. 快速开始

### 4.1 Docker Compose（推荐）

前置：Docker Desktop / Docker Engine + Compose v2。

```bash
git clone https://github.com/lebond2021/fundana.git
cd fundana

# 1) 配置（只需端口与绑定地址；密钥类配置不要提交）
cp .env.example .env 2>/dev/null || true
#    FUNDANA_BIND=0.0.0.0   # 需要局域网访问时改成这个
#    FUNDANA_PORT=8091

# 2) 起 API + 调度器（首次会自动建库并跑迁移）
docker compose up -d
docker compose ps

# 3) 打开界面
#    http://127.0.0.1:8091/
```

首次建库是空库，需要采集：

```bash
docker compose exec api python -m fundana collect --source auto
docker compose exec api python -m fundana metrics --as-of 2026-12-10
docker compose exec api python -m fundana screen
docker compose exec api python -m fundana publish --run-id <上一步的 run_id>
```

### 4.2 本机 Python（开发）

```bash
python -m venv .venv && . .venv/bin/activate    # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python -m fundana bootstrap
python -m fundana daily --source auto          # 快照→指标→融合→筛选→发布→跟踪
python -m fundana serve                        # http://127.0.0.1:8091/
```

> Windows 原生跑 SQLite 与定时任务有已知坑（只读句柄 fsync、CRLF、路径大小写），生产请用 Docker。

## 5. 使用指南

### 5.1 界面（16 个视图，三层）

| 层 | 视图 | 说明 |
|---|---|---|
| 普通 | `#/overview` `#/rankings` `#/tracker` `#/compare` `#/watchlist` `#/fund/<code>` | 看结论、看基金、做对比 |
| 研究 | `#/research` `#/forward` `#/report` | 影子榜、前瞻结果、发布报告 |
| 专业 | `#/diagnostics` `#/quality` `#/alerts` `#/api-health` `#/runs` `#/database` `#/locked` | 运维与数据质量 |

### 5.2 命令行（节选）

```bash
python -m fundana daily --source auto          # 日更（scheduler 内部调用的同一条链路）
python -m fundana screen --profile formal      # 只筛选不发布
python -m fundana verify                       # 校验当前发布产物与哈希
python -m fundana stats                        # 各表行数
python -m fundana guard-check                  # 变更风险 / 恢复点 / 自动迁移开关
python -m fundana backup --out /backups/x --include-raw --label manual
python -m fundana migrate --apply --backup-root /backups/x
```

### 5.3 API（节选）

| 端点 | 用途 |
|---|---|
| `GET /api/v1/overview` | 概览（含 `datasets` 日期语义块） |
| `GET /api/v1/coverage/status` | 覆盖证据状态（qualified / unqualified / incomplete / inconsistent / unbound） |
| `GET /api/v1/meta/datasets` | 每个数据集的 as_of / available_at / 冻结值 |
| `GET /api/v1/publications/current` | 当前不可变发布记录 + `meta.coverage` |
| `GET /api/v1/rankings?board=bond_core` | 榜单 |
| `GET /api/v1/strategy/evidence` | 策略证据强度（IC/DSR/cohort 数） |
| `GET /api/v1/healthz` | 存活探针（注意不是 `/health`） |

完整路由见 `fundana/api/server.py` 顶部清单。

## 6. 数据来源与方法

**来源**：天天基金（净值/持仓/费率/公司行为）、腾讯行情（指数与备用净值）、蛋卷（备用净值）、中债（收益率曲线）、证监会 EID（清盘/合并公告）。每个响应落 `var/raw/sha256/`，行级记录 `raw_sha256`，可按哈希复现。

**净值口径**：

* 收益用**单位净值 + 公司行为**还原总收益，不拿累计净值当收益（累计净值含分红再投资差异）；
* 分红事件存公告原文金额与"每 N 份"基准，标准化到每份；拆分用 `split_factor`（份额倍数），不把因子当收益率；
* 缺失就是缺失：不补造、不插值、不用今日日期回填。跨缺口只在两端净值水平可比时还原整段，并标 `dropped_obs`。

**指标口径**：公式契约 `fundana-risk-2026.12.1`。年化按实际跨度、Sharpe/Sortino 用无风险利率与最小可接受收益（MAR）逐期折算，超界值按契约对称截断并标 `cap_hit`。契约变更会归档旧指标（`fund_metric_invalid`）而不是就地覆盖。

**发布口径**：一轮发布必须同时满足

1. 覆盖门禁：到期覆盖率 ≥97%、全量覆盖率 ≥88%（`active_pilot` 档；`formal` 档还要求旧 90% 线）；
2. 覆盖证据：**同一天、同一快照、同一基金池**算出来的冻结证据，与发布净值日一致；
3. 日期证据：未证实的净值行不得进正式指标；
4. 空榜/坍缩检查：非空榜单不能盖过覆盖不合格。

任一条不满足 → 保持上一版发布，`run` 记 `skipped` 并写明阻断原因。

**分类口径**：短债 / 中长期纯债 / 一级债基 / 二级债基 / 可转债等风险敞口不同，不跨类横比；同一基金不同份额按家族去重，费率差异单独展示。

## 7. 架构与目录

```
fundana/
├── collect.py / navfusion.py      采集与净值融合（多源隔离、可撤源）
├── metrics/                       指标引擎（window/risk/consistency/contract）
├── screen/                        L1–L10 筛选、阈值、榜单、PIT 快照
├── publish/                       build / commit / gate / emptycheck / recovery
├── coverage_evidence.py           同日同快照覆盖证据（F-78）
├── datasets.py                    数据集日期语义清单（F-84）
├── guards.py                      迁移与重大写入的技术前置守卫（F-80）
├── runcontext.py                  运行上下文（不可变，绑定证据）
├── api/server.py                  HTTP API + 静态前端
├── migrations/                    64 个有序迁移（schema 0064）
└── web/                           原生 JS 前端（无构建步骤）
deploy/docker/                     Dockerfile / entrypoint / scheduler / healthcheck
audit/reports/current/             五份固定报告（审计结论、缺陷矩阵、下一阶段、验收日志）
docs/                              运维手册与截图
```

数据落 SQLite（WAL），默认在命名卷 `fundana-var`；发布产物在 `fundana-reports`。

## 8. 维护升级与恢复

**升级流程**（不可跳步）：

```bash
docker compose stop scheduler api                 # 1) 停写
docker run --rm --entrypoint python \
  -v fundana-var:/app/var -v fundana-reports:/app/reports:ro \
  -v "$PWD/backups:/backups" fundana:<当前版本> \
  -m fundana backup --out /backups/$(date +%Y%m%dT%H%M)-pre-<新版本> --include-raw --label pre-<新版本>
# 2) 备份必须 --entrypoint python（否则 entrypoint 会直接起 serve）；两个卷都要挂，否则一致性校验失败
docker run --rm --entrypoint python -v fundana-var:/app/var \
  -v "$PWD/backups:/backups" fundana:<新版本> \
  -m fundana migrate --apply --backup-root /backups/<上一步的包>    # 3) 显式迁移
# 4) 改 .env 的 FUNDANA_IMAGE / FUNDANA_IMAGE_ID，再起服务
docker compose up -d api scheduler
curl -s localhost:8091/api/v1/healthz
```

**守卫（F-80）**：迁移与重大写入（`repair-metrics`、`holdings-repair`、`corporate-actions`、`nav-retract`、`republish`、`publish`、`prune-contracts`…）在入口处要求**可用恢复点**：critical 需 24h 内含 raw 且 PROTECTED，high 需 24h 内含 raw，medium 需 72h 内。台账不存在时不是"默认放行"，而是拒绝。`FUNDANA_AUTO_MIGRATE` 已废弃：任何环境都不隐式迁移。

**恢复**：

```bash
docker run --rm --user 0 -v fundana-var:/app/var -v "$PWD/backups:/backups" \
  fundana:<版本> python -m fundana backup --restore /backups/<包> --target /app/var
```

恢复后必须 `chown -R 10001:10001 /app/var`（否则 WAL 只读报错），再 `--verify --db` 校验。

**保留策略**：日常 3 份 + 最近 2 个自然周各 1 份（同周同 generation 去重），PROTECTED 永不自动删。`python -m fundana backup-retention --apply` 只删带 `manifest.json` 的包。

## 9. 版本更新

版本号规则：`fundana:X.Y.Z` 是镜像标签，`vX.Y.Z` 是 Git annotated tag，两者与 `GIT_SHA` 必须一致；`schema` 迁移号与 publication `generation` 是另外两条独立序列，不混用。

* 变更记录：[CHANGELOG.md](CHANGELOG.md)
* 版本追溯：`git tag -n` / GitHub Releases（每个 tag 附验证方式与已知限制）
* 当前生产：见 `audit/reports/current/audit_report.md` §0.0（镜像、GIT_SHA、schema、generation、自然验收进度）

本仓库**不使用 GitHub Actions**：测试、构建、验证全部在开发机与既有 Docker 环境完成（见 [AGENTS.md](AGENTS.md) §2）。

---

**免责声明**：本项目是研究工具。榜单与指标反映历史数据，不保证未来表现；任何投资决策与后果由使用者自行承担。

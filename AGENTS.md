# AGENTS.md · 项目执行规范

本文件是本仓库的长期执行规范，新会话、新协作者（含 AI 代理）先读这里，再读 `README.md`。

## 1. 仓库与分支

- 正式仓库：**https://github.com/lebond2021/fundana.git**（唯一推送目标，旧地址 `DaDaDa12138/fund-lite` 已废弃）。
- 默认分支：`main`。日常提交直接进 `main`，不开长期并行分支。
- 推送前确认 `git remote -v` 的 fetch 与 push 都是上述地址；不得存在 URL 重写或旧 pushurl。

## 2. 禁止 GitHub Actions

- 本仓库**不使用 GitHub Actions**：不调用 `gh workflow run`、不触发 `workflow_dispatch`/`repository_dispatch`、不通过 API 启动 workflow。
- 不新建、不启用 workflow，不配置 runner，不把 CI/构建/发布/部署依赖 Actions。
- `.github/workflows/` 保持为空；历史工作流留在 `.github/workflows-disabled/` 仅作参考。
- 测试、构建、验证全部在开发机本地与既有 Docker 环境完成：
  - 全量测试：`PYTHONIOENCODING=utf-8 .venv/Scripts/python.exe -m unittest discover -s tests -t .`
  - 镜像内测试：`docker run --rm -e TZ=Asia/Shanghai --entrypoint python -w /app <image> -m unittest discover -s tests -t .`
  - 语法/契约：`bash scripts/ci.sh`

## 3. 交付节奏

- 有效代码修改及时 `git commit` 并 `git push`，提交信息写清动机与影响面。
- 满足安全条件后直接部署，不逐项等待审批；只有未知部署目标、权限不足、不可逆删除、重大架构变更、付费服务、外置存储、未授权系统操作才暂停请示。
- 上线后用**真实生产日志**驱动修复：先读 scheduler 心跳、run/run_context、publication、health 接口，再改代码。
- 每次部署保留完整备份与可回滚镜像；重大变更前建立 PROTECTED 状态包并验证。

## 4. 质量门禁不可降

- 不得为通过而降低门禁阈值、扩大容差、伪造日期证据、删除异常记录或人工 `--force` 制造成功。
- 数据不满足发布资格时保持当前 publication，安全等待下一次披露。
- 覆盖率门禁按**全量应披露池**计算（90%），日期异常率门禁 5%；诊断性阈值（如日期证据 25%/85%）只用于告警，不得作为放行依据。
- 状态记录分三态：**代码实现 / 隔离验证 / 生产生效**，不得混写。

## 5. 资源纪律

- 单体重型任务 2 vCPU（必要时 4），单容器 2–4GB，并发重型任务 ≤1，临时容器 ≤2，全尺寸库副本 ≤2。
- 临时空间软预算 30GB；宿主可用磁盘保持 ≥30GB 或 ≥15%。
- 后台任务结束即退出；每轮结束清理确认属于本项目的临时容器、卷、镜像。
- 禁止 `docker system prune -a --volumes`、未核对用途的 `volume prune`、宿主批量删除、`git reset --hard`、`git clean -fdx`、未授权 force push。
- 区分 Docker 逻辑占用、虚拟磁盘实际大小与宿主可用空间，不把内部释放等同于宿主释放。

## 6. 禁止入库的内容

- 不提交：`.env` 及任何真实配置值、Token/私钥/证书、SQLite 库与 WAL/SHM、生产备份、原始 API 响应转储、含用户或生产环境敏感细节的日志。
- 报告可以入库，但需先确认不含凭据与私有部署信息；证据文件按必要性提交，单文件控制在合理体积内。
- 不无限增加测试脚本、代码副本和重复报告；新结论并入既有报告，不新建平行目录。

## 7. 目录与报告约定

- 报告唯一位置：`audit/reports/current/`（5 份固定文件：`audit_report.md`、`source_test_results.json`、`findings_closure_matrix.md`、`next_phase_plan.md`、`production_acceptance_log.md`），历史进 `audit/reports/archive/`。
- 原始证据与探针脚本留在 `audit/2026-12-api-audit/` 对应阶段目录，不搬动、不重复。
- 生产运维入口：`compose.yaml` + `deploy/docker/`（Dockerfile、entrypoint、scheduler、healthcheck、hygiene）。

## 8. 生产事实（维护时同步更新）

- 生产镜像：`fundana:1.0.27`（`sha256:be7f54628e59…`，GIT_SHA `bc842e2`），schema 0066，双容器 `fundana-api`/`fundana-scheduler`；回滚镜像 `fundana:1.0.26`。
- 发布基线：gen101 `fa61297bca14475db0201776d3327dfa`（nav/metric 2026-12-11，12-11 覆盖 94.85%、到期口径 98.41%、证据 `qualified`）。
- 备份目录以只读方式挂进 `fundana-api`（`./backups:/backup:ro`），否则写守卫无法在台账路径上确认恢复点存在（F-98）。
- 数据卷：`fundana-var`（库 `/app/var/db/fundana.db`）、`fundana-reports`（发布产物）。
- 备份：宿主 `backups/`（含 raw），失败包标记无效且不占保留位；重大变更前状态包标 PROTECTED。
- 定时：scheduler 容器 07:30 与 22:50 两窗口，`--source auto`，catch-up 12 小时（22:50 是 F-95 结论：21:30 主源批量文件未更新完）。

## 9. 变更流程

1. 复现/取证（生产只读优先：`docker exec -i fundana-api python - < script.py` + `mode=ro`）。
2. 最小修复 + 专项测试；涉及数据库结构先写迁移并验证原子性。
3. `commit` → `push` → 构建唯一候选镜像（`DOCKER_BUILDKIT=0`）→ 全量回归 → 受控部署 → 生产验证。
4. 版本标签与实际交付镜像一致，不覆盖、不移动已发布标签。
## 10. 核心业务目标（Stage 6.7 起长期有效）

Fundana 不是抓取 + 排行榜工具，而是**以可信数据为基础的辅助投资决策系统**：从大量基金里识别有投资价值、风险收益特征合理、长期稳定、实际可持有的候选。工程可靠性是地基，但不能长期替代分析与筛选能力建设。

建设优先级（高→低）：

1. 原始数据准确性与可信度
2. 指标计算准确性
3. 分类与同类比较科学性
4. 筛选条件与评价体系合理性
5. 排序模型与评分策略有效性
6. 风险控制、成本与持有体验
7. 样本外验证与真实前瞻表现
8. 结果可解释性
9. 生产稳定性与多源容灾

### 10.1 指标准确性

- 审查范围：单位/累计净值与复权、分红拆分、日收益与区间收益、年化收益/波动、最大回撤与回撤持续期、Sharpe/Sortino/Calmar、下行与尾部风险、滚动收益稳定性、同类相对表现、基准与超额、费率与实际持有成本、缺失净值与低频披露处理。
- 必须用独立参考计算、公开可验证案例、真实样本与针对性测试证明准确。
- **禁止**补造净值、错误填充缺失值、用不可靠累计净值制造平滑曲线。

### 10.2 分类与筛选

- 短债 / 中长期纯债 / 一级债基 / 二级债基 / 可转债等风险敞口不同的基金，不得用统一收益标准横比。
- 识别同一基金不同份额的关联与费率差异，避免多份额重复占榜。
- 筛选维度应覆盖：数据质量、实际风险类型、存续与可投性、收益能力、风险调整收益、回撤控制、多周期稳定性、风险环境适应性、规模与管理稳定性、费用与持有成本。
- 数据不足时允许不评价或进观察池；**不强制凑固定数量**。

### 10.3 策略有效性

- 保留既有事实：IC 置信区间与 DSR 未达验收线，工程成功 ≠ 策略有效。
- 逐步开展：回测、walk-forward、训练/验证/最终留出划分、等权基准、低费率基准、随机对照、IC/RankIC 与置信区间、DSR 与多重试验控制、参数敏感性、市场环境分层、费用与申赎限制模拟、真实前瞻跟踪。
- 严防未来数据泄漏、存续偏差、重复样本与重叠持有期失真；最终留出集不得反复调参。
- 未通过验证的策略只能标为研究/观察，不得宣传为已证实能稳定筛出优质基金。

### 10.4 前瞻跟踪与可解释性

- 复用 publication / tracker / forward / research 基础设施，保存发布当时不可变信息，用真实后续净值评价。
- 每只候选应可解释：入选理由、核心优势、主要风险、同类排名、关键指标、多周期稳定性、数据可信度、策略证据强度、适用风险目标与持有期、不确定性。
- 综合评分不得是黑箱。

### 10.5 交付纪律

- 及时 commit / push；满足安全条件即部署；用真实生产日志与真实筛选表现驱动修复。
- 控制 CPU/内存/磁盘/容器/镜像/数据库副本；不做无限参数搜索；不无限新建研究脚本与临时副本；研究任务不得影响正式生产。
- 研究策略先独立验证，达标后再进正式筛选链路。

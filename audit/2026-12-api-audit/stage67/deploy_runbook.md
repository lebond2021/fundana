# Stage 6.7 部署与试点执行记录（2026-12-10）

## 1. 候选镜像
- tag `fundana:1.0.4`，image id `sha256:702144ca3ce0d45f156daee775d4a926ae5fa27b3db5e48edd9eeee5a400dbeb`
- LABEL: version 1.0.4 / revision c66bd2e / created 2026-12-10T14:00:00+08:00
- 构建：`DOCKER_BUILDKIT=0 docker build -t fundana:1.0.4 --build-arg GIT_SHA=c66bd2e --build-arg BUILD_VERSION=1.0.4 --build-arg BUILD_DATE=2026-12-10T14:00:00+08:00 -f deploy/docker/Dockerfile .`
- 构建期 hygiene 门禁通过；镜像内全量回归 **1,350 tests / skipped 12 / OK / 127.1s**
- 宿主全量回归 **1,349 tests / skipped 12 / OK / 120.3s**

## 2. 迁移前状态包（PROTECTED）
- `backups/prod-pre104/20261210T140017-pre-1.0.4`，total 8,451,263,349B，耗时 27 分钟
- db schema 0055 / generation 96 / publication 25b882d6… / nav_as_of 2026-12-09 / quick_check ok
- consistency: publication_during_backup=false、reports_vs_db=true、reports_empty=false
- out_inside_production_volume=false；manifest 记录 raw.tar.gz 109,261,817B、reports.tar.gz 58,750,075B、state.tar.gz 176,263,471B
- 用户要求"迁移前/重大变更前关键备份单独保护不参与 prune" → 目录内 `PROTECTED` 标记

## 3. 部署步骤
1. `docker stop fundana-scheduler`（停写入口，API 只读）
2. 状态包 + verify
3. `.env` 固定 `FUNDANA_IMAGE=fundana:1.0.4` 与完整 image id
4. `docker compose config` 核对 image 行（3 处一致）
5. `docker compose up -d --no-build api` → 健康与接口
6. 无 force daily（`--source manual`，验证新代码路径）
7. `docker compose up -d --no-build scheduler`

## 4. 试点命令
- TX-01 当日容灾：`python -m fundana nav-fuse --source tx_nav --from-missing --limit 40 --as-of 2026-12-09 --note stage67-tx`
- DJ-03 历史回补：`python -m fundana nav-fuse --source dj_nav --codes 213907 --as-of 2026-12-09 --note stage67-dj`
- 事件查询：`python -m fundana nav-fusion-events --limit 20`

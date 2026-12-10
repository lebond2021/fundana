#!/usr/bin/env bash
# Stage 6.8 / 1.0.6 部署：迁移 0056-0058 + 新公式契约指标重建 + 联合校验
set -euo pipefail
IMG="fundana:1.0.6-rc1"
RUN="docker run --rm -v fundana-var:/app/var -v fundana-reports:/app/reports:ro --entrypoint python $IMG"

echo "=== [1/4] migrate 0055 -> 0058"
$RUN -m fundana bootstrap --verify-config --migrate 2>&1 | tail -30

echo "=== [2/4] schema check"
docker run --rm -v fundana-var:/app/var --entrypoint python $IMG -c "import sqlite3; c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True); print([r[0] for r in c.execute('SELECT version FROM schema_migration ORDER BY version DESC LIMIT 3')]); print('tables', c.execute(\"SELECT COUNT(*) FROM sqlite_master WHERE type='table'\").fetchone()[0])"

echo "=== [3/4] rebuild current metrics with new contract (2026-12-08)"
$RUN -m fundana repair-metrics --as-of 2026-12-08 --contract fundana-risk-2026.12.1 2>&1 | tail -20

echo "=== [4/4] verify files + db"
docker run --rm -v fundana-var:/app/var -v fundana-reports:/app/reports:ro --entrypoint python $IMG -m fundana verify --db 2>&1 | tail -40

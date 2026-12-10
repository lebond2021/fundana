#!/usr/bin/env bash
set -euo pipefail
cd /c/Users/nick/Documents/fund/fund
echo "== tag rc11 as 1.0.2 =="
docker tag fundana:1.0.2-rc11 fundana:1.0.2
docker image inspect fundana:1.0.2 --format 'ID={{.Id}} VER={{index .Config.Labels "org.opencontainers.image.version"}} REV={{index .Config.Labels "org.opencontainers.image.revision"}}'
echo "== current containers =="
docker ps -a --format '{{.Names}} {{.Image}} {{.Status}}' | grep -E 'fundana' || true
echo "== stop api (scheduler stopped at 20:57) =="
docker stop -t 30 fundana-api || true
docker ps --format '{{.Names}} {{.Image}}' | grep fundana || echo "no fundana container running"
echo "== production migrate with 1.0.2 =="
docker run --rm --user 0 \
  -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.2 -m fundana bootstrap --verify-config --migrate
echo "== schema =="
docker run --rm --user 0 -v fundana-var:/app/var \
  --entrypoint python fundana:1.0.2 -c "import sqlite3;c=sqlite3.connect('file:/app/var/db/fundana.db?mode=ro',uri=True);print(c.execute('select version,applied_at from schema_migration order by version desc limit 7').fetchall());print('tables',c.execute(\"select count(*) from sqlite_master where type='table'\").fetchone()[0])"
echo "== verify --db =="
docker run --rm --user 0 -v fundana-var:/app/var -v fundana-reports:/app/reports \
  --entrypoint python fundana:1.0.2 -m fundana verify --db
echo "== done =="

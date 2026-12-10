#!/usr/bin/env bash
set -euo pipefail
cd /c/Users/nick/Documents/fund/fund
IMG=fundana:1.0.2-rc11
S=C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage51
echo "== chown =="
docker run --rm --user 0 -v fundana-g6b:/restore --entrypoint sh $IMG -c "chown -R 10001:10001 /restore/var && du -sh /restore/var"
echo "== migrate (real 0045 -> 0050) =="
docker run --rm --user 0 -v fundana-g6b:/restore -v $S:/s:ro --entrypoint sh $IMG -c "python -c \"import runpy,sys; sys.argv=['x','/restore/var/db/fundana.db']; runpy.run_path('/s/migration_drill.py', run_name='__main__')\""
echo "== verify --db =="
docker run --rm --user 0 -v fundana-g6b:/restore --entrypoint sh $IMG -c "rm -rf /app/var /app/reports && ln -s /restore/var /app/var && ln -s /restore/reports /app/reports && cd /app && python -m fundana verify --db"
echo "== done =="

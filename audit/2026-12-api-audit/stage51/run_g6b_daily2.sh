#!/usr/bin/env bash
set -euo pipefail
cd /c/Users/nick/Documents/fund/fund
IMG=fundana:1.0.2-rc11
S=C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage51
echo "== fix perms on reports =="
docker run --rm --user 0 -v fundana-g6b:/restore --entrypoint sh $IMG -c "chown -R 10001:10001 /restore/reports /restore/var && ls -ld /restore/reports /restore/var"
echo "== reset 12-08 nav (restore pre-run state) =="
docker run --rm --user 0 -v fundana-g6b:/restore -v $S:/s:ro --entrypoint sh $IMG -c "python -c \"import runpy,sys; runpy.run_path('/s/g6b_reset_1208.py', run_name='__main__')\""
echo "== daily no --force (rc11) =="
docker run --rm --user 0 -v fundana-g6b:/restore --entrypoint sh $IMG -c "rm -rf /app/var /app/reports; ln -s /restore/var /app/var; ln -s /restore/reports /app/reports; exec su fundana -s /bin/sh -c 'cd /app && python -m fundana daily --source manual'" 2>&1 | tail -40
echo "== post facts =="
docker run --rm --user 0 -v fundana-g6b:/restore -v $S:/s:ro --entrypoint sh $IMG -c "python -c \"import runpy,sys; sys.argv=['x','/restore/var/db/fundana.db']; runpy.run_path('/s/g6_daily_facts.py', run_name='__main__')\""
echo "== done =="

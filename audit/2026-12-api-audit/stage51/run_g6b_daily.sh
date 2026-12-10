#!/usr/bin/env bash
set -euo pipefail
cd /c/Users/nick/Documents/fund/fund
IMG=fundana:1.0.2-rc11
PY=.venv/Scripts/python.exe
echo "== start isolated api on 8194 =="
docker rm -f fundana-g6b-api >/dev/null 2>&1 || true
docker run -d --name fundana-g6b-api -p 127.0.0.1:8194:8091 --user 0 -v fundana-g6b:/restore --entrypoint sh $IMG -c "rm -rf /app/var /app/reports; ln -s /restore/var /app/var; ln -s /restore/reports /app/reports; exec su fundana -s /bin/sh -c 'cd /app && python -m fundana serve --host 0.0.0.0 --port 8091'" >/dev/null
for i in $(seq 1 40); do
  if curl -sf -m 2 http://127.0.0.1:8194/api/v1/healthz >/dev/null 2>&1; then echo "api up after ${i}s"; break; fi
  sleep 1
done
echo "== probe =="
PYTHONIOENCODING=utf-8 $PY audit/2026-12-api-audit/stage51/api_probe.py http://127.0.0.1:8194 | tee audit/2026-12-api-audit/stage51/g6b_api.json
docker rm -f fundana-g6b-api >/dev/null
echo "== daily (no --force) =="
docker run --rm --user 0 -v fundana-g6b:/restore --entrypoint sh $IMG -c "rm -rf /app/var /app/reports; ln -s /restore/var /app/var; ln -s /restore/reports /app/reports; exec su fundana -s /bin/sh -c 'cd /app && python -m fundana daily --source manual'" 2>&1 | tail -30
echo "== post-daily facts =="
docker run --rm --user 0 -v fundana-g6b:/restore -v C:/Users/nick/Documents/fund/fund/audit/2026-12-api-audit/stage51:/s:ro --entrypoint sh $IMG -c "python -c \"import runpy,sys; sys.argv=['x','/restore/var/db/fundana.db']; runpy.run_path('/s/g6_daily_facts.py', run_name='__main__')\""
echo "== done =="

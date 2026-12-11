#!/usr/bin/env bash
set -u
cd /c/Users/nick/Documents/fund/fund
IMG=fundana:1.0.21
EV=audit/2026-12-api-audit/stage613
docker rm -f fundana-drill-api >/dev/null 2>&1
echo "[drill] chown"
docker run --rm --user 0 -v fundana-var-drill:/app/var -v fundana-reports-drill:/app/reports $IMG chown -R 10001:10001 /app/var /app/reports >/dev/null 2>&1
T0=$(date +%s)
docker run -d --name fundana-drill-api -p 127.0.0.1:8092:8091 \
  -e TZ=Asia/Shanghai -e FUNDANA_BIND=0.0.0.0 \
  -v fundana-var-drill:/app/var -v fundana-reports-drill:/app/reports $IMG >/dev/null
for i in $(seq 1 60); do
  code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8092/api/v1/healthz || true)
  if [ "$code" = "200" ]; then break; fi
  sleep 2
done
T1=$(date +%s)
echo "[drill] api ready in $((T1-T0))s (code=$code)"
.venv/Scripts/python.exe $EV/drill_check_api.py > $EV/drill_api_semantics.json 2>$EV/drill_api_semantics.err || true
head -c 1600 $EV/drill_api_semantics.json
echo
echo "[drill] verify --db"
docker exec -i fundana-drill-api python -m fundana verify --db > $EV/drill_verify_db.json 2>$EV/drill_verify_db.err
echo "verify rc=$?"
tail -c 900 $EV/drill_verify_db.json

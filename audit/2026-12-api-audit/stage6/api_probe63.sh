#!/bin/bash
docker rm -f rc23-api >/dev/null 2>&1 || true
docker run -d --name rc23-api -p 18091:8091 -v fundana-rc23:/app/var -v fundana-reports:/app/reports:ro --entrypoint python fundana:1.0.2.1-rc23 -m fundana serve --host 0.0.0.0 --port 8091 >/dev/null
for i in $(seq 1 20); do sleep 2; code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:18091/api/v1/healthz); [ "$code" = "200" ] && break; done
for p in healthz health/daily funds/000003 rankings publications/current report/current universe/coverage operations/status api-health research/shadow_rank; do
  body=$(curl -s -m 20 "http://127.0.0.1:18091/api/v1/$p")
  code=$(curl -s -m 20 -o /dev/null -w '%{http_code}' "http://127.0.0.1:18091/api/v1/$p")
  echo "$p -> $code $(echo "$body" | head -c 220)"
done
docker logs rc23-api 2>&1 | tail -4

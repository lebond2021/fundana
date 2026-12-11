#!/usr/bin/env bash
set -u
cd /c/Users/nick/Documents/fund/fund
IMG_ID=$(docker images --no-trunc -q fundana:1.0.21)
echo "[deploy] image id $IMG_ID"
cp .env .env.bak613
sed -i "s|^FUNDANA_IMAGE=.*|FUNDANA_IMAGE=fundana:1.0.21|" .env
sed -i "s|^FUNDANA_IMAGE_ID=.*|FUNDANA_IMAGE_ID=$IMG_ID|" .env
echo "[deploy] stop scheduler"; docker compose stop scheduler >/dev/null 2>&1
echo "[deploy] up api"; docker compose up -d --no-deps --force-recreate api 2>&1 | tail -3
for i in $(seq 1 60); do c=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8091/api/v1/healthz || true); [ "$c" = "200" ] && break; sleep 2; done
echo "[deploy] api health code=$c"
docker exec -i fundana-api python -c "import fundana,json,sys; print(json.dumps({'ok':1}))" 2>/dev/null
echo "[deploy] start scheduler"; docker compose up -d --no-deps scheduler 2>&1 | tail -2
sleep 8
docker ps --filter name=fundana --format '{{.Names}} {{.Image}} {{.Status}}'
echo "[deploy] image tags:"; docker images fundana --format '{{.Tag}} {{.ID}}' | head -6
rm -f .env.bak613
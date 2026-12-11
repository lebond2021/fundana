set -e
cd /c/Users/nick/Documents/fund/fund
sed -i 's|^FUNDANA_IMAGE=.*|FUNDANA_IMAGE=fundana:1.0.23|; s|^FUNDANA_IMAGE_ID=.*|FUNDANA_IMAGE_ID=sha256:23249271fc95cc09f5586221ccbf4be01c05ac387485a0ba93caed8b1ed301bd|' .env
grep -n "FUNDANA_IMAGE" .env
docker compose stop scheduler
docker compose up -d --no-deps --force-recreate api
for i in $(seq 1 40); do code=$(curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8091/api/v1/healthz || true); [ "$code" = "200" ] && break; sleep 3; done
curl -s http://127.0.0.1:8091/api/v1/healthz; echo
docker compose up -d --no-deps --force-recreate scheduler
sleep 12
docker ps --format '{{.Names}} {{.Image}} {{.Status}}' | grep fundana

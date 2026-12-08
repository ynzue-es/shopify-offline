#!/bin/sh
# Builds the image and checks what a user relies on: it starts with a config,
# reports healthy, serves the page, refuses a foreign Host, runs as non-root,
# holds no secret, and stops cleanly on SIGTERM. No Shopify account needed:
# without network access to the store, the app must still serve its copy.
set -eu
IMAGE=shopify-offline:test
NAME=shopify-offline-smoke
PORT=18777
docker build -q -t "$IMAGE" . >/dev/null
docker rm -f "$NAME" >/dev/null 2>&1 || true
trap 'docker rm -f "$NAME" >/dev/null 2>&1 || true' EXIT

docker run -d --name "$NAME" --read-only --tmpfs /tmp --cap-drop ALL \
  --security-opt no-new-privileges:true -p "127.0.0.1:$PORT:$PORT" -e PORT="$PORT" \
  -e SHOPIFY_STORE=smoke-test.myshopify.com -e SHOPIFY_ACCESS_TOKEN=shpat_smoke "$IMAGE" >/dev/null

i=0
until [ "$(docker inspect -f '{{.State.Health.Status}}' "$NAME")" = healthy ]; do
  i=$((i + 1)); [ $i -le 60 ] || { docker logs "$NAME"; echo "FAIL: never healthy"; exit 1; }
  sleep 1
done

curl -fsS "http://127.0.0.1:$PORT/" | grep -q "<html" || { echo "FAIL: page"; exit 1; }
curl -fsS "http://127.0.0.1:$PORT/api/status" | grep -q '"orders": 0' || { echo "FAIL: status"; exit 1; }
code=$(curl -s -o /dev/null -w '%{http_code}' -H "Host: evil.example:$PORT" "http://127.0.0.1:$PORT/api/orders")
[ "$code" = 403 ] || { echo "FAIL: foreign Host got $code"; exit 1; }
[ "$(docker exec "$NAME" id -u)" = 10001 ] || { echo "FAIL: runs as root"; exit 1; }
docker run --rm --entrypoint sh "$IMAGE" -c 'test ! -e .env && test ! -e /app/orders.db && test ! -d tests' \
  || { echo "FAIL: unwanted file in the image"; exit 1; }

start=$(date +%s)
docker stop -t 10 "$NAME" >/dev/null
[ $(($(date +%s) - start)) -lt 5 ] || { echo "FAIL: SIGTERM ignored, Docker had to kill it"; exit 1; }
[ "$(docker inspect -f '{{.State.ExitCode}}' "$NAME")" = 0 ] || { echo "FAIL: exit code"; exit 1; }
echo "docker: ok"

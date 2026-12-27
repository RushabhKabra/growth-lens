#!/usr/bin/env bash
# Do several API servers act as one? Starts docker-compose.servers.yml, adds a tag through one server and reads it from
# both and through the website, then kills each in turn while pages are being asked for: none may fail. Runs under its own project name. CI runs it on every push.
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME=growthlens-servers-test GL_POSTGRES_PASSWORD=onlyforthistest
export COMPOSE_FILE="docker-compose.yml:docker-compose.servers.yml${EXTRA_COMPOSE_FILE:+:$EXTRA_COMPOSE_FILE}"
trap 'docker compose down -v >/dev/null 2>&1' EXIT

docker compose up -d || { docker compose logs; exit 1; }
one=$(docker compose ps -q api | sed -n 1p); two=$(docker compose ps -q api | sed -n 2p)
[ -n "$two" ] || { echo "There should be two API servers"; exit 1; }
for c in $one $two; do
  for _ in $(seq 60); do
    docker exec "$c" python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/ready')" 2>/dev/null && break
    sleep 1
  done
done
docker exec -i "$one" python - <<'PY'
import json, urllib.request as u
u.urlopen(u.Request("http://127.0.0.1:8000/api/attributes/create", json.dumps({"name": "From one", "description": ""}).encode(),
                    {"content-type": "application/json"}))
PY
docker exec -i "$two" python - <<'PY'
import urllib.request as u
assert b"From one" in u.urlopen("http://127.0.0.1:8000/api/attributes").read(), "the other server doesn't see the tag"
PY
echo "A tag added on one server is on the other"

for _ in $(seq 30); do
  docker compose exec -T web wget -qO- http://127.0.0.1:3000/api/attributes 2>/dev/null | grep -q "From one" && web=yes && break
  sleep 1
done
[ "${web:-}" = yes ] || { echo "The website doesn't reach the servers"; docker compose logs web balancer | tail -20; exit 1; }
echo "The website reaches them through the balancer"

# Pages through the balancer for 35 seconds, while each server in turn is killed and comes back
docker compose run --rm -T --no-deps prepare python - > /tmp/growthlens-servers-test.out 2>&1 <<'PY' &
import time, urllib.request as u
end, n, bad = time.time() + 35, 0, []
while time.time() < end:
    try:
        u.urlopen("http://balancer:8000/api/overview", timeout=30).read(); n += 1
    except Exception as e:
        bad.append(repr(e))
print(f"{n} pages, {len(bad)} failed {bad[:3]}")
assert n > 20 and not bad
PY
asking=$!
sleep 8; docker kill "$one" >/dev/null
sleep 5; docker start "$one" >/dev/null
sleep 10; docker kill "$two" >/dev/null
wait $asking || { cat /tmp/growthlens-servers-test.out; docker compose logs balancer | tail -20; exit 1; }
cat /tmp/growthlens-servers-test.out
echo "Each server was killed and no page failed"

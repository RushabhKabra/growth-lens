#!/usr/bin/env bash
# The go or no-go test in docs/FREE_HOSTING.md: both servers with Render's free limits (512 MB and a tenth of a
# processor each), used through a browser. Needs Docker, the two images, and `npm ci` done in web/.
set -euo pipefail
cd "$(dirname "$0")/.."
LIMITS=(--memory=512m --memory-swap=512m --cpus=0.1)
export CHECK_PASSWORD; CHECK_PASSWORD=$(openssl rand -hex 12)
KEY=$(openssl rand -hex 24)
USERS=$(mktemp -d)
chmod 777 "$USERS"

cleanup() { docker rm -f fh-api fh-web >/dev/null 2>&1 || true; docker network rm fh >/dev/null 2>&1 || true; }
trap cleanup EXIT
cleanup

for who in viewer analyst; do
  echo "$CHECK_PASSWORD" | docker run --rm -i -v "$USERS:/secrets" -e GL_USERS_FILE=/secrets/users.json growth-lens-api \
    python -m growthlens.auth add "check-$who" --role "$who" --password-stdin >/dev/null
done

memory() {   # the most the server itself used, and whether the limit was ever hit
  docker exec fh-api sh -c 'echo "API memory, highest: $(awk "/VmHWM/ {print int(\$2/1024)}" /proc/1/status) MB of 512"; grep oom_kill /sys/fs/cgroup/memory.events || true'
  docker exec fh-web sh -c 'cat /proc/[0-9]*/status 2>/dev/null | awk "/VmHWM/ {s+=\$2} END {print \"Web memory, highest: \" int(s/1024) \" MB of 512\"}"'
}
errors() {   # what the servers themselves said
  echo "--- web server errors"; docker logs fh-web 2>&1 | grep -iE -A12 "failed to proxy|error" | head -60 || true
  echo "--- API errors"; docker logs fh-api 2>&1 | grep -E -B2 -A45 "Traceback|\" 5[0-9][0-9] " | tail -120 || true
}
wait_for() {   # name, address
  local t=$SECONDS
  until curl -sf -m 5 "$2" >/dev/null; do
    if (( SECONDS - t > 300 )); then echo "$1 did not start in 5 minutes"; docker logs --tail 40 "$3"; exit 1; fi
    sleep 1
  done
  echo "$1 ready after $((SECONDS - t)) s"
}

docker network create fh >/dev/null
docker run -d --name fh-api --network fh --network-alias api -p 8000:8000 "${LIMITS[@]}" -v "$USERS:/etc/secrets:ro" \
  -e GL_PUBLIC_DEMO=1 -e GL_AUTH=accounts -e GL_API_KEY="$KEY" -e GL_SESSION_SECRET="$(openssl rand -hex 32)" \
  -e GL_USERS_FILE=/etc/secrets/users.json -e GL_DB_MEMORY_MB=160 -e GL_DB_THREADS=1 -e OPENBLAS_NUM_THREADS=1 \
  -e MALLOC_ARENA_MAX=2 growth-lens-api >/dev/null
docker run -d --name fh-web --network fh -p 3000:3000 "${LIMITS[@]}" -e GL_AUTH=accounts -e GL_API_KEY="$KEY" \
  growth-lens-web >/dev/null
wait_for "API" http://localhost:8000/api/health fh-api
wait_for "Web" http://localhost:3000/login fh-web

result=0
(cd web && node ../scripts/free_host_check.mjs) || result=1
memory || result=1
echo "API restarts: $(docker inspect -f '{{.RestartCount}}, out of memory: {{.State.OOMKilled}}, running: {{.State.Running}}' fh-api)"

echo "--- waking up: both servers start again, the accounts still work, and the first page opens"
for _ in 1 2 3 4 5; do
  docker restart fh-api fh-web >/dev/null
  wait_for "API" http://localhost:8000/api/health fh-api
  wait_for "Web" http://localhost:3000/login fh-web
  (cd web && COLD_ONLY=1 node ../scripts/free_host_check.mjs) || result=1
done
[ $result = 0 ] || errors
exit $result

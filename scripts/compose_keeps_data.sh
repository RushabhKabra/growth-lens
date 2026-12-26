#!/usr/bin/env bash
# Does what people add survive a new container? Adds a tag and a report file, replaces the API container, looks again, then runs a load in the background.
# Runs under its own project name, so it never touches a real deployment's volumes. CI runs it on every push.
set -euo pipefail
cd "$(dirname "$0")/.."
export COMPOSE_PROJECT_NAME=growthlens-keep-test
trap 'docker compose down -v >/dev/null 2>&1' EXIT

ready() {
  for _ in $(seq 60); do
    docker compose exec -T api python -c "import urllib.request as u; u.urlopen('http://127.0.0.1:8000/api/health')" 2>/dev/null && return
    sleep 1
  done
  docker compose logs api; echo "The API did not start"; exit 1
}

docker compose up -d api && ready
docker compose exec -T api python - <<'PY'
import json, urllib.request as u
from growthlens import config
u.urlopen(u.Request("http://127.0.0.1:8000/api/attributes/create", json.dumps({"name": "Keep me", "description": ""}).encode(),
                    {"content-type": "application/json"}))
(config.REPORT_DIR / "keep.txt").write_text("sent")
PY
first=$(docker compose ps -q api)
docker compose up -d --force-recreate api && ready
[ "$first" != "$(docker compose ps -q api)" ] || { echo "The container was not replaced"; exit 1; }
docker compose exec -T api python - <<'PY'
import urllib.request as u
from growthlens import config
assert b"Keep me" in u.urlopen("http://127.0.0.1:8000/api/attributes").read(), "the tag is gone"
assert (config.REPORT_DIR / "keep.txt").exists(), "the report is gone"
assert u.urlopen("http://127.0.0.1:8000/api/overview").status == 200
print("Kept: the tag and the report are still there in the new container")
PY
# A load in the background, as the pages start it (growthlens/loads.py), works as the container's own user
docker compose exec -T api python - <<'PY'
import json, time, urllib.request as u
at = "http://127.0.0.1:8000"
def load(): return json.load(u.urlopen(at + "/api/loads/current"))
assert u.urlopen(u.Request(at + "/api/pipeline/run", b'{"background": true}', {"content-type": "application/json"})).status == 202
end = time.time() + 180
while (now := load())["status"] == "running" and time.time() < end:
    time.sleep(1)
assert now["status"] == "done", now
print(f"Loaded in the background in {now['seconds']} s")
PY

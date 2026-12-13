#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
# Limit the build context to the two example files.
image=$(tar -cf - Dockerfile server.py | docker build -q -)
id=$(docker run --rm --detach --read-only --cap-drop ALL --security-opt no-new-privileges \
  --cpus 0.25 --memory 256m -p 127.0.0.1::8080 "$image")
trap 'docker stop --time 2 "$id" >/dev/null' EXIT
addr=$(docker port "$id" 8080/tcp)
for attempt in 1 2 3 4 5 6 7 8; do
  if curl --noproxy '*' -fs --max-time 2 "http://$addr/healthz" >/dev/null; then break; fi
  sleep 1
done
test "$(curl --noproxy '*' --max-time 3 -fsS "http://$addr/healthz")" = Healthy
test "$(curl --noproxy '*' --max-time 3 -fsS "http://$addr/")" = 'Hello, World!'
test "$(curl --noproxy '*' --max-time 3 -sS -o /dev/null -w '%{http_code}' "http://$addr/missing")" = 404
echo "Local Python HTTP checks passed for $image"

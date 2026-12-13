#!/usr/bin/env bash
set -euo pipefail

for target in dev staging prod; do
  manifest=$(kubectl kustomize "k8s/$target")
  if ! grep -q '^  replicas: 0$' <<< "$manifest"; then
    image=$(awk 'NF >= 2 && $(NF-1) == "image:" { print $NF }' <<< "$manifest")
    if [[ "$image" == registry.invalid/* || ! "$image" =~ ^[^[:space:]]+@sha256:[a-f0-9]{64}$ ]]; then
      echo "k8s/$target needs an image digest before activation" >&2
      exit 1
    fi
  fi
done

image=$(docker build --quiet .)
container=$(docker run --detach --read-only --publish 127.0.0.1::8080 "$image")
trap 'docker rm --force "$container" >/dev/null' EXIT
address=$(docker port "$container" 8080/tcp)
health=$(curl -fsS --retry 12 --retry-all-errors --retry-delay 1 --max-time 5 "http://$address/healthz")
test "$health" = Healthy
greeting=$(curl -fsS "http://$address/")
test "$greeting" = 'Hello, World!'

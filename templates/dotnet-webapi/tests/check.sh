#!/usr/bin/env bash
set -euo pipefail

# The starter has blanks that registration fills, and the chart refuses them.
if grep -q '^name: "__' k8s/dev/Chart.yaml; then
  echo "k8s/ still has blanks for registration to fill. platform-domains checks this starter."
else
  for target in dev staging prod; do
    # Helm ignores any other top-level setting without a warning.
    if ! grep -q '^workload:$' "k8s/$target/values.yaml" ||
      grep -qvE '^(workload:$| |#|$)' "k8s/$target/values.yaml"; then
      echo "k8s/$target/values.yaml: start with 'workload:' at the left margin and put every setting under it" >&2
      exit 1
    fi
    helm dependency update "k8s/$target"
    manifest=$(helm template check "k8s/$target")
    # Nothing is rendered until the first release.
    if [[ -n "$manifest" ]]; then
      image=$(awk 'NF >= 2 && $(NF-1) == "image:" { print $NF }' <<< "$manifest")
      if [[ "$image" == registry.invalid/* || ! "$image" =~ ^[^[:space:]]+(@sha256:[a-f0-9]{64}|:[a-f0-9]{12}-[0-9]{8}T[0-9]{6}Z)$ ]]; then
        echo "k8s/$target needs a published image with a release tag or digest before activation" >&2
        exit 1
      fi
    fi
  done
fi

image=$(docker build --quiet .)
container=$(docker run --detach --read-only --publish 127.0.0.1::8080 "$image")
trap 'docker rm --force "$container" >/dev/null' EXIT
address=$(docker port "$container" 8080/tcp)
health=$(curl -fsS --retry 12 --retry-all-errors --retry-delay 1 --max-time 5 "http://$address/healthz")
test "$health" = Healthy
greeting=$(curl -fsS "http://$address/")
test "$greeting" = 'Hello, World!'

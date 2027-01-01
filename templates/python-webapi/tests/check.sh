#!/usr/bin/env bash
set -euo pipefail

# The starter has blanks that pf new fills, and the chart refuses them.
if grep -q '^name: "__' k8s/dev/*/Chart.yaml; then
  echo "k8s/ still has blanks for pf new to fill. platform-domains checks this starter."
else
  # One folder per environment, and in it one per workload.
  for folder in k8s/*/*/; do
    target=${folder%/}
    # Helm ignores any other top-level setting without a warning.
    if ! grep -q '^workload:$' "$target/values.yaml" ||
      grep -qvE '^(workload:$| |#|$)' "$target/values.yaml"; then
      echo "$target/values.yaml: start with 'workload:' at the left margin and put every setting under it" >&2
      exit 1
    fi
    helm dependency update "$target"
    manifest=$(helm template check "$target")
    # Nothing is rendered until the first release.
    if [[ -n "$manifest" ]]; then
      image=$(awk 'NF >= 2 && $(NF-1) == "image:" { print $NF }' <<< "$manifest")
      # The cluster pulls by the digest and refuses a tag without one.
      if [[ "$image" == registry.invalid/* || ! "$image" =~ ^[^[:space:]@]+:[a-f0-9]{12}-[0-9]{8}T[0-9]{6}Z@sha256:[a-f0-9]{64}$ ]]; then
        echo "$target needs a published image with a release tag and its digest before activation" >&2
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

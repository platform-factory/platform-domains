# Bring your application source

This starter gives **__WORKLOAD__** an independent release path in **__DOMAIN__**. Its profile is `__PROFILE__`. The registration worker fills these fields in [workload.yaml](workload.yaml) after domain review. Teams choose a supported language and runtime version, supply their source and run their tests. The starter has no application runtime, deployment credentials or image.

## Prepare a candidate

1. Use a reviewed central build after testing the application. The default Python "3.13" recipe expects a self-contained `server.py` accepting `--host 0.0.0.0` for HTTP, or `main.py` for other profiles. The .NET "10" HTTP recipe expects `src/Api.csproj`. A repository Dockerfile has no effect on the managed path. Keep evidence of the source revision and digest. The final image repository segment must equal the workload name. The [fleet schema](https://github.com/platform-factory/platform-config/blob/main/fleet/dev/values.schema.json) permits the platform GitHub registry and supported Artifact Registry paths. The cluster needs independent read access to that repository.
2. Check that the image runs as a numeric non-root user on a read-only filesystem without extra capabilities, volumes or credentials. The image entry point runs as supplied. The default requests are 50m CPU and 96Mi memory, with limits of 250m and 256Mi. Review those values for your application.
3. In a generated checkout, set `IMAGE` to the full reference ending in `@sha256:` and 64 lowercase hexadecimal characters. For a CronJob also set `SCHEDULE` to the agreed five-field schedule. Use the [fleet tools](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) from a trusted sibling checkout of `platform-config`. Use Python with PyYAML for these tools. Check the build declaration with the registry CLI, `./pf validate-build PATH/TO/workload.yaml`.

```sh
# Run from the generated repository root. Use an empty development overlay.
set -eu
tools=../platform-config/fleet/containers
candidate=$(mktemp)
set -- --namespace __DOMAIN__ --name __WORKLOAD__ --kind __PROFILE__ --image "$IMAGE"
if [ "__PROFILE__" = "cronjob" ]; then
  set -- "$@" --schedule "${SCHEDULE:?Set the reviewed five-field schedule}"
fi
python3 "$tools/prepare.py" "$@" > "$candidate"
cat "$candidate"
```

Review the output before copying it to [k8s/dev/workload.yaml](k8s/dev/workload.yaml). Keep the other environments empty until their own promotions.

| Profile | Container contract |
|---|---|
| `http` | Listen on port 8080, return success for `GET /healthz` and accept private traffic through a ClusterIP Service. |
| `worker` | Run continuously with no Service. |
| `job` | Exit with status zero on success. Review retries and the five-minute deadline. Sync manually. |
| `cronjob` | Run to completion on the chosen schedule. Concurrent runs are forbidden. |

## Review and release

From a trusted review environment, compare the rendered output against the approved registration and independent build record. Set `APPROVED_IMAGE` from that record. Do not take it from the candidate.

```sh
kubectl kustomize k8s/dev > rendered.yaml
python3 ../platform-config/fleet/containers/review.py --kind __PROFILE__ \
  --namespace __DOMAIN__ --name __WORKLOAD__ --image "$APPROVED_IMAGE" < rendered.yaml
```

Commit the reviewed overlay. The separate fleet change must match the verified repository ID, workload revision, domain, profile and digest. Check the domain’s allowed environments before promotion. The presence of `k8s/prod` grants no access. The [fleet guide](https://github.com/platform-factory/platform-config/tree/main/fleet#release-one-workload) describes the handoff. Review any managed data, secrets or network changes separately.

[Licence](LICENSE) · [Attribution](NOTICE)

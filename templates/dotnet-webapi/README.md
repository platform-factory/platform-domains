# __WORKLOAD__

A .NET 10 HTTP API in the `__DOMAIN__` domain. `GET /` returns `Hello, World!` as plain text. `GET /healthz` returns `Healthy` when the application is serving requests.

## Run locally

With the .NET 10 SDK, run `dotnet run --project src/Api.csproj -- --urls http://127.0.0.1:8080`. Check both endpoints from a second terminal.

```sh
curl -fsS http://127.0.0.1:8080/
curl -fsS http://127.0.0.1:8080/healthz
```

## Build

The [Dockerfile](Dockerfile) builds the image. [workload.yaml](workload.yaml) records the language and version. This starter has no publishing step yet. [Hello World](https://github.com/platform-factory/hello-world) shows one.

## Verify the container

Run `bash tests/check.sh` with Docker, [Helm](https://helm.sh/docs/intro/install/) 3.19.4 and curl installed. The check renders each environment, builds a non-root Ubuntu chiseled image and exercises both endpoints locally. CI has no publishing or deployment step.

## How this starter fits into Platform Factory

The [registration worker](https://github.com/platform-factory/platform-domains/blob/main/WORKER.md) checks the template against its trusted copy before creating a workload repository. It fills in the workload and domain names. The [Hello World pilot](https://github.com/platform-factory/hello-world) adds a separate publishing workflow. Registering a repository alone leaves every environment inactive.

## Prepare a release

`k8s/dev`, `k8s/staging` and `k8s/prod` each hold two files. `values.yaml` holds every setting for that environment. `Chart.yaml` says which version of the `workload` chart it uses. A chart is a template that turns settings into Kubernetes YAML, and this one is in [platform-blueprints](https://github.com/platform-factory/platform-blueprints). All three environments start with `tag: unpublished`, which means nothing is released, so the chart renders nothing.

Before enabling an environment, confirm its platform-managed namespace and workload service account exist.

1. Build an image from the [Dockerfile](Dockerfile) and publish it. The last part of its path must be `__WORKLOAD__`.
2. In [k8s/dev/values.yaml](k8s/dev/values.yaml), set `image.repository` to that path without a tag. Replace `unpublished` with the release tag: the first 12 characters of the commit, a dash and the UTC build time, such as `a1b2c3d4e5f6-20260101T090000Z`. To pin one exact image, replace the whole `tag` line with `digest: sha256:` and 64 lowercase hexadecimal characters.
3. Render with `helm dependency update k8s/dev`, then `helm template __WORKLOAD__ k8s/dev --namespace __DOMAIN__`. Review the entire output.
4. Open a pull request.

To promote, open a pull request that puts the same image in the next folder. To move to a newer chart, change both version numbers in that folder's `Chart.yaml`, dev first. If the service [follows main](https://github.com/platform-factory/platform-config/tree/main/fleet#follow-main), its own folder names the image. If it is pinned by digest, its fleet release must also name the exact commit and image. The owning team reviews production changes. As an optional offline check, run [review.py](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) on the rendered output.

See [resource requests](resources/README.md) for data access. Public routing belongs in `edge-config`.

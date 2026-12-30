# __WORKLOAD__

A .NET 10 HTTP API in the `__DOMAIN__` domain. `GET /` returns `Hello, World!` as plain text. `GET /healthz` returns `Healthy` when the application is serving requests.

## Run locally

With the .NET 10 SDK, run `dotnet run --project src/Api.csproj -- --urls http://127.0.0.1:8080`. Check both endpoints from a second terminal.

```sh
curl -fsS http://127.0.0.1:8080/
curl -fsS http://127.0.0.1:8080/healthz
```

## Build

The [Dockerfile](Dockerfile) builds the image. [workload.yaml](workload.yaml) records the language and version. The clusters accept a container in any language and never read that file. `./pf validate-build` in platform-domains is an optional check of it, and knows only .NET 10 and Python 3.13. This starter has no publishing step yet. [Hello World](https://github.com/platform-factory/hello-world) shows one.

## Verify the container

Run `bash tests/check.sh` with Docker, [Helm](https://helm.sh/docs/intro/install/) 3.19.4 and curl installed. The check renders each environment, builds a non-root Ubuntu chiseled image and exercises both endpoints locally. CI has no publishing or deployment step.

## How this starter fits into Platform Factory

[`./pf new`](https://github.com/platform-factory/platform-domains#start-a-service) in platform-domains writes a repository from this starter and fills in the workload and domain names. The [Hello World pilot](https://github.com/platform-factory/hello-world) adds a separate publishing workflow. The file `__DOMAIN__/__WORKLOAD__.yaml` in [platform-apps](https://github.com/platform-factory/platform-apps) registers the repository and lists the environments it may run in. Registering alone runs nothing. A listed environment starts once its folder here names a release.

## Prepare a release

`k8s/dev`, `k8s/staging` and `k8s/prod` each hold one folder per workload. A workload is a part of the service that runs on its own, and this service starts with one, called `__WORKLOAD__`. Its folder holds two files. `values.yaml` holds every setting for that environment. `Chart.yaml` says which version of the `workload` chart it uses. A chart is a template that turns settings into Kubernetes YAML, and this one is in [platform-blueprints](https://github.com/platform-factory/platform-blueprints). All three environments start with `tag: unpublished`, which means nothing is released, so the chart renders nothing.

1. Build an image from the [Dockerfile](Dockerfile) and publish it. The cluster accepts one image path only: `workloadRegistry` in [platform-config](https://github.com/platform-factory/platform-config/blob/main/fleet/dev/values.yaml), then `/__WORKLOAD__`.
2. In [`k8s/dev/__WORKLOAD__/values.yaml`](k8s/dev/__WORKLOAD__/values.yaml), set `image.repository` to that path without a tag. Replace `unpublished` with the release tag: the first 12 characters of the commit, a dash and the UTC build time, such as `a1b2c3d4e5f6-20260101T090000Z`. The cluster refuses other tags, and digests.
3. Render with `helm dependency update k8s/dev/__WORKLOAD__`, then `helm template __WORKLOAD__ k8s/dev/__WORKLOAD__ --namespace __DOMAIN__`. Review the entire output.
4. Open a pull request.

To promote, open a pull request that puts the same image in the next folder. To move to a newer chart, change both version numbers in that folder's `Chart.yaml`, dev first. The service [follows main](https://github.com/platform-factory/platform-config/tree/main/fleet#follow-main), so a merge is the release. The owning team reviews production changes. As an optional offline check, run [review.py](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) on the rendered output.

See [resource requests](resources/README.md) for data access. Public routing belongs in `edge-config`.

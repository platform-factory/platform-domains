# __WORKLOAD__

A .NET 10 HTTP API in the `__DOMAIN__` domain. `GET /` returns `Hello, World!` as plain text. `GET /healthz` returns `Healthy` when the application is serving requests.

## Run locally

With the .NET 10 SDK, run `dotnet run --project src/Api.csproj -- --urls http://127.0.0.1:8080`. Check both endpoints from a second terminal.

```sh
curl -fsS http://127.0.0.1:8080/
curl -fsS http://127.0.0.1:8080/healthz
```

## Managed build

The root [workload.yaml](workload.yaml) selects the central .NET "10" HTTP recipe.
Keep local Docker builds for testing. Managed releases require the approved, pinned
central workflow, its own Dockerfile and signed evidence for the exact source and image.
The preview publisher remains in place during migration. Its earlier deployments have
no retroactive approval.

## Verify the container

Run `bash tests/check.sh` with Docker, kubectl and curl installed. The check renders each overlay, builds a non-root Ubuntu chiseled image and exercises both endpoints locally. CI has no publishing or deployment step.

## How this starter fits into Platform Factory

The [registration worker](https://github.com/platform-factory/platform-domains/blob/main/WORKER.md) checks the template against its trusted copy before creating a workload repository. It fills in the workload and domain names. The [Hello World pilot](https://github.com/platform-factory/hello-world) adds a separate publishing workflow. Registering a repository alone leaves every environment inactive.

## Prepare a release

The overlays start at zero replicas. Before enabling an environment, confirm its platform-managed namespace and workload service account exist. In the target overlay, set `newName` to the published image repository, replace `newTag` with its immutable `digest` and set `count` to the desired replicas. Render with `kubectl kustomize k8s/dev` for development. Review the entire rendered configuration. The [fleet release](https://github.com/platform-factory/platform-config/tree/main/fleet) selects both the Git revision and digest for that environment. The owning team reviews production changes.

See [resource requests](resources/README.md) for data access. Public routing belongs in `edge-config`.

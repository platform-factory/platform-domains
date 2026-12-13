# __WORKLOAD__

A .NET 10 HTTP API in the `__DOMAIN__` domain. `GET /` returns `Hello, World!` as plain text. `GET /healthz` returns `Healthy` when the application is serving requests.

## Run locally

With the .NET 10 SDK, run `dotnet run --project src/Api.csproj -- --urls http://127.0.0.1:8080`. Check both endpoints from a second terminal.

```sh
curl -fsS http://127.0.0.1:8080/
curl -fsS http://127.0.0.1:8080/healthz
```

## Verify the container

Run `bash tests/check.sh` with Docker, kubectl and curl installed. The check renders each overlay, builds a non-root Ubuntu chiseled image and exercises both endpoints locally. CI has no publishing or deployment step.

## Prepare a release

The overlays start at zero replicas. Before enabling an environment, confirm its platform-managed namespace and workload service account exist. In the target overlay, set `newName` to the published image repository, replace `newTag` with its immutable `digest` and set `count` to the desired replicas. Render with `kubectl kustomize k8s/dev` for development. Have the owning team review production changes.

See [resource requests](resources/README.md) for data access. Public routing belongs in `edge-config`.

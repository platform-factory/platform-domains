# platform-domains

Request one repository for one deployable workload. The owning team reviews a small YAML file. A trusted worker verifies the merged request before it creates a private repository and records the numeric repository ID.

This prototype includes an [Orders domain](domains/orders/domain.yaml) scoped to development and staging, a [.NET HTTP template](templates/dotnet-webapi/README.md) and an offline trial. No live organisation or cluster is required for that trial.

## Run the local trial

From this directory, use Python 3.10 or newer and Git. Install the pinned dependency in a virtual environment if needed.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
./pf validate
./pf demo
```

The demo registers a single `hello-world` workload in the sample Orders domain. Its only endpoints are `/` for the greeting and `/healthz` for health checks. It needs no database or additional services.

The demo creates two disposable local Git repositories in a fresh temporary directory. It checks that missing approval blocks creation, simulates an Orders reviewer and merge, renders the starter and replays the event. Look for `unapproved` set to `blocked`, an initial status of `provisioned`, then `replay` set to `unchanged`. The JSON output includes the generated directory. Use `./pf demo --output /path/to/new-directory` to keep a copy at a chosen location.

## Request a workload

Developers and coding agents use the same command.

```sh
./pf workload create hello-world --domain orders --template dotnet-webapi --dry-run
```

Omit `--dry-run` to write just `domains/orders/workloads/hello-world.yaml` locally. The file is the entire proposed change.

```yaml
apiVersion: platform.thecloudgeek.io/v1alpha1
kind: Workload
metadata:
  name: hello-world
spec:
  domain: orders
  template: dotnet-webapi
  type: http
```

To publish directly from a clean registry checkout, use `--pr ORGANISATION` in place of `--dry-run`. This explicitly creates a remote branch, adds only the generated declaration and opens a PR through the signed-in GitHub CLI account. It requires an existing organisation registry, branch access and the configured review team. If you already wrote the file locally, submit that change through your normal Git workflow. A failure partway through a remote submission can leave a branch to inspect.

### Who approves

- Platform maintains [catalog.yaml](catalog.yaml), domain registration, the mapping from owning groups to GitHub teams, template sources, and retired names. [CODEOWNERS](.github/CODEOWNERS) illustrates the review paths for Orders.
- The existing domain team approves registration on the final PR revision. Changes to owners or templates belong in a separate Platform review. The worker reads ownership from before the merge and checks it against the current registry.
- A request author cannot approve their own registration. A template copy or a manually created repository with a matching name confers no domain access.
- Workload deployment, shared database grants, public routes and production approval are separate decisions.

## What gets created

The [starter](templates/dotnet-webapi/) contains an HTTP API, a health endpoint, a non-root chiseled runtime image definition, CI smoke checks, agent instructions and Kustomize overlays. All three overlays start at zero replicas with an unpublished image. The controller path is described in the [worker runbook](WORKER.md).

The prototype ends after repository setup. It does not provision Google Cloud identities, registries or databases, register Argo CD applications, configure telemetry or activate a release.

## Check changes

```sh
./pf validate
python3 -m unittest discover -s tests -v
```

The [validation workflow](.github/workflows/validate.yml) runs without write permissions. Its PR check also runs `./pf validate --base BASE_COMMIT_SHA` to require a single new registration per workload request. The [tests](tests/) use temporary Git repositories and simulated API responses. Docker, kubectl and curl are needed for the generated workload’s separate container smoke test.

## Review domain data access

Use the [offline data request checks](resources/) to compare an exclusive database request or a shared resource grant with a trusted registration snapshot. The review reports proposed changes and retained data. It has no provisioning credentials. A reserved project cannot receive data grants.

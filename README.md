# platform-domains

Start with a domain such as [Orders](examples/registry/domains/orders/domain.yaml). The domain names its owner and the environments where its workloads may run. [Management](https://github.com/platform-factory/platform-management) reads a pinned copy to provision the environment. This registry also handles requests for a repository per workload.

Use the top-level `catalog.yaml` and `domains/` for your installation. Replace the sample domain and team map together with the corresponding CODEOWNERS rules. The `registry` check runs `./pf validate` against the active domain and workload records and fills each configured starter profile. Its tests then render every starter with Helm. The demo and its tests read a separate [example registry](examples/registry/) so they still work after Orders is removed. Keep the trusted worker on the independently reviewed installation revision.

The [local trial](#run-the-local-trial) simulates domain review. The [trusted runner](ops/) checks a merged registration before it can create a private repository and record its numeric ID. The public [Hello World](https://github.com/platform-factory/hello-world) deployment is a separate platform-owned test. It needs no managed data.

## Run the local trial

Try a working HTTP service using Python 3.10 or newer and Git. Run these commands from the registry root. Installing the pinned dependency may require internet access. The demo itself uses only local Git and a temporary loopback port.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
./pf validate
./pf demo
```

Look for `unapproved: blocked`, `initial.status: provisioned` and `replay: unchanged` in the JSON. The demo simulates an Orders review, creates a fresh local repository and adds a [small Python service](examples/python-http/PYTHON.md) as a separate commit. The registration replay leaves the service intact. The demo checks the greeting and health endpoint (200 each), a missing route (404), then stops the server. Every environment still says `tag: unpublished`, so nothing is released.

Run `./pf demo --output /path/to/new-directory` to pick a new location. The JSON includes the path of the generated repository. From there, use `python3 server.py` for interactive testing or `bash check.sh` for the optional local Docker check. To test the HTTP service without installing PyYAML or running Git, use `python3 examples/python-http/server.py --check` in this checkout.

| To try | Command |
|---|---|
| Local Python service with simulated registration | `./pf demo` or `./pf demo --example python` |
| Container repository in Orders with nothing released | `./pf demo --profile http` |
| .NET starter with nothing released | `./pf demo --example dotnet` |

## Rehearse another organization

[registry.adoption.register](registry/adoption.py) uses an empty temporary
directory for a synthetic registry, worker ledger and one local Git repository
per workload. Supply an organization, numeric owner ID and a list of entries
with `domain`, `ownerGroup`, `reviewTeam`, `environments`, `name`, `profile`
and a unique decimal string `repositoryId`. The rehearsal supports the Python
HTTP and worker profiles. See the [two-team example](tests/test_adoption.py).

Each request goes through final-revision review, provisioning, a separate
source commit and replay. The handoff contains the pinned registry revision,
domains and resolved repository bindings. Identities, dates and private host
observations are synthetic. No GitHub repository, hosted permission, registry
enrollment or infrastructure change is made by this rehearsal.

## Bring application source

Select the workload’s behaviour with `--profile`. Your team owns its source, dependency choices and tests. The local trial creates a new repository for the workload and its release files. The worker refuses to adopt a pre-existing repository. Running the registration CLI requires Python and Git. The [build matrix](registry/build-v1.json) accepts .NET 10 HTTP and Python 3.13 for all profiles.

| Profile | What the team supplies |
|---|---|
| `http` | A private HTTP server listening on 8080 with `GET /healthz` for readiness |
| `worker` | A long-running process with no Service |
| `job` | A command that exits on completion, with a manual sync for each release |
| `cronjob` | A command that exits on completion and a schedule. The starter holds a placeholder schedule to change. |

The [container starter](templates/container/) adds no application source. For a working .NET API use `--template dotnet-webapi` instead of `--profile`. Both paths use the same review and repository checks.

**The generic starter is local only in this catalogue.** Platform Factory publishes a [copy of the starter](https://github.com/platform-factory/template-container). Live registration stays disabled until the owner team, independent approval and GitHub App installation are verified. You can preview and simulate all four profiles. The CLI rejects `--pr` for this starter before contacting GitHub. An operator can [configure a trusted template](WORKER.md#prepare-a-sandbox) in a separate installation.

## Request a workload

Developers and coding agents use the same command.

```sh
./pf workload create status-api --domain orders --profile http --dry-run
```

The preview writes nothing. Omit `--dry-run` to write just `domains/orders/workloads/status-api.yaml` locally. The file is the entire proposed change.

```yaml
apiVersion: platform.thecloudgeek.io/v1alpha1
kind: Workload
metadata:
  name: status-api
spec:
  domain: orders
  template: container
  type: http
```

For a starter with an enabled GitHub template, such as `--template dotnet-webapi`, use `--pr ORGANISATION` in place of `--dry-run`. This explicitly creates a remote branch, adds only the generated declaration and opens a PR through the signed-in GitHub CLI account. It requires an existing organisation registry, branch access and the configured review team. If you already wrote the file locally, submit that change through your normal Git workflow. A failure partway through a remote submission can leave a branch to inspect.

### How a team gets access

The [Orders record](domains/orders/domain.yaml) uses `ownerGroup: orders-engineering`. The catalogue maps that key to a GitHub team for registration review. The [management settings](https://github.com/platform-factory/platform-management/blob/main/docs/domain-groups.md) can map the same key to an existing Google Group for project and namespace access. An operator verifies the two mappings separately. The local trial grants no real access.

### Who approves

- Platform maintains [catalog.yaml](catalog.yaml), domain registration, the mapping from owning groups to GitHub teams, template sources, and retired names. [CODEOWNERS](.github/CODEOWNERS) illustrates the review paths for Orders.
- The existing domain team approves registration on the final PR revision. Changes to owners or templates belong in a separate Platform review. The worker reads ownership from before the merge and checks it against the current registry.
- A request author cannot approve their own registration. A template copy or a manually created repository with a matching name confers no domain access.
- Workload deployment, shared database grants, public routes and production approval are separate decisions.

## What gets created

Each starter holds two files for each of `dev`, `staging` and `prod`, under `k8s/`. `values.yaml` holds every setting for that environment. `Chart.yaml` names the version of the `workload` chart it uses. A chart is a template that turns settings into Kubernetes YAML, and this one is in [platform-blueprints](https://github.com/platform-factory/platform-blueprints). The team needs values, not YAML. Every environment starts with `tag: unpublished`, so nothing is rendered until the first release.

To prepare a candidate, build an image, put its path and tag in `k8s/dev/values.yaml` (a digest for `job` and `cronjob`), render it and open a pull request. The [container starter's guide](templates/container/README.md#prepare-a-candidate) gives the steps. [review.py](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) is an optional offline check. Verify the bound numeric repository ID before requesting a release. The pilot publisher only builds Hello World.

For a container, select `build.language` and a quoted `build.version` in the root workload.yaml. Run `./pf validate-build ../YOUR-REPOSITORY/workload.yaml` to check its shape.

The optional [.NET starter](templates/dotnet-webapi/) contains an HTTP API, a health endpoint, a non-root chiseled runtime image definition, CI smoke checks and agent instructions. The controller path is described in the [worker runbook](WORKER.md).

The registration worker stops after repository setup. See [workload delivery](https://github.com/platform-factory/platform-factory/blob/main/docs/design/workload-delivery.md) for what happens after registration. It does not provision Google Cloud identities, registries or databases, register Argo CD applications, configure telemetry or activate a release.

## Upgrade the starter and worker

Drain pending registrations before changing either template. Compare both templates
against reviewed sibling checkouts with `python3 -B check_templates.py`. Upgrade the
worker, protected catalogue and starter copies together. Repeat the parity check at
the reviewed pins before reopening registration. Existing repositories must add
their own reviewed build declaration. Keep the original release pair selected
until a replacement is verified. Revert worker and templates together
if parity or independent review fails.

## Check changes

```sh
./pf validate
python3 -m unittest discover -s tests -v
```

The [validation workflow](.github/workflows/validate.yml) runs without write permissions. Its PR check also runs `./pf validate --base BASE_COMMIT_SHA` to require a single new registration per workload request. The workflow also runs the [data checks](resources/) and [runner tests](ops/). The [registration tests](tests/) use temporary Git repositories and simulated API responses. The [chart test](tests/test_charts.py) fills every starter for every profile and renders all three environments, as delivered and with a release filled in. It needs [Helm](https://helm.sh/docs/intro/install/) 3.19.4 and network access to download the chart, and is skipped without Helm. `./pf validate` and `./pf demo` need neither. The separate .NET smoke test uses Docker, Helm and curl. The container path has no prescribed application test suite.

## Review domain data access

Use the [offline data request checks](resources/) to compare an exclusive database request or a shared resource grant with a trusted registration snapshot. The review reports proposed changes and retained data. It has no provisioning credentials. A reserved project cannot receive data grants. The separate [bucket experiment](resources/PROBE.md) exercises shared access and revocation using disposable identities.

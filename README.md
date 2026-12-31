# platform-domains

Start with a domain such as [Orders](domains/orders/domain.yaml). The file names the team that owns the domain and the environments where its services may run. [Management](https://github.com/platform-factory/platform-management) reads a pinned copy to set up each environment.

Use `./pf new` here to create a service repository from a starter. Register the service with a file in [platform-apps](https://github.com/platform-factory/platform-apps). The service repository chooses which image runs in each environment.

In a fork, replace `organization` and the groups in [catalog.yaml](catalog.yaml), the sample domain and the [CODEOWNERS](.github/CODEOWNERS) rules together. The tests use a separate [example registry](examples/registry/), so they still work after Orders is removed.

## Start a service

You need Python 3.10 or newer and Git. Run the commands below from the top of this repository.

**[Check your Git name and email](https://github.com/platform-factory/platform-factory/blob/main/docs/TRY-IT.md#start-a-new-service) before running `./pf new`.** It makes a local commit with that identity. The platform requires a public service repository, so the name, email and source will be public if you continue to GitHub. You can use a GitHub no-reply address. An HTTP service starts with a private endpoint.

```sh
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
./pf new status-api --domain orders --profile http
```

`./pf new` creates the repository beside this one or in the folder you give with `--output`. It works offline. **For a local trial, stop here.** To register the service, review the first commit and follow the four steps it prints.

1. **Publish the repository and its history on GitHub.** This requires an organization owner's login here. If the name is taken, stop and choose another.
2. **Protect its `main` branch**, with the same login. The rules are in [service-ruleset.json](registry/service-ruleset.json): every change needs a pull request, and the starter's own check, `verify`, must pass. The command stops if the repository already has a ruleset.
3. **Write the service's file**, on a new branch in a checkout of platform-apps. The command asks GitHub for the repository's numeric ID and puts it in the file, with the first path in [catalog.yaml](catalog.yaml) that stays inside the domain's environments. If none does, `pf new` stops before it writes anything. It stops if the file already exists.
4. **Open one pull request in platform-apps with that file.** Its check asks GitHub about steps 1 and 2, so it fails until both are done.

Merging the service file registers it in the approved environments. The starters check changes but do not publish images. To use the [shared publishing workflow](https://github.com/platform-factory/platform-workflows#publish-a-service), add a Dockerfile if needed, `tests/image.sh`, a workflow caller and its three variables. [Publishing access](https://github.com/platform-factory/platform-access#let-a-service-publish-its-image) takes two pull requests and an administrator sync. After publishing, [name the image in the workload's folder](#what-gets-created) to release it.

**For a new domain**, ask an administrator to confirm the handoff to each cluster. Until then its service files have no effect and the checks cannot tell you why. The starters use the development, staging and production path. The shared tools use a separate path that `./pf new` does not generate.

## Choose a starter

`--profile` picks how the service runs. It uses the [container starter](templates/container/), which holds no application source. Your team brings the source, dependencies and tests.

| Profile | What the team supplies |
|---|---|
| `http` | A private HTTP server listening on 8080 with `GET /healthz` for readiness |
| `worker` | A long-running process with no Service |
| `job` | A command that exits on completion, with a manual sync for each release |
| `cronjob` | A command that exits on completion and a schedule. The starter holds a placeholder schedule to change. |

For a working .NET API use `--template dotnet-webapi` instead of `--profile`. The [.NET starter](templates/dotnet-webapi/) contains an HTTP API, a health endpoint, a non-root chiseled runtime image definition, a container check and agent instructions.

To see a small HTTP service run without a starter, use `python3 examples/python-http/server.py --check`. The [Python example](examples/python-http/PYTHON.md) needs only Python.

## What gets created

Each starter begins with one workload, a part of the service that runs on its own, and names it after the service. A service can have [several](templates/container/README.md#add-another-workload). Under `k8s/`, each of `dev`, `staging` and `prod` has a folder per workload, with two files. `values.yaml` holds every setting for that environment. `Chart.yaml` names the version of the `workload` chart it uses. A chart is a template that turns settings into Kubernetes YAML, and this one is in [platform-blueprints](https://github.com/platform-factory/platform-blueprints). The team needs values, not YAML. Every environment starts with `tag: unpublished`, so nothing is rendered until the first release.

To prepare a candidate, build an image, put its path and tag in `k8s/dev/<workload>/values.yaml` (a digest for `job` and `cronjob`), render it and open a pull request. The [container starter's guide](templates/container/README.md#prepare-a-candidate) gives the steps.

The clusters accept a container in any language. The root `workload.yaml` records the language and a quoted version, and nothing in the clusters reads it. `./pf validate-build ../YOUR-REPOSITORY/workload.yaml` is an optional check of that file. It knows only the [build matrix](registry/build-v1.json): .NET 10 for `http` and Python 3.13 for all profiles. It refuses any other language, but the clusters do not.

`pf new` does not create Google Cloud identities, registries or databases, configure telemetry or release anything. See [workload delivery](https://github.com/platform-factory/platform-factory/blob/main/docs/design/workload-delivery.md) for what happens next.

## Who owns a domain

The [Orders record](domains/orders/domain.yaml) uses `ownerGroup: orders-engineering`. The catalogue maps that key to a GitHub team, which `pf new` writes into the new repository's CODEOWNERS file. GitHub ignores a team there until it exists and can write to the repository. The [management settings](https://github.com/platform-factory/platform-management/blob/main/docs/domain-groups.md) can map the same key to an existing Google Group for project and namespace access. An operator verifies the two mappings separately. Nothing here grants access by itself.

Platform maintains the catalogue, the domains, the starters and retired domain names. Workload deployment, shared database grants, public routes and production approval are separate decisions.

## Change a starter

The two starters are also published, as [template-container](https://github.com/platform-factory/template-container) and [template-dotnet-webapi](https://github.com/platform-factory/template-dotnet-webapi). Change both copies in the same round. With the published ones checked out beside this repository, `python3 -B check_templates.py` compares every file. Existing services keep their files and take a starter's fixes through their own pull requests.

## Check changes

```sh
./pf validate
python3 -m unittest discover -s tests -v
```

`./pf validate` checks the domains, the catalogue and that every starter can be filled in. It refuses a domain name that the clusters would refuse. The [tests](tests/) run `pf new` for every starter, and the commands it prints with a stand-in for GitHub. The [chart test](tests/test_charts.py) renders all three environments, as delivered and with a release filled in. It needs [Helm](https://helm.sh/docs/intro/install/) 3.19.4 and network access to download the chart, and is skipped without Helm.

The [validation workflow](.github/workflows/validate.yml) runs both without write permissions, and the [data checks](resources/). The separate .NET smoke test uses Docker, Helm and curl. The container path has no prescribed application test suite.

## Review domain data access

Use the [offline data request checks](resources/) to compare an exclusive database request or a shared resource grant with a trusted snapshot of the domain's services. The review reports proposed changes and retained data. It has no provisioning credentials. A reserved project cannot receive data grants. The separate [bucket experiment](resources/PROBE.md) exercises shared access and revocation using disposable identities.

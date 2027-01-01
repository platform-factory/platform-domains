# platform-domains

Start with a domain such as [Orders](domains/orders/domain.yaml). The file names the team that owns the domain and the environments where its services can run. The [management repository](https://github.com/platform-factory/platform-management) reads a pinned copy to set up each environment.

Use `./pf new` in this repository to create a service repository from a starter. Register the service with a file in [`platform-apps`](https://github.com/platform-factory/platform-apps). The service repository chooses which image runs in each environment.

In a fork, replace `organization` and the groups in [`catalog.yaml`](catalog.yaml), the sample domain, and the [`CODEOWNERS`](.github/CODEOWNERS) rules together. The tests use a separate [example registry](examples/registry/), so they still work after you remove Orders.

## Start a service

You need Python 3.10 or later and Git.

Before you run `./pf new`, [check your Git name and email](https://github.com/platform-factory/platform-factory/blob/main/docs/TRY-IT.md#start-a-new-service). The command makes a local commit with that identity.

> **Caution:** The platform requires a public service repository, so the name, email, and source become public if you continue to GitHub. You can use a GitHub no-reply address.

From the top of this repository, install the requirements and create an example HTTP service named `status-api` in the `orders` domain:

```bash
python3 -m venv .venv
. .venv/bin/activate
python3 -m pip install -r requirements.txt
./pf new status-api --domain orders --profile http
```

`./pf new` creates the repository beside this one or in the folder that you give with `--output`. It works offline. An HTTP service starts with a private endpoint.

For a local trial, stop here. To register the service, review the first commit, and then follow the four steps that the command prints:

1. Publish the repository and its history on GitHub. In this organization, this step requires an organization owner's login. If the name is taken, stop and choose another.
2. Protect the repository's `main` branch with the same login. The rules are in [`service-ruleset.json`](registry/service-ruleset.json): every change needs a pull request, and the starter's own check, `verify`, must pass. The command stops if the repository already has a ruleset.
3. In a checkout of `platform-apps`, write the service's file on a new branch. The command asks GitHub for the repository's numeric ID and puts it in the file, with the first path in [`catalog.yaml`](catalog.yaml) that stays inside the domain's environments. If no path does, `pf new` stops before it writes anything. The command also stops if the file already exists.
4. In `platform-apps`, open one pull request with that file. Its check asks GitHub about steps 1 and 2, so it fails until both are done.

Merging the service file registers the service in the approved environments.

The starters check changes but don't publish images. To use the [shared publishing workflow](https://github.com/platform-factory/platform-workflows#publish-a-service), add the following to the service repository:

- A Dockerfile, if needed
- `tests/image.sh`
- A workflow caller and its three variables

[Publishing access](https://github.com/platform-factory/platform-access#let-a-service-publish-its-image) takes two pull requests and an administrator sync. After publishing, release the image by [naming it in the workload's folder](#what-gets-created).

For a new domain, ask an administrator to confirm the handoff to each cluster. Until then, the domain's service files have no effect, and the checks can't tell you why. The starters use the development, staging, and production path. The shared tools use a separate path that `./pf new` doesn't generate.

## Choose a starter

The `--profile` flag picks how the service runs. It uses the [container starter](templates/container/), which holds no application source. Your team brings the source, dependencies, and tests. The following table lists the profiles:

| Profile | What the team supplies |
|---|---|
| `http` | A private HTTP server that listens on port `8080`, with `GET /healthz` for readiness |
| `worker` | A long-running process with no Service |
| `job` | A command that exits on completion, with a manual sync for each release |
| `cronjob` | A command that exits on completion, and a schedule to replace the starter's placeholder |

For a working Python API, use `--template python-webapi` instead of `--profile`. The [Python starter](templates/python-webapi/) contains an HTTP API, a health endpoint, a definition of a slim image without root permissions, a container check, and agent instructions.

To see a small HTTP service run without a starter, use `python3 examples/python-http/server.py --check`. The [Python example](examples/python-http/PYTHON.md) needs only Python.

<a name="what-gets-created"></a>

## Contents of a service repository

Each starter begins with one workload, a part of the service that runs on its own, and names it after the service. You can [add more workloads](templates/container/README.md#add-another-workload) to a service.

Under `k8s/`, each of `dev`, `staging`, and `prod` has a folder per workload, with two files:

- `values.yaml` holds every setting for that environment.
- `Chart.yaml` names the version of the `workload` chart that the workload uses.

A chart is a template that turns settings into Kubernetes YAML. The `workload` chart is in [`platform-blueprints`](https://github.com/platform-factory/platform-blueprints). The team needs values, not YAML. Every environment starts with `tag: unpublished`, so nothing is rendered until the first release.

To prepare a candidate, follow these steps. For details, see [Prepare a candidate](templates/container/README.md#prepare-a-candidate) in the container starter's guide.

1. Build an image.
2. Put the image's path, tag, and digest in `k8s/dev/WORKLOAD/values.yaml`, where `WORKLOAD` is the workload's folder. The clusters pull the image by its digest and refuse a tag without one. For `job` and `cronjob`, use the digest alone.
3. Render the chart.
4. Open a pull request.

The clusters accept a container in any language. The root `workload.yaml` file records the language and a quoted version, and nothing in the clusters reads it. To check that file, you can optionally run `./pf validate-build ../REPOSITORY_NAME/workload.yaml`, where `REPOSITORY_NAME` is the service repository's folder. The check knows only the [build matrix](registry/build-v1.json): Python 3.12 and 3.13. It refuses any other language, but the clusters don't.

`pf new` doesn't create Google Cloud identities, registries, or databases, configure telemetry, or release anything. For more information about what happens next, see [workload delivery](https://github.com/platform-factory/platform-factory/blob/main/docs/design/workload-delivery.md).

## Domain ownership

The [Orders record](domains/orders/domain.yaml) uses `ownerGroup: orders-engineering`. The catalog maps that key to a GitHub team, which `pf new` writes into the new repository's `CODEOWNERS` file. GitHub ignores a team there until the team exists and can write to the repository.

The [management settings](https://github.com/platform-factory/platform-management/blob/main/docs/domain-groups.md) can map the same key to an existing Google Group for project and namespace access. An operator verifies the two mappings separately. Nothing in this repository grants access by itself.

Platform maintains the catalog, the domains, the starters, and retired domain names. Workload deployment, shared database grants, public routes, and production approval are separate decisions.

## Change a starter

The two starters are also published, as [`template-container`](https://github.com/platform-factory/template-container) and [`template-python-webapi`](https://github.com/platform-factory/template-python-webapi). Change both copies in the same round. To compare every file, check out the published starters beside this repository, and then run `python3 -B check_templates.py`. Existing services keep their files and take a starter's fixes through their own pull requests.

## Check changes

From the top of this repository, validate the registry and run the tests:

```bash
./pf validate
python3 -m unittest discover -s tests -v
```

`./pf validate` checks the domains, the catalog, and that every starter can be filled in. It refuses a domain name that the clusters would refuse.

The [tests](tests/) run `pf new` for every starter, and run the commands that it prints with a stand-in for GitHub. The [chart test](tests/test_charts.py) renders all three environments, both as delivered and with a release filled in. It needs [Helm](https://helm.sh/docs/intro/install/) 3.19.4 and network access to download the chart, and is skipped without Helm.

The [validation workflow](.github/workflows/validate.yml) runs both commands without write permissions, and also runs the [data checks](resources/). The Python starter's own check uses Docker, Helm, and curl. The container path has no prescribed application test suite.

## Review domain data access

To compare an exclusive database request or a shared resource grant with a trusted snapshot of the domain's services, use the [offline data request checks](resources/). The review reports proposed changes and retained data. It has no provisioning credentials. A reserved project can't receive data grants. The separate [bucket experiment](resources/PROBE.md) exercises shared access and revocation by using disposable identities.

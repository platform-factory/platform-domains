# Bring your application source

This starter gives **__WORKLOAD__** an independent release path in **__DOMAIN__**. Its profile is `__PROFILE__`. [`./pf new`](https://github.com/platform-factory/platform-domains#start-a-service) in platform-domains writes a repository from this starter and fills in these names in [workload.yaml](workload.yaml) and [k8s/](k8s/). Teams supply their source, in any language, and run their tests. The starter has no application runtime, deployment credentials or image.

The clusters accept a container in any language. `workload.yaml` starts with Python 3.13 as an example, so change it to what you use. Nothing in the clusters reads that file. `./pf validate-build` in platform-domains is an optional check of it. That check knows only .NET 10 for `http` and Python 3.13 for every profile, and refuses anything else.

## What runs in each environment

`k8s/dev`, `k8s/staging` and `k8s/prod` each hold one folder per workload. A workload is a part of the service that runs on its own. This service starts with one, called `__WORKLOAD__`. Its folder holds two files.

| File | What it holds |
|---|---|
| `values.yaml` | Every setting for that environment. Edit this one. |
| `Chart.yaml` | Which version of the `workload` chart the environment uses. |

A chart is a template that turns settings into Kubernetes YAML. This one is in [platform-blueprints](https://github.com/platform-factory/platform-blueprints). All three environments start with `tag: unpublished`, which means nothing is released, so the chart renders nothing.

### Add another workload

A service can have several workloads, such as a web server and a worker, that run different programs from the same image. To add one, copy a workload's folder in each environment and rename it, for example `k8s/dev/worker/`. In its `values.yaml`, set `name: "__WORKLOAD__--worker"`, the `type` and a `command`. This needs chart version 1.1.0 or later. Then add the workload to the service's file in platform-apps.

## Prepare a candidate

You need [Helm](https://helm.sh/docs/intro/install/) 3.19.4, the version Argo CD v3.4.19 uses.

1. Add a Dockerfile, then build and test the image. This starter has no publishing step yet. [Hello World](https://github.com/platform-factory/hello-world) shows one. Keep evidence of the source revision and digest. The cluster accepts one image path only: `workloadRegistry` in [platform-config](https://github.com/platform-factory/platform-config/blob/main/fleet/dev/values.yaml), then `/__WORKLOAD__`.
2. Check that the image runs as a numeric non-root user on a read-only filesystem without extra capabilities, volumes or credentials. The image entry point runs as supplied.
3. In [`k8s/dev/__WORKLOAD__/values.yaml`](k8s/dev/__WORKLOAD__/values.yaml), set `image.repository` to the image path without a tag. Then name the image in one of two ways. For `http` and `worker`, set `tag` to a release tag: the first 12 characters of the commit, a dash and the UTC build time, such as `a1b2c3d4e5f6-20260101T090000Z`. The chart refuses other tags. For `job` and `cronjob`, replace the whole `tag` line with `digest: sha256:` and 64 lowercase hexadecimal characters. A CronJob starts with a placeholder `schedule`, so change that too. Review the requests and limits.
4. Render it and read the whole output.

```sh
helm dependency update k8s/dev/__WORKLOAD__ &&
  helm template __WORKLOAD__ k8s/dev/__WORKLOAD__ --namespace __DOMAIN__
```

5. Open a pull request. Leave the other environments unreleased until you promote to them. To promote, open a pull request that puts the same image in the next environment's folder. To move to a newer chart, change both version numbers in that folder's `Chart.yaml`, dev first.

| Profile | Container contract |
|---|---|
| `http` | Listen on port 8080, return success for `GET /healthz` and accept private traffic through a ClusterIP Service. The chart keeps it running for 60 seconds before shutdown, while the load balancer stops sending it requests. |
| `worker` | Run continuously with no Service. |
| `job` | Exit with status zero on success. Review retries and the five-minute deadline. Sync manually. |
| `cronjob` | Run to completion on the chosen schedule. Concurrent runs are forbidden. |

## Review and release

As an optional offline check, [review.py](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) compares the rendered output with what you expect to run. It needs Python 3.10+ with PyYAML and a trusted sibling checkout of `platform-config`. Set `APPROVED_IMAGE` from the workflow run that built and published the image. Do not take it from the change you are reviewing.

```sh
helm dependency update k8s/dev/__WORKLOAD__ &&
  helm template __WORKLOAD__ k8s/dev/__WORKLOAD__ --namespace __DOMAIN__ > rendered.yaml &&
  python3 ../platform-config/fleet/containers/review.py --kind __PROFILE__ \
    --namespace __DOMAIN__ --name __WORKLOAD__ --image "$APPROVED_IMAGE" < rendered.yaml
```

Two repositories decide what runs:

- The file `__DOMAIN__/__WORKLOAD__.yaml` in [platform-apps](https://github.com/platform-factory/platform-apps) registers this service: its repository, its workloads with a profile each, and the path its releases take through the environments. Nothing runs in an environment outside that path, even if its `k8s/` folder here names an image.
- The `main` branch here names the image. An `http` or `worker` service [follows main](https://github.com/platform-factory/platform-config/tree/main/fleet#follow-main), so a merge is the release. A person [syncs each release](https://github.com/platform-factory/platform-config/tree/main/fleet#release-one-workload-at-a-pinned-digest) of a `job` or `cronjob`.

Review any managed data, secrets or network changes separately.

[Licence](LICENSE) · [Attribution](NOTICE)

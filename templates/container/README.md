# Bring your application source

This starter gives `__WORKLOAD__` an independent release path in the `__DOMAIN__` domain. Its profile is `__PROFILE__`. The [`./pf new` command](https://github.com/platform-factory/platform-domains#start-a-service) in `platform-domains` writes a repository from this starter and fills in these names in [`workload.yaml`](workload.yaml) and [`k8s/`](k8s/). Teams supply their source, in any language, and run their tests. The starter has no application runtime, deployment credentials, or image.

The clusters accept a container in any language. The `workload.yaml` file starts with Python 3.13 as an example, so change it to what you use. Nothing in the clusters reads that file. The `./pf validate-build` command in `platform-domains` is an optional check of it. That check knows only Python 3.12 and 3.13, and refuses anything else.

## Environment folders

The `k8s/dev`, `k8s/staging`, and `k8s/prod` folders each hold one folder per workload. A workload is a part of the service that runs on its own. This service starts with one, called `__WORKLOAD__`. Its folder holds the following files:

- `values.yaml`: every setting for that environment. Edit this one.
- `Chart.yaml`: which version of the `workload` chart the environment uses.

A chart is a template that turns settings into Kubernetes YAML. This one is in [`platform-blueprints`](https://github.com/platform-factory/platform-blueprints). All three environments start with `tag: unpublished`, which means nothing is released, so the chart renders nothing.

### Add another workload

A service can have several workloads, such as a web server and a worker, that run different programs from the same image. An extra workload needs chart version 1.1.0 or later. To add a workload, follow these steps:

1. In each environment, copy a workload's folder and rename the copy, for example to `k8s/dev/worker/`.
2. In the `values.yaml` file of each copy, set `name: "__WORKLOAD__--worker"`, the `type`, and a `command`.
3. In `platform-apps`, add the workload to the service's file.

## Prepare a candidate

You need [Helm](https://helm.sh/docs/intro/install/) 3.19.4, the version that Argo CD v3.4.19 uses.

The following table lists the container contract for each profile:

| Profile | Container contract |
|---|---|
| `http` | Listen on port 8080, return success for `GET /healthz`, and accept private traffic through a ClusterIP Service. The chart keeps the container running for 60 seconds before shutdown, while the load balancer stops sending it requests. |
| `worker` | Run continuously with no Service. |
| `job` | Exit with status zero on success. Review retries and the five-minute deadline. Sync manually. |
| `cronjob` | Run to completion on the chosen schedule. Concurrent runs are forbidden. |

To prepare a candidate for dev, follow these steps:

1. Add a Dockerfile.
2. Build and test the image. Check that it runs as a numeric non-root user on a read-only file system without extra capabilities, volumes, or credentials. The image entry point runs as supplied.
3. Publish the image, and keep evidence of the source revision and digest. The cluster accepts one image path only: the `workloadRegistry` value in the [`platform-config` settings for dev](https://github.com/platform-factory/platform-config/blob/main/fleet/dev/values.yaml), followed by `/__WORKLOAD__`. This starter has no publishing step. For an example of one, see [Hello World](https://github.com/platform-factory/hello-world).
4. In [`k8s/dev/__WORKLOAD__/values.yaml`](k8s/dev/__WORKLOAD__/values.yaml), set `image.repository` to the image path without a tag.
5. In the same file, name the image in the way that fits the profile:
   - For `http` and `worker`, set `tag` to a release tag: the first 12 characters of the commit, a hyphen, and the UTC build time, such as `a1b2c3d4e5f6-20260101T090000Z`. Under it, add a `digest` line with `sha256:` and the 64 lowercase hexadecimal characters of that image's digest. Copy both values from the same publish run. The chart refuses other tags, and a tag without a digest.
   - For `job` and `cronjob`, replace the whole `tag` line with `digest: sha256:` and 64 lowercase hexadecimal characters.

   The cluster pulls the image by its digest, so a different image behind the same tag can't start. For `http` and `worker`, the tag tells people which release is running. Nothing checks that the tag and the digest name the same image. The cluster refuses a tag without a digest and, for `http` and `worker`, a digest without a tag.
6. For `cronjob`, change `schedule`, which starts as a placeholder.
7. Review the resource requests and limits.
8. Render the chart and read the whole output:

   ```bash
   helm dependency update k8s/dev/__WORKLOAD__ &&
     helm template __WORKLOAD__ k8s/dev/__WORKLOAD__ --namespace __DOMAIN__
   ```

9. Open a pull request. Leave the other environments unreleased until you promote to them.

To promote, open a pull request that puts the same image in the next environment's `values.yaml` file. For `http` and `worker`, copy the `tag` and `digest` lines together.

To move to a newer chart, change both version numbers in each environment's `Chart.yaml` file, starting with dev.

## Review and release

As an optional offline check, the [`review.py` script](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) compares the rendered output with what you expect to run. It needs Python 3.10 or later with PyYAML and a trusted sibling checkout of `platform-config`.

Set `APPROVED_IMAGE` from the workflow run that built and published the image. Don't take it from the change that you're reviewing. Then render the chart and review the output:

```bash
helm dependency update k8s/dev/__WORKLOAD__ &&
  helm template __WORKLOAD__ k8s/dev/__WORKLOAD__ --namespace __DOMAIN__ > rendered.yaml &&
  python3 ../platform-config/fleet/containers/review.py --kind __PROFILE__ \
    --namespace __DOMAIN__ --name __WORKLOAD__ --image "$APPROVED_IMAGE" < rendered.yaml
```

Two repositories decide what runs:

- The file `__DOMAIN__/__WORKLOAD__.yaml` in [`platform-apps`](https://github.com/platform-factory/platform-apps) registers this service: its repository, its workloads with a profile each, and the path its releases take through the environments. Nothing runs in an environment outside that path, even if its `k8s/` folder here names an image.
- The `main` branch here names the image. An `http` or `worker` service [follows `main`](https://github.com/platform-factory/platform-config/tree/main/fleet#follow-main), so a merge is the release. For a `job` or `cronjob`, a person [syncs each release](https://github.com/platform-factory/platform-config/tree/main/fleet#release-one-workload-at-a-pinned-digest).

Review any managed data, secrets, or network changes separately.

[License](LICENSE) · [Attribution](NOTICE)

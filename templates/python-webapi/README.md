# __WORKLOAD__

A Python 3.12 HTTP API in the `__DOMAIN__` domain. `GET /` returns `Hello, World!` as plain text. `GET /healthz` returns `Healthy` when the application is serving requests.

## Run locally

You need Python 3.12. To run the API on your machine, follow these steps:

1. Install the libraries:

   ```bash
   python3.12 -m venv .venv
   .venv/bin/pip install --require-hashes -r requirements.txt
   ```

2. Start the API:

   ```bash
   .venv/bin/python -m uvicorn main:app --app-dir src --port 8080
   ```

3. In a second terminal, check both endpoints:

   ```bash
   curl -fsS http://127.0.0.1:8080/
   curl -fsS http://127.0.0.1:8080/healthz
   ```

## Build files

The [Dockerfile](Dockerfile) builds the image. This starter has no publishing step. For an example of one, see [Hello World](https://github.com/platform-factory/hello-world).

The [`workload.yaml`](workload.yaml) file records the language and version. The clusters accept a container in any language and never read that file. The `./pf validate-build` command in `platform-domains` is an optional check of it, and knows only Python 3.12 and 3.13.

## Update the libraries

The [`requirements.in`](requirements.in) file names the libraries that the service uses. The [`requirements.txt`](requirements.txt) file lists the exact version and checksum of those and of everything they need. After you add a library, or to move to newer versions, run the following command with Python 3.12:

```bash
.venv/bin/pip install pip-tools
.venv/bin/pip-compile --generate-hashes --strip-extras --upgrade requirements.in
```

## Verify the container

With Docker, [Helm](https://helm.sh/docs/intro/install/) 3.19.4, and curl installed, run `bash tests/check.sh`. The check renders each environment, builds a non-root image on Ubuntu's slim Python image, and exercises both endpoints locally. CI has no publishing or deployment step.

## Role in Platform Factory

The [`./pf new` command](https://github.com/platform-factory/platform-domains#start-a-service) in `platform-domains` writes a repository from this starter and fills in the workload and domain names. The [Hello World pilot](https://github.com/platform-factory/hello-world) adds a separate publishing workflow.

The file `__DOMAIN__/__WORKLOAD__.yaml` in [`platform-apps`](https://github.com/platform-factory/platform-apps) registers the repository and lists the environments it can run in. Registration alone runs nothing. A listed environment starts after its folder here names a release.

## Prepare a release

The `k8s/dev`, `k8s/staging`, and `k8s/prod` folders each hold one folder per workload. A workload is a part of the service that runs on its own. This service starts with one, called `__WORKLOAD__`. Its folder holds the following files:

- `values.yaml`: every setting for that environment.
- `Chart.yaml`: which version of the `workload` chart the environment uses.

A chart is a template that turns settings into Kubernetes YAML. This one is in [`platform-blueprints`](https://github.com/platform-factory/platform-blueprints). All three environments start with `tag: unpublished`, which means nothing is released, so the chart renders nothing.

To prepare a release for dev, follow these steps:

1. Build an image from the [Dockerfile](Dockerfile).
2. Publish the image. The cluster accepts one image path only: the `workloadRegistry` value in the [`platform-config` settings for dev](https://github.com/platform-factory/platform-config/blob/main/fleet/dev/values.yaml), followed by `/__WORKLOAD__`.
3. In [`k8s/dev/__WORKLOAD__/values.yaml`](k8s/dev/__WORKLOAD__/values.yaml), set `image.repository` to that path without a tag.
4. In the same file, name the release with two lines. Copy both values from the same publish run:
   - `tag`: replace `unpublished` with the release tag. The tag is the first 12 characters of the commit, a hyphen, and the UTC build time, such as `a1b2c3d4e5f6-20260101T090000Z`.
   - `digest`: add this line under the tag, with the image's digest, which is `sha256:` and 64 lowercase hexadecimal characters.

   The cluster pulls the image by its digest, so a different image behind the same tag can't start. The tag tells people which release is running. Nothing checks that the two lines name the same image. The cluster refuses a tag without a digest, a digest without a tag, and any other tags or names.
5. Render the chart and review the entire output:

   ```bash
   helm dependency update k8s/dev/__WORKLOAD__
   helm template __WORKLOAD__ k8s/dev/__WORKLOAD__ --namespace __DOMAIN__
   ```

6. Optional: As an offline check, run the [`review.py` script](https://github.com/platform-factory/platform-config/tree/main/fleet/containers) on the rendered output.
7. Open a pull request.

The service [follows `main`](https://github.com/platform-factory/platform-config/tree/main/fleet#follow-main), so a merge is the release. The owning team reviews production changes.

To promote, open a pull request that copies the `tag` and `digest` lines to the next environment's `values.yaml` file. Always copy the two lines together.

To move to a newer chart, change both version numbers in each environment's `Chart.yaml` file, starting with dev.

For data access, see [Optional resource requests](resources/README.md). Public routing belongs in `edge-config`.

# Work on __WORKLOAD__

Before you change anything, read [`README.md`](README.md) and [`workload.yaml`](workload.yaml). To check a change, run `bash tests/check.sh` from the repository root. Report any checks that couldn't run.

## Settings

- Each environment's settings are in `k8s/ENVIRONMENT/WORKLOAD/values.yaml`, where `ENVIRONMENT` is `dev`, `staging`, or `prod` and `WORKLOAD` is the workload's folder. A release changes the image's `tag` and `digest` lines in that file, always together.
- There is no generated YAML to edit.
- The `platform-apps` repository lists the service's workloads and the path its releases take.

## Rules for changes

- Keep one service in this repository. It can have several workloads.
- Use `__DOMAIN__` as the service's namespace.
- If the chart lacks a setting, ask for it in [`platform-blueprints`](https://github.com/platform-factory/platform-blueprints).
- Make ownership changes through `platform-domains`.
- For release changes, propose a pull request.
- Keep credentials out of Git.
- Leave the cluster and cloud accounts untouched.

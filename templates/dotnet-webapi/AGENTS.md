# Working on __WORKLOAD__

Read [README.md](README.md) and [workload.yaml](workload.yaml). Run `bash tests/check.sh` from the repository root. Report any checks that could not run.

Each environment's settings are in `k8s/<environment>/<workload>/values.yaml`. A release changes its image line. There is no generated YAML to edit. If the chart lacks a setting, ask for it in [platform-blueprints](https://github.com/platform-factory/platform-blueprints).

Keep one service in this repository. It can have several workloads. Use `__DOMAIN__` as its namespace. Ownership changes go through `platform-domains`. Its workloads and the path its releases take are listed in `platform-apps`. Propose a pull request for release changes, keep credentials out of Git and leave the cluster and cloud accounts untouched.

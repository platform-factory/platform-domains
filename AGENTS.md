# Work on platform-domains

Read `README.md`, `catalog.yaml`, and the target domain declaration. Start a service with
`./pf new NAME --domain DOMAIN --profile http`, where `NAME` is the service and `DOMAIN` is
its domain. For the container starter, choose `http`, `worker`, `job`, or `cronjob`. For the
optional Python starter, use `--template python-webapi` instead of `--profile`. The command only
writes a local folder. Don't commit that folder here.

The command prints further commands that create and protect a public repository. They need an
organization owner's login. Run them only when the owner has asked for that service.
Services are listed in `platform-apps`, never here.

To check a change, run `./pf validate` and `python3 -m unittest discover -s tests`. With Helm
3.19.4 installed, the tests also render every starter.

A starter's `k8s/ENVIRONMENT/WORKLOAD/values.yaml` file holds the settings, where
`ENVIRONMENT` is `dev`, `staging`, or `prod`, and `WORKLOAD` is the workload's folder. Follow these
rules when you change a starter:

- Don't add Kubernetes YAML to a starter.
- Keep `templates/container` and `templates/python-webapi` as byte-for-byte copies of the
  published starters. Compare them with `python3 -B check_templates.py`.
- Don't run Helm inside `templates/`, because the files it downloads would become part of the
  starter.

Keep a change to a domain, an owner, or a permission separate from a change to a starter.

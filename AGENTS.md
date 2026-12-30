# Working with platform-domains

Read README.md, catalog.yaml and the target domain declaration. Start a service with
`./pf new NAME --domain DOMAIN --profile http`. Choose `http`, `worker`, `job` or `cronjob`
for the container starter. Use `--template dotnet-webapi` for the optional .NET starter.
The command only writes a local folder. Do not commit that folder here.

It prints commands that create and protect a public repository. They need an organization
owner's login. Run them only when the owner has asked for that service. Services are
listed in platform-apps, never here.

Run `./pf validate` and `python3 -m unittest discover -s tests`.

A starter's `k8s/<environment>/<workload>/values.yaml` holds the settings. Do not add Kubernetes YAML
to a starter. `templates/container` and `templates/dotnet-webapi` must stay byte-for-byte
copies of the published starters. Compare them with `python3 -B check_templates.py`.
With Helm 3.19.4 installed, the tests also render every starter. Do not run Helm inside
`templates/`, because the files it downloads would become part of the starter.

Keep a change to a domain, an owner or a permission separate from a change to a starter.

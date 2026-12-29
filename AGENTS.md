# Working with platform-domains

Read README.md, catalog.yaml and the target domain declaration. Preview a request with
`./pf workload create NAME --domain DOMAIN --profile http --dry-run`. Choose
`http`, `worker`, `job` or `cronjob` for an existing container. Use
`--template dotnet-webapi` for the optional .NET starter. Keep images out of registrations.
For local review, omit `--dry-run` and inspect the single file created.
Run `./pf validate` and `python3 -m unittest discover -s tests`.
The local `./pf demo` tries Python on loopback. Use `./pf demo --profile http`
for a container repository with nothing released, or `./pf demo --example dotnet` for the .NET starter.

A starter's `k8s/<environment>/values.yaml` holds the settings. Do not add Kubernetes YAML
to a starter. `templates/container` and `templates/dotnet-webapi` must stay byte-for-byte
copies of the published starters. Compare them with `python3 -B check_templates.py`.
With Helm 3.19.4 installed, the tests also render every starter. Do not run Helm inside
`templates/`, because the files it downloads would become part of the starter.

The container starter is local while its catalogue repository is null.
Only use `--pr` for a configured starter when the developer asks to publish a registration. Keep a registration
separate from changes to owners, domain definitions, permissions and templates.
The deployment worker runs under platform control. Never use its credentials here.

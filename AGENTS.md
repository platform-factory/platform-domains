# Working with platform-domains

Read README.md, catalog.yaml and the target domain declaration. Preview a request with
`./pf workload create NAME --domain DOMAIN --profile http --dry-run`. Choose
`http`, `worker`, `job` or `cronjob` for an existing container. Use
`--template dotnet-webapi` for the optional .NET starter. Keep images out of registrations.
For local review, omit `--dry-run` and inspect the single file created.
Run `./pf validate` and `python3 -m unittest discover -s tests`.
The local `./pf demo` tries Python on loopback. Use `./pf demo --profile http`
for empty overlays or `./pf demo --example dotnet` for the .NET starter.

The container starter is local while its catalogue repository is null.
Only use `--pr` for a configured starter when the developer asks to publish a registration. Keep a registration
separate from changes to owners, domain definitions, permissions and templates.
The deployment worker runs under platform control. Never use its credentials here.

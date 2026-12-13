# Working with platform-domains

Read README.md, catalog.yaml and the target domain declaration. Preview a request with
`./pf workload create NAME --domain DOMAIN --template dotnet-webapi --dry-run`.
For local review, omit `--dry-run` and inspect the single file created.
Run `./pf validate` and `python3 -m unittest discover -s tests`.

Only use `--pr` when the developer asks to publish a registration. Keep a registration
separate from changes to owners, domain definitions, permissions and templates.
The deployment worker runs under platform control. Never use its credentials here.

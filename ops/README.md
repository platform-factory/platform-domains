# Run one registration on a trusted host

An operator runs [registration.py](registration.py) on one persistent POSIX worker. It wraps the [existing worker](../WORKER.md) and authenticates as a GitHub App. The default command checks one already-merged pull request. It never submits a PR, writes a review or approves a request. Nothing here creates an App, installs a key or deploys a listener.

## Before using real credentials

Run the offline tests from the repository root with Python 3.10+ and the [pinned PyYAML dependency](../requirements.txt) installed.

```sh
python3 -I -B ops/test_registration.py -v
```

The tests replace the signer and GitHub transport with local fixtures. They exercise the real approval checks and replay logic against disposable SQLite files.

For actual operations, install a platform-reviewed copy of the entire registry at an independently verified commit SHA on the worker. Use a read-only installation and a trusted Python environment with OpenSSL on the system executable path. Run as a dedicated OS account. Keep unreviewed PR code, developer CLIs and CI jobs off this host. The runner refuses inherited `PF_APP_TOKEN`, `GH_TOKEN` and `GITHUB_TOKEN` values.

Follow [the registry prerequisites](../WORKER.md#prepare-a-sandbox) for branch protection, independent domain approval, team membership and exact template contents. GitHub App access must cover the registry, trusted template and newly generated private repositories. Verify the organisation’s installation scope and policy for new repositories first. Use an isolated organisation for the initial test.

| Operation | Requested installation permissions |
|---|---|
| Verify a merged PR | Contents, Checks and Pull requests read on `platform-domains`, plus organisation Members read |
| Apply an approved request | Contents write, Administration write, Checks read, Pull requests read and organisation Members read across the installation’s authorised repositories |

Apply needs access to a repository that does not exist when the token is issued, so it does not narrow the repository list. With an all-repositories installation these are powerful permissions. Restrict who can run this program and protect the App key accordingly. See GitHub’s [installation token scope](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-an-installation-access-token-for-a-github-app), [template generation](https://docs.github.com/en/rest/repos/repos#create-a-repository-using-a-template) and [team grant](https://docs.github.com/en/rest/teams/teams#add-or-update-team-repository-permissions) documentation.

## Private host files

Use a single persistent directory outside the checkout on a local filesystem supporting file locks. The worker account must own the directory (0700) and its files (0400 or 0600). Use a stable, trusted parent path. Keep the key and database out of source control, caches and build artifacts.

| File | Purpose |
|---|---|
| `installation.yaml` | Verified organisation and App identifiers. It also provides the exclusive local lock. |
| `app.pem` | GitHub App RSA signing key supplied privately by the operator. Use a noninteractive PEM file readable only by the worker. |
| `bindings.sqlite` | Persistent repository IDs, original registration revisions and setup status. The database must be writable (0600). |

Example `installation.yaml` with fictional identifiers

```yaml
org: example-org
orgId: 101
appId: 202
installationId: 303
contributions:
  memberTeam: enterprise-members
  restrictedRepositories: [example-restricted]
```

The runner signs a short-lived [App JWT](https://docs.github.com/en/apps/creating-github-apps/authenticating-with-a-github-app/generating-a-json-web-token-jwt-for-a-github-app), checks that GitHub returns the pinned organisation, App and active installation, and exchanges it for one installation token. It exposes the token to the existing worker in the same process only during the call. It clears the variable and requests revocation on exit. If revocation is unconfirmed or the process was killed, check the App activity and token expiry. Never enable shell tracing or dump the process environment.

## Operator commands

Run from the trusted installation. Replace the example directory and PR number with independently verified values. Verification creates and revokes a temporary token and reads GitHub data. It leaves repositories, teams and the ledger unchanged.

```sh
WORKER_HOME=/var/lib/platform-domains
PR_NUMBER=42
python3 -I -B ops/registration.py --home "$WORKER_HOME" --pr "$PR_NUMBER"
```

Check the returned `approval-verified` status, organisation, repository, registration revision, team and independent reviewer. Verification only checks the merged registration. Target availability, published template parity and write permissions can still block setup.

**Only for a brand-new installation with no prior bindings**, create the ledger once. This command is local and refuses to overwrite a file. If a ledger exists elsewhere, stop and recover it before proceeding. This runner expects its own organisation marker and does not automatically adopt an older, unmarked ledger.

```sh
python3 -I -B ops/registration.py --home "$WORKER_HOME" --initialize-ledger
```

After operator authorisation, run the same verified PR with the explicit write switch. The worker repeats the independent approval checks, reserves the name, creates a private repository, records its numeric ID, sets up the protected main branch and grants the owning team push access.

```sh
python3 -I -B ops/registration.py --home "$WORKER_HOME" --pr "$PR_NUMBER" --apply
```

## Retry and recovery

- Keep one active host and one ledger. Keep the configuration file in place while the worker holds its lock. Do not run the underlying adapter separately against this state.
- Back up the ledger independently using SQLite’s backup facility or a consistent offline snapshot. Protect the snapshot, verify restoration and preserve permissions.
- Run the [offline recovery test](test_registration.py) with `python3 -I -B ops/test_registration.py Host.test_backup_restores_binding_and_refuses_replaced_repository`. It makes a real SQLite backup using synthetic GitHub responses, verifies database integrity and restores the recorded binding. Replay must leave the repository unchanged and refuse a replacement with the same name. This exercise cannot validate the age or contents of an operator’s actual backup.
- For a known interrupted setup, retry the same PR on the original ledger. A completed binding returns `unchanged`. An unknown creation outcome needs [manual audit](../WORKER.md#what-happens-on-retry). Never adopt by name.
- If storage is lost, damaged or mismatched, stop all writers. Restore the last trusted backup on the same host, verify the organisation and reconcile repository IDs and all activity since that snapshot before re-enabling writes. Never initialise an empty replacement for a failed run.

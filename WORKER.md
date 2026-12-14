# Registration worker pilot

This is an adapter for a trusted runner that processes one event per invocation. The local demonstration uses a separate provider. The [operator runner](ops/) handles authentication and ledger locking for a single host. An administrator must configure the GitHub App and its installation independently. The local trial simulates the review.

## Prepare a sandbox

1. Put the registry in an organisation repository named `platform-domains`. Replace the example group, team and CODEOWNERS entries together. Protect `main`, require registry validation, enforce the correct owner reviews and prohibit bypasses. Test with separate developer and owner accounts. The worker checks branch protection and review evidence after merge. It cannot enforce organisation settings before merge.
2. Use the mappings in [catalog.yaml](catalog.yaml). The generic starter has `repository: null` and supports only local use until configured. For live generation in your organization, publish exactly [templates/container/](templates/container/) at the root of a maintained GitHub template on `main`. Set the catalogue entry to that template’s name in a separate platform review and install the same revision on the trusted worker. The archived placeholder is unrelated. For the optional .NET starter, publish [templates/dotnet-webapi/](templates/dotnet-webapi/) as `template-dotnet-webapi`. Restrict maintainers and verify byte equality, including dotfiles.
3. Run a pinned, Platform-reviewed copy of this worker independently of all registration PRs. Keep its code, token source, templates, catalogue and storage out of PR control. Use a sandbox without broad default repository access. Confirm private repository creation and branch protection are available on its GitHub plan.
4. Supply a short-lived GitHub App installation token through `PF_APP_TOKEN`. The deployment must handle issuance, refresh and access to new repositories. Review the required permissions for [reading reviews](https://docs.github.com/en/rest/pulls/reviews), [checking team membership](https://docs.github.com/en/rest/teams/members), [generating a private repository](https://docs.github.com/en/rest/repos/repos#create-a-repository-using-a-template), [writing Git content](https://docs.github.com/en/rest/git/trees), [protecting main](https://docs.github.com/en/rest/branches/branch-protection) and [granting team access](https://docs.github.com/en/rest/teams/teams). Keep administration authority out of the developer CLI and PR checks.
5. Provide a worker-owned persistent directory for the SQLite binding ledger. Use one authoritative ledger across retries. Back it up independently of the runner. Never recreate it as a way to retry a failed request.

## Verify before enabling writes

With the installation token in the worker environment, this checks a merged registration using read-only API calls.

```sh
python3 -m registry.worker --org example-org --pr 42
```

It checks the actual merged PR, the file and its Git blob, the default branch history, uniqueness, the previous and current authority, and an independent human approval of the final PR head before merge. Reviewers must still be active team members at processing time. The API check cannot reconstruct historical team membership. The read-only result is an approval check only.

Finish pending registrations before changing the catalogue. Upgrade the trusted worker to the same reviewed revision. A catalogue mismatch blocks both paths. Confirm that `template` and `profile` match the registered request. Keep the numeric binding for the separate release review.

The selected template, registry CODEOWNERS and registry workflow files must match at the reviewed PR head, the first parent of the merge, current registry main and the trusted worker. The worker also compares the registration blob, owner and catalogue at review and merge. Finish pending registrations before updating templates or review controls. A mismatch stops processing before any write. Existing repositories keep their current files and receive template fixes through separate workload PRs.

For automated processing, subscribe the App to [pull request events](https://docs.github.com/en/webhooks/webhook-events-and-payloads#pull_request). A trusted receiver should enqueue closed, merged registration events and preserve the original body and signature. Pass the raw body on standard input, the original `X-Hub-Signature-256` in `PF_SIGNATURE` and the webhook secret in `PF_WEBHOOK_SECRET`. The worker [checks the signature](https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries) and reloads the PR from GitHub. Only the configured registry and a verified PR number are used.

The following invocation enables external writes. Use it only in a configured sandbox with a reviewed registration.

```sh
python3 -m registry.worker --org example-org --delivery \
  --state /var/lib/platform-domains/bindings.sqlite --apply
```

## Compare the published container starter

From a clean, trusted checkout of the registry, compare the complete Git trees. This includes dotfiles, executable bits and every nested directory. The commands need read access only. They leave the catalogue and worker unchanged.

```sh
(
  set -eu
  remote=repos/platform-factory/template-container
  test "$(gh api "$remote" --jq '[.is_template,.archived,.default_branch] | @tsv')" = "$(printf 'true\tfalse\tmain')"
  expected=$(git rev-parse HEAD:templates/container)
  published=$(gh api "$remote/commits/main" --jq '.commit.tree.sha')
  test "$expected" = "$published"
  printf 'Matching container starter tree %s\n' "$published"
)
```

Stop on a difference. Check the publication history before enabling registration. A matching tree says nothing about team permissions, review enforcement or App access. Verify those separately using the [sandbox checklist](#prepare-a-sandbox).

## What happens on retry

| Observed state | Behaviour |
|---|---|
| New approval and name available | Reserve the name in the ledger. Generate a private repository, persist its numeric ID, render workload metadata, require a reviewed PR on main, then grant the domain team push access. |
| Creation requested but ID unknown | Stop. Inspect the App audit history and reconcile the reservation manually. Never infer ownership from a name. |
| ID recorded and setup incomplete | Retry the same approved PR with the same ledger. Resume only if the recorded ID, owner, name and template or rendered content still match. |
| Provisioned | Verify the binding and return unchanged. Preserve developer edits. |
| Name occupied, ID changed, registration replaced, ownership changed or files differ unexpectedly | Stop for investigation. Do not adopt, overwrite, delete or transfer the repository automatically. |

For an operator retry, substitute `--pr NUMBER` for `--delivery`. Keep the same organisation and state path. A nonzero exit needs intervention or a bounded retry. Recheck the actual protection, team permissions and CI run in GitHub before treating the pilot as operational. Repository readiness in this ledger has no deployment or cloud authorization effect.

## Single-host execution

An operator can use the [trusted runner](ops/README.md) to issue a scoped, short-lived installation token, lock the local binding ledger and verify one approved request. The dry run is the default. Keep GitHub App keys outside this repository.

## Resolve the owning team for a release

Run `python3 -B -m registry.trial` to exercise registration, replay and lookup
for two disposable teams. For a trusted consumer use the following call with
inputs from a protected registry reader and the worker ledger.

```python
from registry.ownership import resolve

row = resolve(registry_clone, approved_pin, ledger_path, "orders", "status-api",
              organization=org, owner_id=org_id, observed=current_repository_get)
```

The pin is a full Git commit selected outside the release request. Supply the
current repository response from the host, including its owner, numeric ID,
private visibility, default branch and archive status.
The resolver reads only immutable Git objects, verifies registration ancestry
and owner continuity and uses a read-only SQLite connection. A renamed,
transferred, unready, ambiguous or replaced repository needs investigation.
Reject missing evidence, including the preview's absent registration. Start a
separate reviewed rebind after an owner transfer and recheck retained access.
No lookup confers IAM privileges or establishes MFA compliance.

## Protect new repositories before granting access

The worker requires [Checks read access](https://docs.github.com/en/rest/checks/runs). It verifies the registry job
for the reviewed head and the generated repository's verify job for its actual
head, each from the GitHub Actions App. Initial CI can still be pending. A
failure or pending check leaves the existing ledger row incomplete. Retry
the approved registration once CI succeeds. [Branch readback](https://docs.github.com/en/rest/branches/branch-protection) must require a
current branch, the designated check issuer, stale-review dismissal, owner
review, last-push approval and administrator enforcement. The worker verifies
the head and numeric ID before granting either team access.

Provision a visible platform team with write access through the independent
enterprise installation so it can own .github/**. The reviewed template's
CODEOWNERS is rendered with the registered application team and existing
platform team. Confirm both ownership patterns and effective rules, including
organization-level bypasses, with an independent operator. Test all workflows
and review expectations on a disposable target before enabling registration.

In a new enterprise installation include this block in the private
installation.yaml. Supply the actual all-members team and restricted repository
names separately. Leave organization base permissions disabled, verify private
fork/PR support, check inherited access and bind restricted proposals to the
approved team. For backward compatibility an installation without this block
continues to grant only the owning team.

```yaml
contributions:
  memberTeam: enterprise-members
  restrictedRepositories: [example-restricted]
```

The members team receives pull access only after successful protection checks.
This bootstrap path does not reconcile changes to existing grants. Offboarding,
team transfers, or moving to a restricted repository require explicit removal,
verification of inherited rights, and a separate controlled migration.

# Review domain data requests

This development prototype compares a workload's proposed access with an
operator-supplied inventory. It prints a review report. It never contacts
Google Cloud, changes a registration, grants access or provisions resources.

Run from the repository root with Python 3.10+ and the project's pinned PyYAML.

```sh
python3 -B -m resources.review --registration resources/examples/registration.yaml resources/examples/request.yaml
python3 -B -m unittest discover -s resources/tests
```

The synthetic [request](examples/request.yaml) removes a reader from the shared
`journal` database and requests an exclusive `drafts` database. The report shows
`data: retain` for the journal, keeps its writer and proposes withdrawing only
the reader's grant (`to: null`). Hello World has no data dependency.

## Separate the two inputs

- **Platform** supplies a trusted [snapshot](examples/registration.yaml) from
  the registration system and management handoff. Include the authenticated
  source workload, all registered workloads and existing resources in that
  domain and environment. Never accept this input from a workload branch.
  The tool validates registration shape against the local catalog and domain.
  It cannot verify provenance, completeness, approvals or live access.
- **The owning workload** keeps its full request in its own `resources/`
  directory. Each resource has a unique logical name, an owner and explicit
  consumer permissions. The domain owner reviews access changes, including
  requests for new consumers. A clean report confers no approval.

The validator derives `<prefix>-dev-<domain>` from the snapshot. Development
is the only supported environment. Set `reservationOnly` from management's
`reserveOrdersOnly` for Orders. A reserved, missing or ambiguous readiness
value stops review with a nonzero exit and no report. Never infer billing
or connectivity from the existence of a project or namespace.

| Resource kind | Allowed requests per workload |
| --- | --- |
| `cloud-sql-database` | `read`, `read-write` |
| `storage-bucket` | `read`, `write`, `read-write` |
| `bigtable-table` | `read`, `read-write` |

These are logical permissions. The request cannot choose IAM roles, project IDs,
identities, networking or compute. An exclusive resource allows only the owner
as a consumer. A shared one allows named workloads in the same domain. Ownership
alone grants no access. Use `consumers: {}` to remove every grant while retaining
the resource. Omission, ownership transfer, changing kind or sharing mode and
retirement require separate review and are rejected here.

The examples register no workloads. The registry CLI and CI do not run this
review. A trusted inventory exporter, access enforcement, independent approval
checks and tests of effective permissions are still needed.

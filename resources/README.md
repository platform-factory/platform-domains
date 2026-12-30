# Domain data requests

Use the review command to see access changes and the planner to generate
Config Connector resources for a development domain. Both commands read local
files and print JSON. Neither grants access, runs an approval process or contacts
a cluster. The separate [bucket experiment](PROBE.md) produces manifests for a
platform operator to exercise on GKE. Hello World has no data dependency. The [reported bucket test](https://github.com/platform-factory/platform-domains/pull/5) used disposable clients in isolated namespaces and preserved the object after the reader lost access.

From the repository root use Python 3.10+ with the project's pinned PyYAML.

```sh
python3 -B -m resources.review --registration resources/examples/registration.yaml resources/examples/request.yaml
python3 -B -m resources.plan --registration resources/examples/data-registration.yaml --placement resources/examples/placement.yaml resources/examples/data.yaml
python3 -B -m unittest discover -s resources/tests
```

The first example withdraws a reader from the shared journal database while
retaining its data and writer. The second produces five data objects and six
desired IAM grants. It separately identifies one bucket creation permission
to remove from a reader. All inputs are synthetic and register nothing.

## Separate authority from the request

- A workload owner keeps [requests](examples/data.yaml) beside the source in
  `resources/`. Include the complete set of resources owned by this workload.
  Each needs a unique logical name, owner, sharing mode and explicit consumer
  permissions. The request cannot select a project, service account, IAM role,
  network or compute resource.
- Platform supplies the [trusted registration snapshot](examples/data-registration.yaml)
  from independently verified inputs. Include the authenticated source workload,
  the domain's workloads and full existing inventory. Take the workloads from the
  domain's folder in [platform-apps](https://github.com/platform-factory/platform-apps).
  The records keep this tool's own format, which nothing else reads. Set `reservationOnly`
  from management's `reserveOrdersOnly` for Orders. Missing or uncertain readiness,
  a reservation and a mismatched domain block output. The tool validates the
  records against the local catalog and domain.
- Platform also supplies [placement](examples/placement.yaml). Verify the numeric
  project ID belongs to the derived `<prefix>-dev-platform` project, and the domain
  project is `<prefix>-dev-<domain>`. The tool checks names and formats only.
  Verify billing, required APIs, parent resources and identities outside this tool.
  Keep both trusted files outside the workload's control.
- Domain owners review consumer changes. Ownership alone confers no data access.
  An `exclusive` resource permits only its owner as a consumer. A `shared` resource
  allows named services in this domain. To remove every grant retain the resource
  with `consumers: {}`. Omission, transfer, sharing changes and retirement are
  rejected. Revoke grants before retiring a workload or changing identities.

## Access provided by the plan

| Logical resource | Allowed permissions | Translation |
| --- | --- | --- |
| `storage-bucket` | `read`, `write`, `read-write` | Private, uniform-access bucket in us-central1. [Viewer](https://docs.cloud.google.com/storage/docs/access-control/iam-roles) can list and read objects. Creator can add new objects. Combining the two does not permit overwrite or deletion. |
| `pubsub-topic` | `publish`, `subscribe`, `publish-subscribe` | [Publisher](https://docs.cloud.google.com/pubsub/docs/access-control) on the topic, subscriber on one pull subscription per consuming service. Subscriptions do not expire automatically. Unacknowledged messages have seven days of retention. |
| `bigtable-table` | `read`, `read-write` | A protected table with a `data` column family and [table-level](https://docs.cloud.google.com/bigtable/docs/access-control) reader or user role. Row writes may delete data. |
| `cloud-sql-database` | Review accepts `read`, `read-write`. Planning requires zero prior and desired consumers. | The [database](https://docs.cloud.google.com/config-connector/docs/reference/resource-docs/sql/sqldatabase) is retained. It cannot be an IAMPolicyMember target. Resolve SQL privileges and revocations through a separate database owner process. The planner stops instead of issuing project-wide roles. |

SQL and Bigtable require pre-existing, ready Config Connector instances named
`<domain-project>-sql` and `<domain-project>-bigtable` in `environments`. Verify
their actual projects before review. No instance, network or user is created.
The generated resource names depend on project, logical name and kind.

List only services using [direct GKE federation](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/workload-identity)
in `directWorkloads`. Each needs a dedicated, unannotated Kubernetes service
account matching the workload name in its domain namespace. Linked Google
service accounts need a different authorization path. The same namespace and
account name in another cluster sharing the workload pool represent the same
principal. Isolate that pool and restrict who can create pods as these accounts.

## Review and reconciliation

Inspect the complete plan before any change. Confirm the live resource IDs,
ownership, current policies and absence of naming collisions. Never auto-adopt
an existing bucket. A trusted operator must handle all four arrays.

1. `withdraw` contains exactly the old IAMPolicyMember objects to **delete**.
   Compare the full live binding, scope and identity before deletion. Wait for
   reconciliation and confirm access is gone. Applying this array restores access.
2. `data` contains desired objects for management namespace `environments`.
   Apply in order and wait for each observed generation to become ready.
3. `grants` contains desired [IAMPolicyMember](https://docs.cloud.google.com/config-connector/docs/reference/resource-docs/iam/iampolicymember)
   objects. Apply after verifying their targets. Test both access and denial.
4. `retainWithoutChanges` records subscriptions whose consumers left. Leave
   them intact. Retain their inventory independently and account for cost and
   queued messages before reattaching a consumer.

Data objects use `deletion-policy: abandon`. IAM grants use ordinary deletion.
Never prune these plans wholesale. Persist the reconciled inventory only
after checking effective access. The tool cannot attest snapshot provenance,
review authority or runtime behavior. Registry CI does not invoke this planner.

For structural checks install `jsonschema` and run
`python3 -B -m resources.check_schemas`. This downloads six checksum-pinned public
CRDs at the same revision as platform-management. For offline checks pass
`--cache DIR` with files named like `storagebuckets.storage.cnrm.cloud.google.com.yaml`.
Schema validation cannot establish controller readiness or authorization.

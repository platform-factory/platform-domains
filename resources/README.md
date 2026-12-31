# Domain data requests

Use the review command to see access changes, and the planner to generate
Config Connector resources for a development domain. Both commands read local
files and print JSON. Neither grants access, runs an approval process, or contacts
a cluster.

The separate [bucket experiment](PROBE.md) produces manifests for a platform
operator to exercise on Google Kubernetes Engine (GKE). Hello World has no data
dependency. The [reported bucket test](https://github.com/platform-factory/platform-domains/pull/5)
used disposable clients in isolated namespaces and preserved the object after the
reader lost access.

You need Python 3.10 or later with the project's pinned PyYAML. From the repository
root, run the review example, the planner example, and the tests:

```bash
python3 -B -m resources.review --registration resources/examples/registration.yaml resources/examples/request.yaml
python3 -B -m resources.plan --registration resources/examples/data-registration.yaml --placement resources/examples/placement.yaml resources/examples/data.yaml
python3 -B -m unittest discover -s resources/tests
```

The review example withdraws a reader from the shared journal database while
retaining its data and writer. The planner example produces five data objects and
six desired Identity and Access Management (IAM) grants. It separately identifies
one bucket creation permission to remove from a reader. All inputs are synthetic
and register nothing.

## Separate authority from the request

The following list describes who supplies each input and who reviews changes:

- **Request.** A workload owner keeps [requests](examples/data.yaml) beside the
  source in `resources/`. Include the complete set of resources that this workload
  owns. Each resource needs a unique logical name, owner, sharing mode, and explicit
  consumer permissions. The request can't select a project, service account, IAM
  role, network, or compute resource.
- **Registration.** Platform supplies the
  [trusted registration snapshot](examples/data-registration.yaml) from
  independently verified inputs. Include the authenticated source workload, the
  domain's workloads, and the full existing inventory. Take the workloads from the
  domain's folder in [`platform-apps`](https://github.com/platform-factory/platform-apps).
  The records keep this tool's own format, which nothing else reads. For Orders, set
  `reservationOnly` from management's `reserveOrdersOnly`. Missing or uncertain
  readiness, a reservation, or a mismatched domain blocks output. The tool validates
  the records against the local catalog and domain.
- **Placement.** Platform also supplies the [placement file](examples/placement.yaml).
  Verify that the project number belongs to the derived `PREFIX-dev-platform`
  project, and that the domain project is `PREFIX-dev-DOMAIN`, where `PREFIX` is the
  management project prefix and `DOMAIN` is the domain's name. The tool checks
  names and formats only. Verify billing, required APIs, parent resources, and
  identities outside this tool. Keep both trusted files outside the workload's
  control.
- **Consumer review.** Domain owners review consumer changes. Ownership alone confers
  no data access. An `exclusive` resource permits only its owner as a consumer. A
  `shared` resource allows named services in this domain. To remove every grant,
  retain the resource with `consumers: {}`. The tool rejects omission, transfer,
  sharing changes, and retirement. Revoke grants before you retire a workload or
  change identities.

## Access provided by the plan

The following table shows the permissions that each resource allows and what the
planner turns them into:

| Logical resource | Allowed permissions | Translation |
| --- | --- | --- |
| `storage-bucket` | `read`, `write`, `read-write` | Private, uniform-access bucket in `us-central1`. The viewer role can list and read objects. The creator role can add new objects. Combining the two doesn't permit overwrite or deletion. For more information, see [Cloud Storage roles](https://docs.cloud.google.com/storage/docs/access-control/iam-roles). |
| `pubsub-topic` | `publish`, `subscribe`, `publish-subscribe` | Publisher role on the topic, and subscriber role on one pull subscription per consuming service. Subscriptions don't expire automatically. Unacknowledged messages have seven days of retention. For more information, see [Pub/Sub access control](https://docs.cloud.google.com/pubsub/docs/access-control). |
| `bigtable-table` | `read`, `read-write` | A protected table with a `data` column family and a table-level reader or user role. Row writes can delete data. For more information, see [Bigtable access control](https://docs.cloud.google.com/bigtable/docs/access-control). |
| `cloud-sql-database` | Review accepts `read` and `read-write`. Planning requires zero prior and desired consumers. | The database is retained. It can't be an `IAMPolicyMember` target. Resolve SQL privileges and revocations through a separate database owner process. The planner stops instead of issuing project-wide roles. For more information, see the [`SQLDatabase` resource reference](https://docs.cloud.google.com/config-connector/docs/reference/resource-docs/sql/sqldatabase). |

SQL and Bigtable require pre-existing, ready Config Connector instances named
`DOMAIN_PROJECT-sql` and `DOMAIN_PROJECT-bigtable` in the `environments`
namespace, where `DOMAIN_PROJECT` is the domain project's ID. Verify their actual projects before review. The plan creates no instance,
network, or user. The generated resource names depend on project, logical name, and
kind.

In `directWorkloads`, list only services that use
[direct GKE federation](https://docs.cloud.google.com/kubernetes-engine/docs/how-to/workload-identity).
Each needs a dedicated, unannotated Kubernetes service account that matches the
workload name in its domain namespace. Linked Google service accounts need a
different authorization path. The same namespace and account name in another cluster
that shares the workload pool represent the same principal. Isolate that pool, and
restrict who can create pods as these accounts.

## Review and reconciliation

Inspect the complete plan before any change. Confirm the live resource IDs,
ownership, current policies, and absence of naming collisions. Never auto-adopt
an existing bucket.

A trusted operator must handle all four arrays:

1. `withdraw` contains exactly the old `IAMPolicyMember` objects to **delete**.
   Compare the full live binding, scope, and identity before deletion. Wait for
   reconciliation, and confirm that access is gone. Applying this array restores
   access.
2. `data` contains desired objects for the management namespace `environments`.
   Apply them in order, and wait for each observed generation to become ready.
3. `grants` contains desired [`IAMPolicyMember` objects](https://docs.cloud.google.com/config-connector/docs/reference/resource-docs/iam/iampolicymember).
   Apply them after you verify their targets. Test both access and denial.
4. `retainWithoutChanges` records subscriptions whose consumers left. Leave
   them intact. Retain their inventory independently, and account for cost and
   queued messages before you reattach a consumer.

Data objects use `deletion-policy: abandon`. IAM grants use ordinary deletion.
Never prune these plans wholesale. Persist the reconciled inventory only
after you check effective access. The tool can't attest snapshot provenance,
review authority, or runtime behavior. Registry CI doesn't invoke this planner.

### Check the schemas

For structural checks, install `jsonschema` and run
`python3 -B -m resources.check_schemas`. The command downloads six checksum-pinned
public CustomResourceDefinitions at the same revision as `platform-management`. For
offline checks, pass `--cache DIR`, where `DIR` is a folder of files with names like
`storagebuckets.storage.cnrm.cloud.google.com.yaml`. Schema validation can't
establish controller readiness or authorization.

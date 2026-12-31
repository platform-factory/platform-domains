# Disposable two-consumer bucket check

An operator can test bucket access in a billed development Orders project.
The generator prints manifests only. Applying them creates real cloud resources
and runs short-lived Google Kubernetes Engine (GKE) Jobs. This experiment has no
application traffic, public endpoint, Service, Hello World grant, or production
target.

## Before you begin

Verify each of the following conditions:

- Management Config Connector has Storage access and Identity and Access
  Management (IAM) policy permissions.
- The Storage API is enabled.
- The development cluster uses GKE Workload Identity Federation in
  `PREFIX-dev-platform`, where `PREFIX` is the management project prefix.
- Orders isn't reserved. If it is, stop.
- Nobody else can launch pods as the probe service accounts.
- You have distinct, verified `kubectl` contexts for management and development.

## Generate the manifests

Set the variables that the commands use:

- Set `PREFIX` to the trusted management project prefix.
- Set `PLATFORM_NUMBER` to the development platform project's number, not its ID.
- Set `MGMT_CONTEXT` and `DEV_CONTEXT` to the names of the management and
  development contexts.

Generate a fresh suffix for each trial, and keep it through cleanup. From the
repository root, generate the suffix and print the manifests for the first three
phases:

```bash
SUFFIX=$(python3 -c 'import secrets; print(secrets.token_hex(6))')
render_probe() {
  python3 -B -m resources.probe --project-prefix "$PREFIX" \
    --platform-number "$PLATFORM_NUMBER" --suffix "$SUFFIX" \
    --confirm-active-orders "$1"
}
render_probe bucket
render_probe clients
render_probe grants
```

Inspect the generated names. If either namespace, any binding, or the bucket
already exists, stop.

## Run the phases

Review each output. Apply or delete only in the context indicated. For example,
`render_probe bucket | kubectl --context "$MGMT_CONTEXT" create -f -` creates
the management declaration. Use `create` for new objects so that an unexpected
collision fails. Check readiness and success before continuing.

Run the phases in the order that the following table shows:

| Order | Phase | Context | Operation |
| --- | --- | --- | --- |
| 1 | `bucket` | Management | Create the private bucket declaration. Wait for `Ready`, and check public access prevention and the uniform bucket policy. |
| 2 | `clients` | Development | Create two restricted namespaces, network policies, and three unannotated Kubernetes service accounts. |
| 3 | `grants` | Management | Create the three bucket-specific `IAMPolicyMember` objects. Wait for `Ready`, and inspect the bucket policy. |
| 4 | `before` | Development | Create the three Jobs. Require all three to complete, and inspect the logs. |
| 5 | `withdraw` | Management | **Delete only** the reader grant, after comparing the live principal, role, and bucket. |
| 6 | `after` | Development | Create three fresh Jobs. Require all three to complete, and inspect the logs. |
| 7 | `retire` | Management | **Delete only** the two remaining writer grants. Confirm that the three principals' effective access is absent. |

The Jobs use a pinned Python image. Ingress is denied. Egress permits cluster DNS,
metadata access, and HTTPS to public addresses. The code calls GKE metadata and
Cloud Storage. Tokens remain in memory. The writer conditionally creates only
`proof` by using `ifGenerationMatch=0`. The reader's conditional create must return
an HTTP `403` status code. No overwrite or deletion permission is granted.

## Check the results

The following table shows the result that each Job expects before and after the
reader grant is withdrawn:

| Job prefix | Development namespace | Before withdrawal | After withdrawal |
| --- | --- | --- | --- |
| `writer` | `pf-data-$SUFFIX` | Create and read the expected bytes | Read the same bytes without creating them |
| `reader` | `pf-data-$SUFFIX` | Read the marker, denied creation | Read denied with HTTP `403` |
| `foreign` | `pf-other-$SUFFIX` | Read denied with HTTP `403` | Read denied with HTTP `403` |

The foreign Job uses the same service account name as the authorized reader
in a different namespace. This tests identity isolation. It doesn't register
another domain. The Jobs retry during IAM propagation. A failed token request,
timeout, missing object, or network failure can't satisfy the denial check.

Inspect the logs of the `after` Jobs:

```bash
kubectl --context "$DEV_CONTEXT" -n "pf-data-$SUFFIX" logs job/writer-after
kubectl --context "$DEV_CONTEXT" -n "pf-data-$SUFFIX" logs job/reader-after
kubectl --context "$DEV_CONTEXT" -n "pf-other-$SUFFIX" logs job/foreign-after
```

## Clean up

The bucket declaration uses `deletion-policy: abandon`. To clean up, follow these
steps:

1. Inspect partial failures, and remove any grants that are still present.
2. Check that both namespaces contain only experiment objects, and then delete
   the namespaces.
3. Confirm that the bucket declaration has the `deletion-policy: abandon`
   annotation and that no grants remain.
4. Remove the bucket declaration.
5. Verify that the test bucket and marker still exist.

### Dispose of the bucket

Disposal needs separate authorization.

> **Warning:** Stop on any unexpected content. Don't use recursive removal.

After disposal is authorized, follow these steps:

1. Verify that the bucket belongs to this exact trial and contains only the
   expected `proof` generation.
2. Delete that generation conditionally.
3. Remove the empty bucket.

Cloud Storage soft delete can retain data and incur charges after removal.

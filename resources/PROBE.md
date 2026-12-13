# Disposable two-consumer bucket check

An operator can test bucket access in a billed development Orders project.
The generator prints manifests only. Applying them creates real cloud resources
and runs short-lived GKE Jobs. This experiment has no application traffic,
public endpoint, Service, Hello World grant or production target.

Verify management Config Connector has Storage access and IAM policy permissions,
the Storage API is enabled and the development cluster uses GKE Workload Identity
Federation in `<prefix>-dev-platform`. Stop if Orders is reserved. Check that
nobody else can launch pods as the probe service accounts. Use distinct,
verified management and development contexts.

From the repository root set `PREFIX` to the trusted management project prefix
and `PLATFORM_NUMBER` to the development platform project's **number**. Generate
a fresh suffix for each trial. Keep it through cleanup. Inspect the generated
names and stop if either namespace, any binding or the bucket already exists.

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

Review each output. Apply or delete only in the context indicated. For example,
`render_probe bucket | kubectl --context "$MGMT_CONTEXT" create -f -` creates
the management declaration. Use `create` for new objects so an unexpected
collision fails. Check readiness and success before continuing.

| Order | Phase | Context | Operation |
| --- | --- | --- | --- |
| 1 | `bucket` | Management | Create the private bucket declaration. Wait for Ready and check public access prevention and uniform bucket policy. |
| 2 | `clients` | Development | Create two restricted namespaces, network policies and three unannotated Kubernetes service accounts. |
| 3 | `grants` | Management | Create the three bucket-specific IAMPolicyMember objects. Wait for Ready and inspect the bucket policy. |
| 4 | `before` | Development | Create the three Jobs. Require all three to complete and inspect logs. |
| 5 | `withdraw` | Management | **Delete only** the reader grant after comparing the live principal, role and bucket. |
| 6 | `after` | Development | Create three fresh Jobs. Require all three to complete and inspect logs. |
| 7 | `retire` | Management | **Delete only** the two remaining writer grants. Confirm the three principals' effective access is absent. |

The Jobs use a pinned Python image. Ingress is denied. Egress permits cluster DNS,
metadata access and HTTPS to public addresses. The code calls GKE metadata and
Cloud Storage. Tokens remain in memory. The writer conditionally creates only
`proof` using `ifGenerationMatch=0`. The reader's conditional create must return
403. No overwrite or deletion permission is granted.

| Job prefix | Development namespace | Before withdrawal | After withdrawal |
| --- | --- | --- | --- |
| `writer` | `pf-data-$SUFFIX` | Create and read the expected bytes | Read the same bytes without creating them |
| `reader` | `pf-data-$SUFFIX` | Read the marker, denied creation | Read denied with HTTP 403 |
| `foreign` | `pf-other-$SUFFIX` | Read denied with HTTP 403 | Read denied with HTTP 403 |

The foreign Job uses the same service account name as the authorised reader
in a different namespace. This tests identity isolation. It does not register
another domain. The Jobs retry during IAM propagation. A failed token request,
timeout, missing object or network failure cannot satisfy the denial check.

```bash
kubectl --context "$DEV_CONTEXT" -n "pf-data-$SUFFIX" logs job/writer-after
kubectl --context "$DEV_CONTEXT" -n "pf-data-$SUFFIX" logs job/reader-after
kubectl --context "$DEV_CONTEXT" -n "pf-other-$SUFFIX" logs job/foreign-after
```

Inspect partial failures and remove any grants still present before cleanup.
Check that both namespaces contain only experiment objects before deleting
them. The bucket declaration uses `deletion-policy: abandon`. After confirming
that annotation and the absence of grants, remove the declaration and verify
the test bucket and marker still exist. For separately authorised disposal,
verify the bucket belongs to this exact trial and contains only the expected
`proof` generation. Delete that generation conditionally and remove the empty
bucket. Stop on any unexpected content. Do not use recursive removal. Cloud
Storage soft delete can retain data and incur charges after removal.

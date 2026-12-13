"""Internal builders for management-cluster data and per-workload grants."""

from hashlib import sha256
import re

from registry.model import require

NS = "environments"
GROUPS = {
    "StorageBucket": "storage",
    "IAMPolicyMember": "iam",
    "PubSubTopic": "pubsub",
    "PubSubSubscription": "pubsub",
    "SQLDatabase": "sql",
    "BigtableTable": "bigtable",
}
BUCKET_ROLES = {
    "read": ("roles/storage.objectViewer",),
    "write": ("roles/storage.objectCreator",),
    "read-write": ("roles/storage.objectViewer", "roles/storage.objectCreator"),
}


def platform_number(value):
    require(
        isinstance(value, str) and re.fullmatch(r"[1-9][0-9]{4,18}", value),
        "Expected numeric development platform project number",
    )
    return value


def resource(kind, name, project, spec):
    annotations = {"cnrm.cloud.google.com/state-into-spec": "absent"}
    if kind != "IAMPolicyMember":
        annotations["cnrm.cloud.google.com/deletion-policy"] = "abandon"
        annotations["cnrm.cloud.google.com/project-id"] = project
    return {
        "apiVersion": f"{GROUPS[kind]}.cnrm.cloud.google.com/v1beta1",
        "kind": kind,
        "metadata": {"name": name, "namespace": NS, "annotations": annotations},
        "spec": spec,
    }


def bucket(project, name):
    return resource(
        "StorageBucket",
        name,
        project,
        {
            "resourceID": name,
            "location": "US-CENTRAL1",
            "storageClass": "STANDARD",
            "uniformBucketLevelAccess": True,
            "publicAccessPrevention": "enforced",
        },
    )


def grant(target, host, number, namespace, service, role):
    principal = (
        f"principal://iam.googleapis.com/projects/{platform_number(number)}/locations/global/"
        f"workloadIdentityPools/{host}.svc.id.goog/subject/ns/{namespace}/sa/{service}"
    )
    ref = {
        "kind": target["kind"],
        "apiVersion": target["apiVersion"],
        "name": target["metadata"]["name"],
    }
    # Bind the immutable KCC object name to the complete grant, including identity.
    key = f"{ref['kind']}:{ref['name']}:{principal}:{role}"
    name = "data-grant-" + sha256(key.encode()).hexdigest()[:32]
    return resource(
        "IAMPolicyMember",
        name,
        None,
        {
            "resourceRef": ref,
            "member": principal,
            "role": role,
        },
    )

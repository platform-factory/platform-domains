"""Compile one reviewed logical request into a Config Connector change plan."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys

import yaml

from registry.model import fields, read, require, slug
from resources.kcc import BUCKET_ROLES, bucket, grant, platform_number, resource
from resources.review import review


PARENTS = {"cloud-sql-database": "sql", "bigtable-table": "bigtable"}
BIGTABLE_ROLES = {"read": "roles/bigtable.reader", "read-write": "roles/bigtable.user"}


def validate_placement(registration, scope, placement):
    fields(
        placement,
        "platformProjectId",
        "platformProjectNumber",
        "domainProjectId",
        "directWorkloads",
        "instances",
    )
    host = registration["projectPrefix"] + "-dev-platform"
    project = scope["projectId"]
    require(
        placement["platformProjectId"] == host and placement["domainProjectId"] == project,
        "Project mismatch in operator placement",
    )
    platform_number(placement["platformProjectNumber"])
    direct = placement["directWorkloads"]
    require(isinstance(direct, list), "Supply the direct GKE Workload Identity services")
    services = {obj["metadata"]["name"] for obj in registration["workloads"]}
    for service in direct:
        require(slug(service) in services, "Unknown direct identity")
        require(service != "default", "A dedicated Kubernetes service account is required")
    require(len(direct) == len(set(direct)), "Duplicate direct identity")
    parents = placement["instances"]
    require(isinstance(parents, dict) and set(parents) <= set(PARENTS), "Unexpected parent")
    for kind, name in parents.items():
        require(name == f"{project}-{PARENTS[kind]}", "Unverified parent reference")


def physical_name(project, item, subscriber=None):
    # Keep the resource ID stable across access changes. Distinguish long names
    # and isolated subscriptions even when a human-readable prefix is truncated.
    key = f"{project}:{item['kind']}:{item['name']}:{subscriber or ''}"
    suffix = sha256(key.encode()).hexdigest()[:20]
    prefix = item["name"][:9].rstrip("-")
    return f"{project}-{prefix}-{suffix}"


def translate(project, item, placement):
    kind = item["kind"]
    name = physical_name(project, item)
    if kind == "storage-bucket":
        return bucket(project, name)
    if kind == "pubsub-topic":
        return resource("PubSubTopic", name, project, {"resourceID": name})
    require(kind in PARENTS and kind in placement["instances"], "Missing trusted parent instance")
    ref = {"name": placement["instances"][kind]}
    if kind == "bigtable-table":
        return resource(
            "BigtableTable",
            name,
            project,
            {
                "resourceID": name,
                "instanceRef": ref,
                "deletionProtection": "true",
                "columnFamily": [{"family": "data"}],
            },
        )
    # SQLDatabase has no IAMPolicyMember target. SQL privileges require a
    # separate database-side transaction, including explicit revocations.
    require(not item["consumers"], "Database privileges require the database owner")
    return resource(
        "SQLDatabase",
        name,
        project,
        {
            "resourceID": name.replace("-", "_"),
            "instanceRef": ref,
            "deletionPolicy": "ABANDON",
        },
    )


def build(scope, items, placement):
    project = scope["projectId"]
    objects = {}
    grants = {}

    def add(obj):
        name = obj["metadata"]["name"]
        collection = grants if obj["kind"] == "IAMPolicyMember" else objects
        require(name not in collection, "Duplicate physical object name")
        collection[name] = obj

    def bind(target, service, role):
        require(
            service in placement["directWorkloads"], "A verified direct GKE identity is required"
        )
        add(
            grant(
                target,
                placement["platformProjectId"],
                placement["platformProjectNumber"],
                scope["domain"],
                service,
                role,
            )
        )

    for item in sorted(items, key=lambda obj: obj["name"]):
        target = translate(project, item, placement)
        add(target)
        for service, permission in sorted(item["consumers"].items()):
            if target["kind"] == "StorageBucket":
                for role in BUCKET_ROLES[permission]:
                    bind(target, service, role)
            elif target["kind"] == "BigtableTable":
                bind(target, service, BIGTABLE_ROLES[permission])
            elif target["kind"] == "PubSubTopic":
                if permission in ("publish", "publish-subscribe"):
                    bind(target, service, "roles/pubsub.publisher")
                if permission in ("subscribe", "publish-subscribe"):
                    name = physical_name(project, item, service)
                    subscription = resource(
                        "PubSubSubscription",
                        name,
                        project,
                        {
                            "resourceID": name,
                            "topicRef": {"name": target["metadata"]["name"]},
                            "expirationPolicy": {"ttl": ""},
                            "messageRetentionDuration": "604800s",
                        },
                    )
                    add(subscription)
                    bind(subscription, service, "roles/pubsub.subscriber")
            else:
                raise ValueError("No supported grant translation")
    return objects, grants


def plan(registration, request, placement):
    result = review(registration, request)
    scope = result["target"]
    validate_placement(registration, scope, placement)
    previous = [
        item
        for item in registration["existingResources"]
        if item["owner"] == scope["sourceWorkload"]
    ]
    old_data, old_grants = build(scope, previous, placement)
    data, grants = build(scope, result["resources"], placement)
    # When the last subscriber leaves, retain the subscription without its IAM binding.
    retained = [old_data[name] for name in sorted(old_data.keys() - data.keys())]
    require(all(item["kind"] == "PubSubSubscription" for item in retained), "Data removal refused")
    return {
        "mode": "plan-only",
        "target": scope,
        "withdraw": [old_grants[name] for name in sorted(old_grants.keys() - grants.keys())],
        "data": list(data.values()),
        "grants": list(grants.values()),
        "retainWithoutChanges": retained,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--registration", type=Path, required=True)
    parser.add_argument("--placement", type=Path, required=True)
    parser.add_argument("request", type=Path)
    args = parser.parse_args()
    try:
        result = plan(read(args.registration), read(args.request), read(args.placement))
    except (ValueError, OSError, yaml.YAMLError, RecursionError) as exc:
        print(f"Plan rejected: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

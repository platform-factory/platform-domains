"""Validate a workload's proposed data dependencies without applying changes."""

import argparse
import json
from pathlib import Path
import re
import sys

import yaml

from registry.model import ROOT, fields, inventory, read, require, slug, validate


PERMISSIONS = {
    "cloud-sql-database": ("read", "read-write"),
    "storage-bucket": ("read", "write", "read-write"),
    "bigtable-table": ("read", "read-write"),
    "pubsub-topic": ("publish", "subscribe", "publish-subscribe"),
}
ENVIRONMENT_CODES = {"development": "dev"}


def target(registration):
    fields(
        registration,
        "domain",
        "environment",
        "projectPrefix",
        "reservationOnly",
        "sourceWorkload",
        "workloads",
        "existingResources",
    )
    catalog, domains, _ = inventory(ROOT)
    domain = slug(registration["domain"])
    require(domain in domains and domain != "platform", "Unknown or reserved domain")
    record = domains[domain]
    environment = slug(registration["environment"])
    require(environment in record["environments"], "Environment outside the domain registration")
    require(environment in ENVIRONMENT_CODES, "Only development is supported")
    prefix = registration["projectPrefix"]
    require(
        isinstance(prefix, str) and re.fullmatch(r"[a-z][a-z0-9-]{1,13}[a-z0-9]", prefix),
        "Invalid management project prefix",
    )
    project = f"{prefix}-{ENVIRONMENT_CODES[environment]}-{domain}"
    require(len(project) <= 30, "Derived domain project ID is too long")
    require(registration["reservationOnly"] is False, "Reserved or unconfirmed data project")

    # The operator supplies registrations from the trusted revision, never the request.
    workloads = registration["workloads"]
    require(isinstance(workloads, list), "Expected a list of registered workloads")
    names = set()
    for item in workloads:
        fields(item, "apiVersion", "kind", "metadata", "spec")
        fields(item["metadata"], "name")
        name = slug(item["metadata"]["name"])
        validate(f"domains/{domain}/workloads/{name}.yaml", item, record, catalog)
        require(name != domain and name not in names, "Ambiguous workload registration")
        names.add(name)
    source = slug(registration["sourceWorkload"])
    require(source in names, "Source repository has no workload in this domain")
    return {
        "domain": domain,
        "environment": environment,
        "projectId": project,
        "ownerGroup": record["ownerGroup"],
        "sourceWorkload": source,
    }, names


def index_resources(items, workloads):
    require(isinstance(items, list), "Expected a list of named resources")
    resources = {}
    for item in items:
        fields(item, "name", "kind", "owner", "sharing", "consumers")
        name = slug(item["name"])
        require(name not in resources, f"Duplicate resource name {name}")
        kind = slug(item["kind"])
        require(kind in PERMISSIONS, f"Unsupported data resource {kind}")
        owner = slug(item["owner"])
        require(owner in workloads, f"Unregistered owner of {name}")
        sharing = item["sharing"]
        require(sharing in ("shared", "exclusive"), f"Unknown sharing policy for {name}")
        consumers = item["consumers"]
        require(isinstance(consumers, dict), f"Expected workload permissions for {name}")
        for service, permission in consumers.items():
            require(slug(service) in workloads, f"Unknown consumer of {name}")
            require(sharing == "shared" or service == owner, f"{name} is exclusive to {owner}")
            require(permission in PERMISSIONS[kind], f"Invalid permission on {name}")
        resources[name] = item
    return resources


def review(registration, request):
    scope, workloads = target(registration)
    fields(request, "resources")
    existing = index_resources(registration["existingResources"], workloads)
    proposed = index_resources(request["resources"], workloads)
    source = scope["sourceWorkload"]
    for name, item in existing.items():
        if item["owner"] == source:
            require(name in proposed, f"Retain {name} explicitly, even without consumers")

    report = []
    for name, item in sorted(proposed.items()):
        require(item["owner"] == source, f"Only the owning workload may request {name}")
        previous = existing.get(name)
        if previous:
            for key in ("owner", "kind", "sharing"):
                require(item[key] == previous[key], f"Cannot change {key} of {name}")
        before = previous["consumers"] if previous else {}
        after = item["consumers"]
        report.append(
            {
                **item,
                "data": "retain" if previous else "new-request",
                "accessChanges": [
                    {"workload": service, "from": before.get(service), "to": after.get(service)}
                    for service in sorted(before.keys() | after.keys())
                    if before.get(service) != after.get(service)
                ],
            }
        )
    return {"mode": "review-only", "target": scope, "resources": report}


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--registration", type=Path, required=True, help="trusted domain snapshot")
    parser.add_argument("request", type=Path, help="workload resource declaration")
    args = parser.parse_args()
    try:
        result = review(read(args.registration), read(args.request))
    except (ValueError, OSError, yaml.YAMLError, RecursionError) as exc:
        print(f"Data request rejected: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

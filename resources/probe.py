"""Render one disposable Orders bucket experiment. There is no apply or delete client."""

import argparse
import re

import yaml

from registry.model import require
from resources.kcc import BUCKET_ROLES, bucket, grant, platform_number


def render(prefix, number, suffix, phase, active):
    require(active is True, "Do not use a reserved or unverified project")
    require(re.fullmatch(r"[a-z][a-z0-9-]{1,13}[a-z0-9]", prefix), "Invalid project prefix")
    require(re.fullmatch("[a-f0-9]{12}", suffix), "Use a fresh 12-digit lowercase hex suffix")
    platform_number(number)
    project = prefix + "-dev-orders"
    host = prefix + "-dev-platform"
    data = "pf-data-" + suffix
    other = "pf-other-" + suffix
    storage = bucket(project, f"{project}-probe-{suffix}")
    if phase == "bucket":
        return [storage]
    if phase in ("clients", "before", "after"):
        from resources.clients import clients, jobs

        if phase == "clients":
            return clients(data, other)
        return jobs(data, other, storage["spec"]["resourceID"], phase)

    writer = [
        grant(storage, host, number, data, "writer", role) for role in BUCKET_ROLES["read-write"]
    ]
    reader = [grant(storage, host, number, data, "reader", role) for role in BUCKET_ROLES["read"]]
    return {"grants": writer + reader, "withdraw": reader, "retire": writer}[phase]


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--project-prefix", required=True)
    parser.add_argument("--platform-number", required=True)
    parser.add_argument("--suffix", required=True)
    parser.add_argument("--confirm-active-orders", action="store_true")
    parser.add_argument(
        "phase", choices=["bucket", "clients", "grants", "before", "withdraw", "after", "retire"]
    )
    args = parser.parse_args()
    try:
        docs = render(
            args.project_prefix,
            args.platform_number,
            args.suffix,
            args.phase,
            args.confirm_active_orders,
        )
    except ValueError as exc:
        parser.error(str(exc))
    print(yaml.safe_dump_all(docs, sort_keys=False), end="")


if __name__ == "__main__":
    main()

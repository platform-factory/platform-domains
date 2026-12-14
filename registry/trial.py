"""Two synthetic domains and a disposable registration ledger. No remote provider."""

import json
import sqlite3
import tempfile
from pathlib import Path

import yaml

from .model import EXAMPLE, propose, read, require
from .ownership import resolve
from .provision import Local, approve, git, reconcile

ORG = "example-enterprise"
ROWS = (("orders", "hello-world", 10001), ("returns", "returns-api", 10002))


class SampleHost(Local):
    def create(self, req):
        super().create(req)
        (number,) = [
            number
            for domain, name, number in ROWS
            if (domain, name) == (req.domain, req.name)
        ]
        (self.directory / req.name / ".git/demo-id").write_text(str(number))
        return number


def observed(name, number):
    return {
        "name": name,
        "id": number,
        "owner": {"login": ORG, "id": 1},
        "archived": False,
        "private": True,
        "default_branch": "main",
    }


def register(directory):
    """Run the worker, including final-head review, then replay each request."""
    base, state = directory / "registry", directory / "bindings.sqlite"
    host = SampleHost(directory)
    db = sqlite3.connect(state)
    try:
        with db:
            db.execute("CREATE TABLE worker_identity (org TEXT, org_id INTEGER)")
            db.execute("INSERT INTO worker_identity VALUES (?,?)", (ORG, host.owner_id))
    finally:
        db.close()
    catalog = read(EXAMPLE / "catalog.yaml")
    catalog["groups"] = {}
    for domain, _, _ in ROWS:
        folder = base / "domains" / domain
        folder.mkdir(parents=True)
        group = domain + "-engineering"
        catalog["groups"][group] = domain + "-reviewers"
        (folder / "domain.yaml").write_text(
            yaml.safe_dump(
                {
                    "name": domain,
                    "ownerGroup": group,
                    "environments": ["development", "staging"],
                }
            )
        )
    (base / "catalog.yaml").write_text(yaml.safe_dump(catalog))
    git(base, "init", "-q", "-b", "main")
    git(base, "add", "--all")
    git(base, "commit", "-qm", "Reviewed synthetic owners")
    for domain, name, number in ROWS:
        req, _ = propose(base, domain, name, "container", profile="http")
        git(base, "add", "--", req.path)
        git(base, "commit", "-qm", "Register " + name)
        head = git(base, "rev-parse", "HEAD")
        pr = {
            "merged": True,
            "base": {"ref": "main"},
            "head": {"sha": head},
            "user": {"id": 11},
            "merged_at": "2026-12-13T01:00:00Z",
        }
        peer = domain + "-peer"
        review = {
            "user": {"id": 22, "type": "User", "login": peer},
            "state": "APPROVED",
            "commit_id": head,
            "submitted_at": "2026-12-13T00:59:00Z",
        }
        approve(
            pr,
            [review],
            req,
            lambda team, actor, expected=(domain + "-reviewers", peer): (
                (team, actor) == expected
            ),
        )
        for status in ("provisioned", "unchanged"):
            result = reconcile(host, state, req, head)
            require(
                (result["status"], result["repository_id"]) == (status, number),
                "Replay failed",
            )
    return base, git(base, "rev-parse", "HEAD"), state


def sample():
    with tempfile.TemporaryDirectory() as folder:
        args = register(Path(folder))
        return tuple(
            resolve(
                *args,
                domain,
                name,
                organization=ORG,
                owner_id=1,
                observed=observed(name, number),
            )
            for domain, name, number in ROWS
        )


if __name__ == "__main__":
    print(json.dumps(sample(), indent=2))

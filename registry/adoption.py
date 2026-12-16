"""Offline adoption fixtures. All review and private host observations are synthetic."""

import os
import re
import sqlite3
from contextlib import closing
from functools import partial
from pathlib import Path

import yaml

from .model import EXAMPLE, ROOT, propose, read, require, slug, team_for
from .ownership import resolve
from .provision import Local, approve, git, reconcile


class TrialHost(Local):
    def __init__(self, directory, organization, owner_id, numbers):
        super().__init__(
            directory,
            organization=organization,
            git_env={
                "PATH": os.environ["PATH"],
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_AUTHOR_DATE": "2026-12-14T00:00:00Z",
                "GIT_COMMITTER_DATE": "2026-12-14T00:00:00Z",
            },
        )
        self.owner_id = owner_id
        self.numbers = numbers

    def create(self, req):
        super().create(req)
        number = self.numbers[req.name]
        (self.directory / req.name / ".git/demo-id").write_text(str(number))
        return number

    def observed(self, req):
        return {
            "name": req.name,
            "id": self.lookup(req),
            "owner": {"login": self.organization, "id": self.owner_id},
            "archived": False,
            "private": True,
            "default_branch": git(
                self.directory / req.name, "branch", "--show-current", env=self.git_env
            ),
        }


def _review(req, revision, team, actor_id):
    peer = req.domain + "-peer"
    approve(
        {
            "merged": True,
            "base": {"ref": "main"},
            "head": {"sha": revision},
            "user": {"id": actor_id},
            "merged_at": "2026-12-14T00:02:00Z",
        },
        [
            {
                "user": {"id": actor_id + 1, "type": "User", "login": peer},
                "state": "APPROVED",
                "commit_id": revision,
                "submitted_at": "2026-12-14T00:01:00Z",
            }
        ],
        req,
        lambda group, login: group == team and login == peer,
    )


def register(directory, *, organization, owner_id, entries):
    """Create a temporary registry, two-step workload histories and a replayed ledger."""
    directory = Path(directory)
    require(
        directory.is_dir()
        and not directory.is_symlink()
        and not any(directory.iterdir()),
        "Expected an empty trial directory",
    )
    slug(organization)
    require(type(owner_id) is int and 0 < owner_id < 2**63, "Invalid owner ID")
    require(isinstance(entries, list) and entries, "Missing trial registrations")
    catalog = read(EXAMPLE / "catalog.yaml")
    groups = catalog["groups"] = {}
    domains, numbers = {}, {}
    for row in entries:
        domain, name = slug(row["domain"]), slug(row["name"])
        group, team = slug(row["ownerGroup"]), slug(row["reviewTeam"])
        record = {
            "name": domain,
            "ownerGroup": group,
            "environments": row["environments"],
        }
        require(
            groups.setdefault(group, team) == team
            and domains.setdefault(domain, record) == record,
            "Conflicting domain or team mapping",
        )
        team_for(domain, record, catalog)
        number = row["repositoryId"]
        require(
            isinstance(number, str)
            and re.fullmatch(r"[1-9][0-9]{0,18}", number)
            and int(number) < 2**63
            and int(number) not in numbers.values()
            and name not in numbers
            and name != "registry",
            "Invalid or duplicate repository",
        )
        require(
            row["profile"] in ("http", "worker"), "Expected an HTTP or worker trial"
        )
        numbers[name] = int(number)

    host = TrialHost(directory, organization, owner_id, numbers)
    run = partial(git, env=host.git_env)
    registry, state = directory / "registry", directory / "bindings.sqlite"
    with closing(sqlite3.connect(state)) as db, db:
        db.execute("CREATE TABLE worker_identity (org TEXT, org_id INTEGER)")
        db.execute("INSERT INTO worker_identity VALUES (?,?)", (organization, owner_id))
    for domain, record in domains.items():
        folder = registry / "domains" / domain
        folder.mkdir(parents=True)
        (folder / "domain.yaml").write_text(yaml.safe_dump(record, sort_keys=False))
    (registry / "catalog.yaml").write_text(yaml.safe_dump(catalog))
    run(registry, "init", "-q", "-b", "main")
    run(registry, "add", "--all")
    run(registry, "commit", "-qm", "Review synthetic domain owners")
    requests = []
    for i, row in enumerate(entries):
        req, _ = propose(
            registry, row["domain"], row["name"], "container", profile=row["profile"]
        )
        run(registry, "add", "--", req.path)
        run(registry, "commit", "-qm", "Register " + req.name)
        head = run(registry, "rev-parse", "HEAD")
        _review(req, head, row["reviewTeam"], 2 * i + 1)
        created = reconcile(host, state, req, head)
        require(
            created["status"] == "provisioned"
            and created["repository_id"] == numbers[req.name],
            "Unexpected generated repository",
        )
        source = directory / req.name
        if req.profile == "http":
            (source / "server.py").write_bytes(
                (ROOT / "examples/python-http/server.py").read_bytes()
            )
        else:
            (source / "main.py").write_text(
                'import time\n\nwhile True:\n    print("Worker ready", flush=True)\n    time.sleep(60)\n'
            )
        run(source, "add", "--all")
        run(source, "commit", "-qm", "Supply synthetic application source")
        before = run(source, "rev-parse", "HEAD")
        replayed = reconcile(host, state, req, head)
        require(
            replayed == dict(created, status="unchanged")
            and run(source, "rev-parse", "HEAD") == before
            and not run(source, "status", "--porcelain"),
            "Replay changed the workload",
        )
        requests.append(req)

    pin = run(registry, "rev-parse", "HEAD")
    bindings = [
        resolve(
            registry,
            pin,
            state,
            req.domain,
            req.name,
            organization=organization,
            owner_id=owner_id,
            observed=host.observed(req),
        )
        for req in requests
    ]
    return {
        "gitOwner": organization,
        "revision": pin,
        "domains": list(domains.values()),
        "bindings": bindings,
    }

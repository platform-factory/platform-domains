"""Resolve a registered workload from a protected Git pin, ledger and host observation."""

import re
import sqlite3
import subprocess
from contextlib import closing
from pathlib import Path

from .model import PATH, Rejected, parse, require, slug, validate


def _revision(value):
    require(
        isinstance(value, str) and re.fullmatch("[a-f0-9]{40}", value),
        "Expected immutable registration revision",
    )
    return value


def _git(root, *args):
    try:
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", str(root), *args],
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
        raise Rejected("Registration history unavailable or inconsistent") from None


def _read(root, pin, path):
    entry = _git(root, "ls-tree", pin, "--", path)
    require(entry.startswith(b"100644 blob "), "Missing or unsafe registration record")
    reference = pin + ":" + path
    require(
        int(_git(root, "cat-file", "-s", reference)) <= 16384, "Registration too large"
    )
    return parse(_git(root, "cat-file", "blob", reference))


def _binding(ledger, organization, owner_id, name, path):
    ledger = Path(ledger)
    require(
        ledger.is_file() and not ledger.is_symlink(), "Missing worker binding ledger"
    )
    try:
        with closing(
            sqlite3.connect(ledger.resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("BEGIN")
            require(
                db.execute("SELECT org,org_id FROM worker_identity").fetchall()
                == [(organization, owner_id)],
                "Foreign worker identity",
            )
            rows = db.execute(
                "SELECT request_path,revision,owner_id,repo_id,ready FROM bindings WHERE target=?",
                (f"{owner_id}/{name}",),
            ).fetchall()
            require(len(rows) == 1, "Missing repository binding")
            registered, revision, owner, repo, ready = rows[0]
            require(
                registered == path
                and owner == owner_id
                and ready == 1
                and type(repo) is int
                and repo > 0,
                "Invalid repository binding",
            )
            require(
                db.execute(
                    "SELECT count(*) FROM bindings WHERE request_path=? OR repo_id=?",
                    (path, repo),
                ).fetchone()
                == (1,),
                "Conflicting repository binding",
            )
            return _revision(revision), repo
    except sqlite3.Error:
        raise Rejected("Invalid worker ledger") from None


def resolve(root, pin, ledger, domain, name, *, organization, owner_id, observed):
    """All inputs except domain and name come from the independent registry reader.

    The pin is selected by the consumer. 'observed' is the current repository GET
    response for the expected org/name. Do not pass a proposed change as either.
    """
    _revision(pin)
    slug(organization)
    require(type(owner_id) is int and owner_id > 0, "Invalid organization ID")
    path = f"domains/{slug(domain)}/workloads/{slug(name)}.yaml"
    revision, repo = _binding(ledger, organization, owner_id, name, path)
    require(
        isinstance(observed, dict)
        and observed.get("archived") is False
        and observed.get("private") is True
        and observed.get("default_branch") == "main"
        and observed.get("name") == name
        and type(observed.get("id")) is int
        and observed["id"] == repo
        and isinstance(observed.get("owner"), dict)
        and observed["owner"].get("login") == organization
        and type(observed["owner"].get("id")) is int
        and observed["owner"]["id"] == owner_id,
        "Repository missing, renamed, transferred or replaced",
    )
    _git(root, "merge-base", "--is-ancestor", revision, pin)
    files = _git(root, "ls-tree", "-rz", "--name-only", pin, "--", "domains").decode()
    matches = [
        item
        for item in files.split("\0")
        if PATH.fullmatch(item) and item.endswith("/" + name + ".yaml")
    ]
    require(matches == [path], "Missing or ambiguous workload registration")
    domain_path = f"domains/{domain}/domain.yaml"
    account = _read(root, pin, domain_path)
    request = _read(root, pin, path)
    current = validate(path, request, account, _read(root, pin, "catalog.yaml"))
    if revision != pin:
        previous = _read(root, revision, domain_path)
        original = _read(root, revision, path)
        approved = validate(
            path, original, previous, _read(root, revision, "catalog.yaml")
        )
        require(
            original == request
            and previous["ownerGroup"] == account["ownerGroup"]
            and approved.team == current.team,
            "Registration or owner changed, rebind explicitly",
        )
    return {
        "domain": domain,
        "name": name,
        "profile": current.profile,
        "repository": f"{organization}/{name}",
        "repositoryId": str(repo),
        "ownerGroup": account["ownerGroup"],
        "reviewTeam": current.team,
        "environments": account["environments"],
        "registryRevision": pin,
        "registrationRevision": revision,
    }

"""Approval policy and durable binding. Providers own every external write."""

import re
import sqlite3
import subprocess
from datetime import datetime
from pathlib import Path

from .model import require, scaffold


def _timestamp(value):
    require(isinstance(value, str), "Missing review time")
    moment = datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ")
    require(moment.isoformat() + "Z" == value, "Noncanonical review time")
    return moment


def approve(pr, reviews, request, member):
    require(
        pr["merged"] is True and pr["base"]["ref"] == "main"
        and re.fullmatch("[a-f0-9]{40}", pr["head"]["sha"]),
        "Expected a merged request into main with an exact head",
    )
    author = pr["user"]["id"]
    require(type(author) is int and author > 0, "Unknown request author")
    merged = _timestamp(pr["merged_at"])
    latest = {}
    for review in reviews:  # GitHub returns reviews in chronological order.
        if review["state"] in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            identity = review["user"]["id"]
            require(type(identity) is int and identity > 0, "Unknown reviewer")
            latest[identity] = review
    for user_id, review in latest.items():
        user = review["user"]
        if (
            user_id != author
            and user["type"] == "User"
            and review["state"] == "APPROVED"
            and review["commit_id"] == pr["head"]["sha"]
            and _timestamp(review["submitted_at"]) <= merged
            and member(request.team, user["login"]) is True
        ):
            return user["login"]
    raise ValueError(f"Missing independent approval by {request.team} on the final revision")


def reconcile(provider, state, req, revision):
    """Reserve before creating. Fail closed on an unknown creation outcome."""
    db = sqlite3.connect(state, timeout=10, isolation_level=None)
    try:
        db.execute("""CREATE TABLE IF NOT EXISTS bindings (
            target TEXT PRIMARY KEY, request_path TEXT NOT NULL, revision TEXT NOT NULL,
            owner_id INTEGER NOT NULL, repo_id INTEGER, ready INTEGER DEFAULT 0)""")
        target = f"{provider.owner_id}/{req.name}"
        key = (req.path, revision, provider.owner_id)
        db.execute("BEGIN IMMEDIATE")
        entry = db.execute(
            """SELECT request_path,revision,owner_id,repo_id,ready
                            FROM bindings WHERE target=?""",
            (target,),
        ).fetchone()
        if entry is None:
            require(
                provider.lookup(req) is None,
                "Name occupied. Refusing to adopt an existing repository.",
            )
            provider.preflight(req)
            db.execute("INSERT INTO bindings VALUES(?,?,?,?,NULL,0)", (target, *key))
            db.commit()
            repo_id = provider.create(req)
            require(type(repo_id) is int and repo_id > 0, "Invalid repository ID")
            db.execute("UPDATE bindings SET repo_id=? WHERE target=?", (repo_id, target))
        else:
            require(entry[:3] == key, "Registration conflicts with its recorded owner or revision")
            repo_id = entry[3]
            require(
                repo_id is not None,
                "Unconfirmed creation. Inspect the audit record before retrying.",
            )
            db.commit()
        db.execute("BEGIN IMMEDIATE")
        require(
            provider.lookup(req) == repo_id,
            "Bound repository missing or replaced. Refusing to write.",
        )
        ready = db.execute("SELECT ready FROM bindings WHERE target=?", (target,)).fetchone()[0]
        if not ready:
            provider.configure(req, repo_id)
            require(provider.lookup(req) == repo_id, "Repository identity changed during setup")
            db.execute("UPDATE bindings SET ready=1 WHERE target=?", (target,))
        db.commit()
        return {
            "status": "unchanged" if ready else "provisioned",
            "binding": req.path,
            "owner_id": provider.owner_id,
            "repository_id": repo_id,
            "revision": revision,
        }
    finally:
        db.close()


class Local:
    """Disposable offline host. No code path from this provider to GitHub."""

    owner_id = 1

    def __init__(self, directory, *, organization="platform-factory", git_env=None):
        self.directory = Path(directory)
        self.organization = organization
        self.git_env = git_env

    def lookup(self, req):
        path = self.directory / req.name
        if not path.exists() and not path.is_symlink():
            return None
        identity = path / ".git" / "demo-id"
        require(
            not path.is_symlink() and identity.is_file(),
            "Name occupied by an unknown local directory",
        )
        return int(identity.read_text())

    def preflight(self, req):
        scaffold(req, organization=self.organization)

    def create(self, req):
        import secrets

        path = self.directory / req.name
        path.mkdir()
        git(path, "init", "-q", "-b", "main", env=self.git_env)
        repo_id = secrets.randbelow(2**52) + 1
        (path / ".git" / "demo-id").write_text(str(repo_id))
        return repo_id

    def configure(self, req, repo_id):
        root = self.directory / req.name
        for name, body in scaffold(req, organization=self.organization).items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            if path.exists():
                require(path.read_text() == body, "Starter changed during setup")
            else:
                path.write_text(body)
        git(root, "add", "--all", env=self.git_env)
        git(root, "commit", "-qm", "Initialise approved workload", env=self.git_env)


def git(path, *args, env=None):
    return subprocess.check_output(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.name=Local Trial",
            "-c",
            "user.email=trial@example.invalid",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        text=True,
        env=env,
    ).strip()

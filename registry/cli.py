"""Developer CLI and isolated demonstration. Worker credentials are never needed here."""

import argparse
import base64
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile

import yaml

from .model import ROOT, inventory, propose, require, slug
from .provision import Local, approve, git, reconcile


def submit(org, req, body):
    """Explicitly open a PR as the developer, never as the provisioner."""
    repo = f"{slug(org)}/platform-domains"
    branch = f"register/{req.domain}/{req.name}"

    def gh(*args):
        return subprocess.check_output(["gh", *args], text=True).strip()

    require(gh("api", "user", "--jq", ".login"), "Sign in to GitHub first")
    sha = gh("api", f"repos/{repo}/git/ref/heads/main", "--jq", ".object.sha")
    # gh api passes the document as data, without staging any local worktree files.
    encoded = base64.b64encode(body.encode()).decode()
    gh(
        "api",
        f"repos/{repo}/git/refs",
        "--method",
        "POST",
        "-f",
        "ref=refs/heads/" + branch,
        "-f",
        "sha=" + sha,
    )
    title = f"Register {req.name} in {req.domain}"
    gh(
        "api",
        f"repos/{repo}/contents/{req.path}",
        "--method",
        "PUT",
        "-f",
        "message=" + title,
        "-f",
        "branch=" + branch,
        "-f",
        "content=" + encoded,
    )
    return gh(
        "pr",
        "create",
        "--repo",
        repo,
        "--head",
        branch,
        "--base",
        "main",
        "--title",
        title,
        "--body",
        f"Request a {req.template} workload for {req.domain}.",
        "--reviewer",
        f"{org}/{req.team}",
    )


def demo(output=None):
    directory = Path(output).resolve() if output else Path(tempfile.mkdtemp(prefix="pf-trial-"))
    if output:
        directory.mkdir(parents=True, exist_ok=False)
    base = directory / "platform-domains"
    (base / "domains/orders").mkdir(parents=True)
    for path in ("catalog.yaml", "domains/orders/domain.yaml"):
        shutil.copyfile(ROOT / path, base / path)
    git(base, "init", "-q", "-b", "main")
    git(base, "add", "--all")
    git(base, "commit", "-qm", "Register example Orders domain")
    git(base, "switch", "-qc", "register/hello-world")
    req, _ = propose(base, "orders", "hello-world", "dotnet-webapi")
    git(base, "add", "--", req.path)
    git(base, "commit", "-qm", "Request hello-world in Orders")
    host = Local(directory)
    head = git(base, "rev-parse", "HEAD")
    # These fixtures exist only here. The GitHub worker accepts no local review data.
    pr = {
        "base": {"ref": "main"},
        "head": {"sha": head},
        "user": {"id": 1},
        "merged": True,
        "merged_at": "2026-12-13T12:00:00Z",
    }
    review = {
        "user": {"id": 2, "type": "User", "login": "demo-reviewer"},
        "state": "APPROVED",
        "commit_id": head,
        "submitted_at": "2026-12-13T11:59:00Z",
    }

    def member(team, user):
        return (team, user) == ("orders-engineering", "demo-reviewer")

    try:
        approve(pr, [], req, member)
    except ValueError:
        require(host.lookup(req) is None, "Unexpected provisioning before approval")
    else:
        raise RuntimeError("Missing review did not block")
    git(base, "switch", "-q", "main")
    git(base, "merge", "-q", "--no-ff", "-m", "Simulate approved merge", head)
    reviewer = approve(pr, [review], req, member)
    state = directory / "demo.sqlite"
    revision = git(base, "rev-parse", "HEAD")
    result = reconcile(host, state, req, revision)
    repeat = reconcile(host, state, req, revision)
    return dict(
        mode="local simulation",
        directory=str(directory),
        unapproved="blocked",
        reviewer=reviewer,
        initial=result,
        replay=repeat["status"],
        repository=str(directory / req.name),
    )


def check_change(root, base):
    require(
        len(base) == 40 and all(c in "0123456789abcdef" for c in base), "Expected Git commit SHA"
    )
    changes = git(root, "diff", "--no-renames", "--name-status", base, "HEAD", "--").splitlines()
    registrations = [row for row in changes if "/workloads/" in row and "domains/" in row]
    if registrations:
        require(
            len(changes) == 1 and registrations[0].startswith("A\tdomains/"),
            "Submit one new workload per PR. Updates and retirement need separate review.",
        )


def parser():
    cli = argparse.ArgumentParser(prog="pf", description="Register a workload with its domain")
    commands = cli.add_subparsers(dest="command", required=True)
    check = commands.add_parser("validate", help="check local domain and workload declarations")
    check.add_argument("--base", help="check the committed PR diff against a base Git SHA")
    run = commands.add_parser(
        "demo", help="exercise an isolated offline registration with simulated review"
    )
    run.add_argument("--output", help="create a new directory for the trial")
    workloads = commands.add_parser("workload").add_subparsers(required=True)
    create = workloads.add_parser("create", help="write only a workload registration by default")
    create.add_argument("name")
    create.add_argument("--domain", required=True)
    create.add_argument("--template", required=True)
    mode = create.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show the request without writing")
    mode.add_argument(
        "--pr", metavar="ORGANISATION", help="publish a branch and PR using gh credentials"
    )
    return cli


def run(args):
    if args.command == "demo":
        return demo(args.output)
    if args.command == "validate":
        _, domains, names = inventory(ROOT)
        if args.base:
            check_change(ROOT, args.base)
        return dict(status="valid", domains=sorted(domains), workloads=sorted(names))
    req, body = propose(
        ROOT, args.domain, args.name, args.template, write=not (args.dry_run or args.pr)
    )
    result = dict(path=req.path, reviewer=req.team, request=yaml.safe_load(body))
    if args.pr:
        result.update(status="opened", pull_request=submit(args.pr, req, body))
    else:
        result["status"] = "preview" if args.dry_run else "written"
    return result


def main():
    args = parser().parse_args()
    try:
        print(json.dumps(run(args), indent=2))
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        yaml.YAMLError,
        sqlite3.Error,
        subprocess.CalledProcessError,
    ) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

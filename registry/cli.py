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

from .model import EXAMPLE, ROOT, check_starters, inventory, propose, require, slug
from .provision import Local, approve, git, reconcile

PROFILES = ("http", "worker", "job", "cronjob")


def submit(org, req, body):
    """Explicitly open a PR as the developer, never as the provisioner."""
    require(req.source is not None, "This starter is local only. Configure a GitHub template first.")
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
        f"Request {req.name} in {req.domain} with {req.template} ({req.profile}).",
        "--reviewer",
        f"{org}/{req.team}",
    )


def demo(output=None, *, profile=None, example=None):
    require(profile is None or example is None, "Choose a profile or a local example")
    if profile is not None:
        require(profile in PROFILES, "Unknown demo profile")
    else:
        example = example or "python"
        require(example in ("python", "dotnet"), "Unknown demo example")
    directory = Path(output).resolve() if output else Path(tempfile.mkdtemp(prefix="pf-trial-"))
    if output:
        directory.mkdir(parents=True, exist_ok=False)
    base = directory / "platform-domains"
    (base / "domains/orders").mkdir(parents=True)
    for path in ("catalog.yaml", "domains/orders/domain.yaml"):
        shutil.copyfile(EXAMPLE / path, base / path)
    git(base, "init", "-q", "-b", "main")
    git(base, "add", "--all")
    git(base, "commit", "-qm", "Register example Orders domain")
    name = f"sample-{profile}" if profile else "hello-world"
    if example == "python":
        profile = "http"
    template = "container" if profile else "dotnet-webapi"
    git(base, "switch", "-qc", f"register/{slug(name)}")
    req, _ = propose(base, "orders", name, template, profile=profile)
    git(base, "add", "--", req.path)
    git(base, "commit", "-qm", f"Request {name} in Orders")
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
    # This local contribution is outside the starter and the trusted worker.
    repo = directory / req.name
    if example == "python":
        files = ("server.py", "Dockerfile", "check.sh", "PYTHON.md")
        for filename in files:
            source = ROOT / "examples/python-http" / filename
            with (repo / filename).open("xb") as target:
                target.write(source.read_bytes())
        git(repo, "add", "--", *files)
        git(repo, "commit", "-qm", "Add the local Python HTTP example")
    repeat = reconcile(host, state, req, revision)
    report = dict(
        mode="local simulation",
        directory=str(directory),
        unapproved="blocked",
        reviewer=reviewer,
        initial=result,
        replay=repeat["status"],
        repository=str(repo),
        template=req.template,
        profile=req.profile,
    )
    if example:
        report["example"] = example
    if example == "python":
        report["http"] = json.loads(
            subprocess.check_output(
                [sys.executable, "-IB", "server.py", "--check"], cwd=repo, text=True, timeout=15
            )
        )
    return report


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
    build = commands.add_parser("validate-build", help="check a top-level workload.yaml")
    build.add_argument("file", type=Path)
    check = commands.add_parser("validate", help="check local domain and workload declarations")
    check.add_argument("--base", help="check the committed PR diff against a base Git SHA")
    run = commands.add_parser(
        "demo", help="exercise an isolated offline registration with simulated review"
    )
    run.add_argument("--output", help="create a new directory for the trial")
    trial = run.add_mutually_exclusive_group()
    trial.add_argument(
        "--example",
        choices=("python", "dotnet"),
        help="run the Python HTTP check (default) or generate the .NET starter",
    )
    trial.add_argument("--profile", choices=PROFILES, help="try a container without application code")
    workloads = commands.add_parser("workload").add_subparsers(required=True)
    create = workloads.add_parser("create", help="write only a workload registration by default")
    create.add_argument("name")
    create.add_argument("--domain", required=True)
    source = create.add_mutually_exclusive_group(required=True)
    source.add_argument("--profile", choices=PROFILES, help="select the workload execution profile")
    source.add_argument("--template", help="use a language starter, e.g. dotnet-webapi")
    mode = create.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="show the request without writing")
    mode.add_argument(
        "--pr", metavar="ORGANISATION", help="publish a branch and PR using gh credentials"
    )
    return cli


def run(args):
    if args.command == "demo":
        return demo(args.output, profile=args.profile, example=args.example)
    if args.command == "validate-build":
        from .build import validate as validate_build
        from .model import read

        return validate_build(read(args.file))
    if args.command == "validate":
        catalog, domains, names = inventory(ROOT)
        check_starters(catalog)
        if args.base:
            check_change(ROOT, args.base)
        return dict(status="valid", domains=sorted(domains), workloads=sorted(names))
    req, body = propose(
        ROOT,
        args.domain,
        args.name,
        "container" if args.profile else args.template,
        write=not (args.dry_run or args.pr),
        profile=args.profile,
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
        subprocess.SubprocessError,
    ) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

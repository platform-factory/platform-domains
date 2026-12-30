"""Check the domains and starters, and write a new service's first files."""

import argparse
import json
from pathlib import Path
import shlex
import shutil
import subprocess
import sys

import yaml

from .build import validate as validate_build
from .model import ROOT, check_starters, inventory, named, read, request, scaffold

PROFILES = ("http", "worker", "job", "cronjob")
RULESET = Path(__file__).with_name("service-ruleset.json")


def git(folder, *args):
    subprocess.run(["git", "-C", str(folder), *args], check=True)


def new(name, domain, template, profile=None, output=None):
    """Write a filled-in starter as a local Git repository. No network, no credentials."""
    service = request(ROOT, domain, name, template, profile)
    files = scaffold(service, ROOT)
    folder = Path(output or ROOT.parent / name).resolve()
    folder.mkdir(parents=True, exist_ok=False)
    try:
        for relative, body in files.items():
            target = folder / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(body, encoding="utf-8")
        starter = ROOT / "templates" / template
        for source in starter.rglob("*"):
            if source.is_file():
                target = folder / named(source.relative_to(starter).as_posix(), service)
                target.chmod(source.stat().st_mode & 0o777)
        git(folder, "init", "-q", "-b", "main")
        git(folder, "add", "--all")
        # This commit becomes public under the caller's name, so Git may not guess one.
        git(folder, "-c", "user.useConfigOnly=true", "commit", "-qm", f"Start {name}")
    except (OSError, subprocess.SubprocessError):
        # Leave nothing behind, so the same command works once the cause is fixed.
        shutil.rmtree(folder)
        raise
    return next_steps(service, folder)


def next_steps(service, folder):
    """The commands that put the new repository on GitHub and register it.

    People paste each step by itself, so each one refuses to touch a service that exists.
    """
    repository = f"{service.organization}/{service.name}"
    rulesets = f"repos/{repository}/rulesets"
    path = f"{service.domain}/{service.name}.yaml"
    # printf puts the ID in place of %s, and turns each \n into a new line.
    template = (
        'repositoryId: "%s"\\n'
        f"pathVersion: {service.path}\\n"
        "state: active\\n"
        "workloads:\\n"
        f"  {service.name}: {{profile: {service.profile}}}\\n"
    )
    return f"""Wrote {folder}

Nothing is on GitHub yet. Steps 1 and 2 need an organization owner's login.

1. Create the repository:

gh repo create {repository} --public --source {shlex.quote(str(folder))} --push

If the name is taken, stop here and choose another. The next steps are only for a repository you just created.

2. Protect its main branch, so that every change needs a pull request:

rules=$(gh api '{rulesets}?includes_parents=false' --jq length) &&
  if [ "$rules" = 0 ]; then
    gh api {rulesets} --method POST --input {shlex.quote(str(RULESET))}
  else
    echo "Stopped: {repository} already has a ruleset. Go on only if you added it." >&2; false
  fi

3. In a checkout of platform-apps, write {path} on a new branch:

git fetch origin && id=$(gh api repos/{repository} --jq .id) &&
  git switch -c {service.domain}-{service.name} origin/main &&
  if [ -e {path} ]; then
    echo "Stopped: {path} already exists. Choose another name." >&2; false
  else
    mkdir -p {service.domain} && printf '{template}' "$id" > {path}
  fi

4. Open one pull request there. Its check asks GitHub about steps 1 and 2:

git add {path} && git commit -m "Add {service.name} to {service.domain}" &&
  git push -u origin HEAD && gh pr create --fill

Nothing runs until k8s/<environment>/{service.name}/values.yaml in the new repository names a release."""


def parser():
    cli = argparse.ArgumentParser(prog="pf", description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("validate", help="check the domains, the catalogue and the starters")
    build = commands.add_parser("validate-build", help="check a top-level workload.yaml")
    build.add_argument("file", type=Path)
    create = commands.add_parser("new", help="write a filled-in starter as a local Git repository")
    create.add_argument("name", help="the service, and also its repository")
    create.add_argument("--domain", required=True)
    source = create.add_mutually_exclusive_group(required=True)
    source.add_argument(
        "--profile", choices=PROFILES, help="the container starter, for any language"
    )
    source.add_argument("--template", help="a language starter, e.g. dotnet-webapi")
    create.add_argument(
        "--output", help="the folder to create, by default beside this repository"
    )
    return cli


def run(args):
    """Return the text to print."""
    if args.command == "new":
        return new(
            args.name, args.domain, args.template or "container", args.profile, args.output
        )
    if args.command == "validate-build":
        return json.dumps(validate_build(read(args.file)), indent=2)
    catalog, domains = inventory(ROOT)
    check_starters(catalog)
    return json.dumps(dict(status="valid", domains=sorted(domains)), indent=2)


def main():
    args = parser().parse_args()
    try:
        print(run(args))
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        yaml.YAMLError,
        subprocess.SubprocessError,
    ) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1

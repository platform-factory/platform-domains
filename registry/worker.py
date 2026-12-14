"""Trusted post-merge worker. Defaults to a read-only approval check."""

import argparse
import hmac
import json
import os
from pathlib import Path
import sqlite3
import sys

import yaml

from .github import GitHub
from .model import ROOT, require
from .provision import reconcile


def delivery(org, raw, signature, secret):
    require(secret and signature, "Missing webhook credentials")
    expected = "sha256=" + hmac.digest(secret.encode(), raw, "sha256").hex()
    require(hmac.compare_digest(expected, signature), "Invalid webhook signature")
    event = json.loads(raw)
    require(event["repository"]["full_name"] == f"{org}/platform-domains", "Wrong registry")
    if event["action"] != "closed" or not event.get("pull_request", {}).get("merged"):
        return None
    return event["number"]


def process(org, number, apply, state, *, contributions=None):
    require(type(number) is int and number > 0, "Invalid pull request number")
    if apply:
        require(
            state
            and state.is_absolute()
            and not state.resolve().is_relative_to(ROOT)
            and state.parent.is_dir()
            and not state.is_symlink(),
            "Use an absolute path on persistent worker storage outside this checkout",
        )
    provider = GitHub(org)
    provider.contributions = contributions
    req, revision, reviewer = provider.approved_request(number)
    result = dict(
        status="approval-verified",
        repository=f"{org}/{req.name}",
        pr=number,
        reviewer=reviewer,
        domain=req.domain,
        profile=req.profile,
        template=req.template,
        revision=revision,
        team=req.team,
    )
    if apply:
        result.update(reconcile(provider, state, req, revision))
    return result


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--org", required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--pr", type=int, help="Check or retry one merged registration")
    mode.add_argument(
        "--delivery", action="store_true", help="Read a signed GitHub PR event from stdin"
    )
    cli.add_argument(
        "--state", type=Path, help="Worker-owned durable SQLite path, required for writes"
    )
    cli.add_argument(
        "--apply", action="store_true", help="Create a private repository and grant team access"
    )
    args = cli.parse_args()
    os.umask(0o077)
    try:
        number = args.pr
        if args.delivery:
            number = delivery(
                args.org,
                sys.stdin.buffer.read(),
                os.getenv("PF_SIGNATURE"),
                os.getenv("PF_WEBHOOK_SECRET"),
            )
        if number is None:
            print(json.dumps({"status": "ignored"}))
            return 0
        print(json.dumps(process(args.org, number, args.apply, args.state), indent=2))
        return 0
    except (ValueError, KeyError, TypeError, OSError, yaml.YAMLError, sqlite3.Error) as exc:
        print(json.dumps({"error": str(exc)}), file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

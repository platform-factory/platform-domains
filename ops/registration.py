"""Verify one merged registration or provision it on a dedicated POSIX worker."""

import argparse
import base64
import fcntl
import json
import os
import sqlite3
import stat
import subprocess
import sys
import time
from datetime import datetime
from http.client import HTTPException
from pathlib import Path

# Run with -I from a trusted, immutable installation. Never import a PR checkout.
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from registry import worker
from registry.github import GitHub
from registry.model import fields, read, slug


class Stop(Exception):
    """Fixed operator messages. Never echo host inputs or upstream responses."""


def check(ok, message):
    if not ok:
        raise Stop(message)


def private(path, directory=False):
    info = path.lstat()
    mode = stat.S_IMODE(info.st_mode)
    check(
        info.st_uid == os.geteuid()
        and (
            stat.S_ISDIR(info.st_mode) and mode == 0o700
            if directory
            else stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and mode in (0o400, 0o600)
        ),
        "Use a private worker-owned directory (0700) and regular files (0400 or 0600).",
    )
    return path


def ledger(path, cfg, initialize):
    identity = (cfg["org"], cfg["orgId"])
    if initialize:
        # Refuse to overwrite a binding history, even on a repeated setup command.
        os.close(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600))
    else:
        check(path.exists(), "Missing binding ledger. Stop and recover the original storage.")
    private(path)
    db = sqlite3.connect(path.as_uri() + "?mode=rw", uri=True)
    try:
        with db:
            if initialize:
                db.execute("CREATE TABLE worker_identity (org TEXT, org_id INTEGER)")
                db.execute("INSERT INTO worker_identity VALUES (?,?)", identity)
            check(
                db.execute("PRAGMA quick_check").fetchall() == [("ok",)]
                and db.execute("SELECT org,org_id FROM worker_identity").fetchall() == [identity],
                "Ledger verification failed. Inspect storage and ownership.",
            )
    finally:
        db.close()


def encode(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def app_jwt(app_id, key):
    now = int(time.time())
    claims = {"iat": now - 60, "exp": now + 480, "iss": str(app_id)}
    unsigned = encode(b'{"alg":"RS256","typ":"JWT"}') + "." + encode(json.dumps(claims).encode())
    signature = subprocess.run(
        ["openssl", "dgst", "-sha256", "-sign", str(key), "-passin", "pass:"],
        input=unsigned.encode("ascii"),
        capture_output=True,
        timeout=10,
        env={"PATH": os.defpath},
        check=False,
    )
    check(
        signature.returncode == 0 and signature.stdout, "App signing failed. Check the private key."
    )
    return unsigned + "." + encode(signature.stdout)


class AppClient(GitHub):
    """Reuse the worker's fixed GitHub.com origin and refusal to follow redirects."""

    def __init__(self, bearer):
        self.token = bearer


def mint(cfg, key, apply):
    app = AppClient(app_jwt(cfg["appId"], key))
    installation = app.api(f"/orgs/{cfg['org']}/installation")
    check(
        installation["id"] == cfg["installationId"]
        and installation["app_id"] == cfg["appId"]
        and installation["target_type"] == "Organization"
        and installation["account"]["id"] == cfg["orgId"]
        and installation["account"]["login"].lower() == cfg["org"]
        and installation["suspended_at"] is None,
        "Unexpected or suspended GitHub App installation.",
    )
    permissions = {"contents": "read", "members": "read", "pull_requests": "read", "checks": "read"}
    body = {"permissions": permissions}
    if apply:
        permissions.update(contents="write", administration="write")
    else:
        body["repositories"] = ["platform-domains"]
    return app.api(f"/app/installations/{cfg['installationId']}/access_tokens", "POST", body)


def run(home, pr=None, *, initialize=False, apply=False):
    check(
        not any(os.environ.get(k) for k in ("PF_APP_TOKEN", "GH_TOKEN", "GITHUB_TOKEN")),
        "Start with a clean environment. Inherited tokens are forbidden.",
    )
    check(
        home.is_absolute() and not home.resolve().is_relative_to(ROOT),
        "Use absolute persistent storage outside the checkout.",
    )
    private(home, directory=True)
    home = home.resolve()
    config = private(home / "installation.yaml")
    state = home / "bindings.sqlite"
    with config.open("rb") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        cfg = read(config)
        contributions = cfg.pop("contributions", None)
        fields(cfg, "org", "orgId", "appId", "installationId")
        slug(cfg["org"])
        for key in ("orgId", "appId", "installationId"):
            check(
                type(cfg[key]) is int and cfg[key] > 0,
                "Installation IDs must be positive integers.",
            )
        if initialize:
            check(pr is None and not apply, "Ledger setup must run alone.")
            ledger(state, cfg, True)
            return {"status": "ledger-initialized", "org": cfg["org"]}
        check(type(pr) is int and pr > 0, "Expected one positive merged PR number.")
        if apply:
            ledger(state, cfg, False)
        response = mint(cfg, private(home / "app.pem"), apply)
        token = response["token"]
        check(
            isinstance(token, str) and token and token.isprintable(), "Invalid installation token."
        )
        try:
            expiry = datetime.strptime(response["expires_at"], "%Y-%m-%dT%H:%M:%S%z")
            check(
                expiry.tzinfo and 120 < expiry.timestamp() - time.time() <= 3900,
                "Unexpected token lifetime. Check the host clock.",
            )
            os.environ["PF_APP_TOKEN"] = token
            return worker.process(cfg["org"], pr, apply, state if apply else None,
                                  contributions=contributions)
        finally:
            os.environ.pop("PF_APP_TOKEN", None)
            try:
                AppClient(token).api("/installation/token", "DELETE")
            except (OSError, ValueError, HTTPException):
                print(
                    "Token revocation unconfirmed. Inspect installation activity.", file=sys.stderr
                )


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument(
        "--home", required=True, type=Path, help="Private, persistent worker directory"
    )
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument(
        "--initialize-ledger", action="store_true", help="Local first-time setup only"
    )
    action.add_argument(
        "--pr", type=int, help="Merged registration number. Verification only by default."
    )
    parser.add_argument(
        "--apply", action="store_true", help="Allow repository creation and team access"
    )
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = run(args.home, args.pr, initialize=args.initialize_ledger, apply=args.apply)
    except Stop as exc:
        parser.exit(1, f"{exc}\n")
    except Exception as exc:  # noqa: BLE001 - sanitize all errors at the CLI boundary
        # Remote errors and parser failures may contain sensitive request or response text.
        parser.exit(
            1,
            f"Registration stopped ({type(exc).__name__}). Check the host, approval and ledger.\n",
        )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()

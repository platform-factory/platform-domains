"""Isolated operator checks. No keys, cryptographic signatures, network or real repositories."""

import base64
from contextlib import closing
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "tests")]
import registration as runner
import test_github as fixtures

NOW = 1_800_000_000
MOCK_TOKEN = "synthetic-installation-response"


class Host(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.home = Path(directory.name)
        self.key = self.home / "app.pem"
        self.config = self.home / "installation.yaml"
        self.state = self.home / "bindings.sqlite"
        self.config.write_text("org: store\norgId: 11\nappId: 22\ninstallationId: 33\n")
        self.key.write_text("not key material")
        self.key.chmod(0o400)
        self.config.chmod(0o600)
        self.install = {
            "id": 33,
            "app_id": 22,
            "target_type": "Organization",
            "account": {"id": 11, "login": "store"},
            "suspended_at": None,
        }
        self.issued = {"token": MOCK_TOKEN, "expires_at": "2027-01-15T09:00:00Z"}
        self.auth = []
        self.start(patch.dict(os.environ, {}, clear=True))
        self.start(patch.object(runner.time, "time", return_value=NOW))
        self.sign = self.start(patch.object(runner.subprocess, "run"))
        self.sign.return_value.returncode = 0
        self.sign.return_value.stdout = b"mock"
        self.fixture = fixtures.GitHubTests()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        self.fixture.prepare_template()

        def request(client, path, method="GET", data=None, missing=False):
            if isinstance(client, runner.AppClient):
                self.auth.append((method, path, data))
                if path == "/installation/token":
                    self.assertEqual(client.token, MOCK_TOKEN)
                    self.assertNotIn("PF_APP_TOKEN", os.environ)
                    return None
                self.assertEqual(len(client.token.split(".")), 3)
                if path == "/orgs/store/installation":
                    return self.install
                if path == "/app/installations/33/access_tokens":
                    return self.issued
                self.fail("Unexpected App endpoint")
            self.assertEqual(client.token, MOCK_TOKEN)
            return self.fixture.host.api(path, method, data, missing)

        self.start(patch.object(runner.GitHub, "api", request))

    def start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def test_verify_is_repository_read_only(self):
        result = runner.run(self.home, 7)
        self.assertEqual(result["status"], "approval-verified")
        self.assertEqual(result["reviewer"], "reviewer")
        self.assertEqual(result["team"], "orders-engineering")
        self.assertFalse(self.state.exists())
        self.assertFalse(self.fixture.host.writes)
        self.assertNotIn("PF_APP_TOKEN", os.environ)
        self.assertEqual(
            self.auth[1],
            (
                "POST",
                "/app/installations/33/access_tokens",
                {
                    "permissions": {"contents": "read", "members": "read", "pull_requests": "read", "checks": "read"},
                    "repositories": ["platform-domains"],
                },
            ),
        )
        self.assertEqual(self.auth[-1], ("DELETE", "/installation/token", None))
        header, claims = self.sign.call_args.kwargs["input"].split(b".")
        self.assertEqual(json.loads(base64.urlsafe_b64decode(header + b"=="))["alg"], "RS256")
        self.assertEqual(
            json.loads(base64.urlsafe_b64decode(claims + b"==")),
            {"iat": NOW - 60, "exp": NOW + 480, "iss": "22"},
        )
        self.assertNotIn(MOCK_TOKEN, json.dumps(result))

    def test_one_ledger_across_retries(self):
        runner.run(self.home, initialize=True)
        self.sign.assert_not_called()
        with self.assertRaises(FileExistsError):
            runner.run(self.home, initialize=True)
        result = runner.run(self.home, 7, apply=True)
        self.assertEqual(result["status"], "provisioned")
        self.assertEqual(self.auth[1][2]["permissions"]["administration"], "write")
        self.assertEqual(
            self.fixture.host.writes[-1][1], fixtures.TEAM + "/repos/store/hello-world"
        )
        count = len(self.fixture.host.writes)
        self.assertEqual(runner.run(self.home, 7, apply=True)["status"], "unchanged")
        self.assertEqual(len(self.fixture.host.writes), count)
        self.assertEqual(self.state.stat().st_mode & 0o777, 0o600)

    def test_backup_restores_binding_and_refuses_replaced_repository(self):
        runner.run(self.home, initialize=True)
        original = runner.run(self.home, 7, apply=True)
        writes = self.fixture.host.writes.copy()
        snapshot = self.home / "snapshot.sqlite"
        snapshot.touch(mode=0o600, exist_ok=False)
        with closing(sqlite3.connect(self.state)) as source, closing(sqlite3.connect(snapshot)) as dest:
            source.backup(dest)
            self.assertEqual(dest.execute("PRAGMA integrity_check").fetchall(), [("ok",)])

        # Simulate losing the worker volume and restoring the offline snapshot.
        self.state.unlink()
        with self.assertRaises(runner.Stop):
            runner.run(self.home, 7, apply=True)
        snapshot.rename(self.state)
        replay = runner.run(self.home, 7, apply=True)
        self.assertEqual(replay["status"], "unchanged")
        self.assertEqual(replay["repository_id"], original["repository_id"])
        self.fixture.api[fixtures.TARGET]["id"] += 1
        with self.assertRaisesRegex(ValueError, "Bound repository missing or replaced"):
            runner.run(self.home, 7, apply=True)
        self.assertEqual(self.fixture.host.writes, writes)

    def test_team_verification_fails_before_create_and_revokes(self):
        runner.run(self.home, initialize=True)
        self.fixture.api[fixtures.TEAM + "/memberships/reviewer"]["state"] = "pending"
        with self.assertRaises(ValueError):
            runner.run(self.home, 7, apply=True)
        self.assertFalse(self.fixture.host.writes)
        self.assertEqual(self.auth[-1][0], "DELETE")
        self.assertNotIn("PF_APP_TOKEN", os.environ)

    def test_inherited_tokens_fail_closed(self):
        for key in ("GH_TOKEN", "GITHUB_TOKEN", "PF_APP_TOKEN"):
            with patch.dict(os.environ, {key: "unexpected"}), self.assertRaises(runner.Stop):
                runner.run(self.home, 7)
        self.sign.assert_not_called()

    def test_missing_or_foreign_ledger_cannot_start_apply(self):
        with self.assertRaises(runner.Stop):
            runner.run(self.home, 7, apply=True)
        self.assertFalse(self.state.exists())
        runner.run(self.home, initialize=True)
        db = sqlite3.connect(self.state)
        with db:
            db.execute("UPDATE worker_identity SET org_id=42")
        db.close()
        with self.assertRaises(runner.Stop):
            runner.run(self.home, 7, apply=True)
        self.sign.assert_not_called()

    def test_private_files_and_lock(self):
        for path in (self.home, self.key, self.config):
            original = path.stat().st_mode
            path.chmod(0o755)
            with self.assertRaises(runner.Stop):
                runner.run(self.home, 7)
            path.chmod(original)
        with self.config.open("rb") as held:
            runner.fcntl.flock(held, runner.fcntl.LOCK_EX)
            with self.assertRaises(BlockingIOError):
                runner.run(self.home, 7)
        self.key.unlink()
        self.key.symlink_to(self.config)
        with self.assertRaises(runner.Stop):
            runner.run(self.home, 7)
        self.sign.assert_not_called()

    def test_wrong_installation_or_expired_token(self):
        for change in (
            {"app_id": 1},
            {"id": 2},
            {"suspended_at": "yesterday"},
            {"account": {"id": 87, "login": "store"}},
        ):
            with patch.dict(self.install, change), self.assertRaises(runner.Stop):
                runner.run(self.home, 7)
        self.assertTrue(all(method == "GET" for method, _, _ in self.auth))
        self.issued["expires_at"] = "2020-01-01T00:00:00Z"
        with self.assertRaises(runner.Stop):
            runner.run(self.home, 7)
        self.assertEqual(self.auth[-1][0], "DELETE")
        self.assertNotIn("PF_APP_TOKEN", os.environ)

    def test_remote_error_redacted(self):
        previous = os.umask(0o077)
        self.addCleanup(os.umask, previous)
        with (
            patch.object(runner.worker, "process", side_effect=ValueError(MOCK_TOKEN)),
            patch.object(sys, "argv", ["registration.py", "--home", str(self.home), "--pr", "7"]),
            patch.object(sys, "stderr", new=io.StringIO()) as stderr,
            self.assertRaises(SystemExit),
        ):
            runner.main()
        self.assertNotIn(MOCK_TOKEN, stderr.getvalue())
        self.assertEqual(self.auth[-1][0], "DELETE")


if __name__ == "__main__":
    unittest.main()

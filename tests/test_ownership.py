import sqlite3
import tempfile
import unittest
from pathlib import Path

import yaml

from registry.model import EXAMPLE, propose, scaffold
from registry.ownership import resolve
from registry.trial import ORG, git, observed, register


class Ownership(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root, self.pin, self.ledger = register(Path(directory.name))

    def binding(self, **changes):
        return resolve(
            self.root,
            self.pin,
            self.ledger,
            "returns",
            "returns-api",
            organization=ORG,
            owner_id=1,
            observed=observed("returns-api", 10002) | changes,
        )

    def test_uses_pin_not_worktree(self):
        path = self.root / "catalog.yaml"
        path.write_text(
            path.read_text().replace("returns-reviewers", "orders-reviewers")
        )
        row = self.binding()
        self.assertEqual(
            (row["reviewTeam"], row["ownerGroup"], row["repositoryId"]),
            ("returns-reviewers", "returns-engineering", "10002"),
        )
        self.assertNotIn("groupEmail", row)
        git(self.root, "commit", "-qam", "Change mapping")
        self.pin = git(self.root, "rev-parse", "HEAD")
        with self.assertRaisesRegex(ValueError, "owner changed"):
            self.binding()

    def test_renamed_missing_or_conflicting_identity(self):
        for changes in (
            {"name": "other"},
            {"archived": True},
            {"private": False},
            {"default_branch": "changed"},
            {"id": 10003},
            {"id": True},
            {"owner": {"id": 2, "login": ORG}},
        ):
            with self.subTest(change=changes), self.assertRaises(ValueError):
                self.binding(**changes)
        db = sqlite3.connect(self.ledger)
        try:
            with db:
                db.execute("UPDATE bindings SET repo_id=10002")
            with self.assertRaisesRegex(ValueError, "Conflicting"):
                self.binding()
        finally:
            db.close()
        self.ledger.unlink()
        with self.assertRaises(ValueError):
            self.binding()
        self.assertFalse(self.ledger.exists())

    def test_requires_full_pin_and_active_registration(self):
        original = self.pin
        for revision in (
            "main",
            original[:10],
            "a" * 40,
            git(self.root, "rev-parse", "HEAD^"),
        ):
            self.pin = revision
            with self.subTest(pin=self.pin), self.assertRaises(ValueError):
                self.binding()


class GeneratedRepository(unittest.TestCase):
    def test_review_paths_and_unprivileged_required_job(self):
        for template, profile in [("container", "worker"), ("dotnet-webapi", "http")]:
            request, _ = propose(
                EXAMPLE, "orders", "fixture", template, write=False, profile=profile
            )
            files = scaffold(request, organization="example")
            self.assertEqual(
                files[".github/CODEOWNERS"].splitlines(),
                ["* @example/orders-engineering", "/.github/ @example/platform"],
            )
            workflow = yaml.load(
                files[".github/workflows/ci.yaml"], Loader=yaml.BaseLoader
            )
            self.assertEqual(workflow["permissions"], {"contents": "read"})
            self.assertIn("pull_request", workflow["on"])
            self.assertNotIn("pull_request_target", workflow["on"])
            self.assertFalse(workflow["on"]["pull_request"])
            job = workflow["jobs"]["verify"]
            self.assertNotIn("permissions", job)
            self.assertNotIn("if", job)
            self.assertNotIn("environment", job)
            self.assertNotIn("secrets.", str(job))
            self.assertEqual(job["steps"][0]["with"]["persist-credentials"], "false")
            self.assertRegex(
                job["steps"][0]["uses"], r"^actions/checkout@[0-9a-f]{40}$"
            )

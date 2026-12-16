"""Local multi-team registration, identity preservation and deterministic replays."""

import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from registry.adoption import register
from registry.model import read
from registry.provision import git


class Adoption(unittest.TestCase):
    def setUp(self):
        self.entries = [
            {
                "name": name,
                "profile": profile,
                "repositoryId": number,
                "domain": domain,
                "ownerGroup": domain + "-engineering",
                "reviewTeam": domain + "-reviewers",
                "environments": ["development", "staging", "production"],
            }
            for domain, name, profile, number in (
                ("booking", "booking-api", "http", "71001"),
                ("messaging", "confirmation-worker", "worker", "71002"),
            )
        ]

    def exercise(self, root):
        return register(
            root, organization="northwind-labs", owner_id=71000, entries=self.entries
        )

    def test_private_replay_and_repeatability(self):
        snapshots, sources = [], []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                snapshot = self.exercise(root)
                snapshots.append(snapshot)
                self.assertEqual(snapshot["gitOwner"], "northwind-labs")
                self.assertEqual(
                    snapshot["revision"], git(root / "registry", "rev-parse", "HEAD")
                )
                self.assertEqual(
                    [d["name"] for d in snapshot["domains"]], ["booking", "messaging"]
                )
                with closing(sqlite3.connect(root / "bindings.sqlite")) as db:
                    self.assertEqual(
                        db.execute(
                            "SELECT owner_id, repo_id, ready FROM bindings ORDER BY repo_id"
                        ).fetchall(),
                        [(71000, 71001, 1), (71000, 71002, 1)],
                    )
                for binding, entry in zip(
                    snapshot["bindings"], self.entries, strict=True
                ):
                    self.assertEqual({k: binding[k] for k in entry}, entry)
                    self.assertEqual(binding["registryRevision"], snapshot["revision"])
                    self.assertEqual(
                        binding["repository"], "northwind-labs/" + entry["name"]
                    )
                    repo = root / entry["name"]
                    sources.append(git(repo, "rev-parse", "HEAD"))
                    self.assertEqual(git(repo, "rev-list", "--count", "HEAD"), "2")
                    self.assertEqual(git(repo, "remote"), "")
                    self.assertEqual(
                        (repo / ".github/CODEOWNERS").read_text().splitlines(),
                        [
                            "* @northwind-labs/" + entry["reviewTeam"],
                            "/.github/ @northwind-labs/platform",
                        ],
                    )
                    self.assertEqual(
                        read(repo / "workload.yaml")["runtime"], entry["profile"]
                    )
                    path = "server.py" if entry["profile"] == "http" else "main.py"
                    self.assertEqual(
                        git(repo, "show", "HEAD:" + path),
                        (repo / path).read_text().strip(),
                    )
        self.assertEqual(snapshots[0], snapshots[1])
        self.assertEqual(sources[:2], sources[2:])

    def test_rejects_duplicate_or_ambiguous_entries(self):
        first, second = self.entries
        for change in (
            {"repositoryId": first["repositoryId"]},
            {"ownerGroup": first["ownerGroup"]},
            {"name": first["name"]},
            {"domain": first["domain"]},
            {"domain": "../escape"},
            {"environments": ["unregistered"]},
        ):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                self.entries = [first, second | change]
                with self.assertRaises(ValueError):
                    self.exercise(Path(tmp))
                self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_never_writes_to_existing_workspaces(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "existing").touch()
            with self.assertRaisesRegex(ValueError, "empty trial directory"):
                self.exercise(root)
            self.assertEqual(list(root.iterdir()), [root / "existing"])

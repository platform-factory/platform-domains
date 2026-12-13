"""Exercise the registration adapter with a closed set of in-memory GitHub responses."""

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from registry.github import GitHub, blob_id, hashes
from registry.model import ROOT, document, read, scaffold, validate
from registry.provision import reconcile


REG = "/repos/store/platform-domains"
PR = REG + "/pulls/7"
TARGET = "/repos/store/hello-world"
TEAM = "/orgs/store/teams/orders-engineering"
TEMPLATE = "/repos/store/template-dotnet-webapi"
DOMAIN = "domains/orders/domain.yaml"
PARENT, HEAD, MERGE, CURRENT = (c * 40 for c in "abcd")


def tree(blobs):
    return {
        "truncated": False,
        "tree": [
            {"path": name, "sha": digest, "type": "blob", "mode": "100644"}
            for name, digest in blobs.items()
        ],
    }


class FakeGitHub(GitHub):
    def __init__(self):
        self.responses = {"/orgs/store": {"id": 11}}
        self.writes = []
        with patch.dict(os.environ, {"PF_APP_TOKEN": "test"}):
            super().__init__("store")

    def api(self, path, method="GET", data=None, missing=False):
        if method != "GET":
            self.writes.append((method, path, data))
        if path == TEMPLATE + "/generate":
            self.responses[TARGET] = dict(
                id=42,
                owner={"id": 11},
                name="hello-world",
                private=True,
                archived=False,
                default_branch="main",
            )
            return self.responses[TARGET]
        if path == TARGET + "/git/trees":
            self.changes = {x["path"]: blob_id(x["content"]) for x in data["tree"]}
            return {"sha": "new-tree"}
        if path == TARGET + "/git/refs/heads/main":
            self.responses[TARGET + "/git/trees/main?recursive=1"] = tree(
                self.initial | self.changes
            )
            return {}
        return self.responses[path]


class GitHubTests(unittest.TestCase):
    def setUp(self):
        self.host = FakeGitHub()
        self.api = self.host.responses
        catalog = read(ROOT / "catalog.yaml")
        path = "domains/orders/workloads/hello-world.yaml"
        obj = document("orders", "hello-world", "dotnet-webapi", catalog)
        self.req = validate(path, obj, read(ROOT / DOMAIN), catalog)
        body = yaml.safe_dump(obj)
        inputs = {p: (ROOT / p).read_text() for p in [DOMAIN, "catalog.yaml"]}
        before = hashes(inputs)
        before.update(
            {
                f"templates/{self.req.template}/{name}": sha
                for name, sha in hashes(scaffold(self.req, render=False)).items()
            }
        )
        self.after = dict(before, **{path: blob_id(body)})
        for name, contents in dict(inputs, **{path: body}).items():
            self.api[REG + "/git/blobs/" + self.after[name]] = {
                "encoding": "base64",
                "size": len(contents.encode()),
                "content": base64.b64encode(contents.encode()).decode(),
            }
        added = dict(filename=path, sha=blob_id(body), status="added")
        self.review = dict(
            state="APPROVED",
            commit_id=HEAD,
            submitted_at="2026-12-12T10:00:00Z",
            user=dict(id=22, type="User", login="reviewer"),
        )
        self.api.update(
            {
                PR: dict(
                    merged=True,
                    merge_commit_sha=MERGE,
                    changed_files=1,
                    user={"id": 21},
                    merged_at="2026-12-12T11:00:00Z",
                    head={"sha": HEAD},
                    base={"ref": "main", "repo": {"owner": {"id": 11}}},
                ),
                PR + "/files": [added],
                PR + "/reviews?per_page=100&page=1": [self.review],
                TEAM + "/memberships/reviewer": {"state": "active"},
                REG + "/branches/main": {"protected": True, "commit": {"sha": CURRENT}},
                REG + "/commits/" + MERGE: {"parents": [{"sha": PARENT}], "files": [added.copy()]},
                REG + f"/compare/{MERGE}...{CURRENT}?per_page=1": {"status": "ahead"},
                REG + f"/git/trees/{PARENT}?recursive=1": tree(before),
                REG + f"/git/trees/{HEAD}?recursive=1": tree(self.after),
                REG + f"/git/trees/{CURRENT}?recursive=1": tree(self.after),
            }
        )

    def prepare_template(self):
        self.host.initial = hashes(scaffold(self.req, render=False))
        self.api.update(
            {
                TEMPLATE: dict(is_template=True, owner={"id": 11}, default_branch="main"),
                TEMPLATE + "/git/trees/main?recursive=1": tree(self.host.initial),
                TEAM: {"id": 33},
                TARGET: None,
                TARGET + "/git/ref/heads/main": {"object": {"sha": "initial"}},
                TARGET + "/git/trees/initial?recursive=1": tree(self.host.initial),
                TARGET + "/git/commits/initial": {"tree": {"sha": "original"}},
                TARGET + "/git/commits": {"sha": "prepared"},
                TARGET + "/branches/main/protection": {},
                TEAM + "/repos/store/hello-world": None,
            }
        )

    def test_git_encoding(self):
        self.assertEqual(blob_id("hello\n"), "ce013625030ba8dba906f756967f9e9ca394464a")

    def test_private_generation_protection_then_team_grant_and_replay(self):
        self.prepare_template()
        req, revision, reviewer = self.host.approved_request(7)
        self.assertEqual((req, revision, reviewer), (self.req, MERGE, "reviewer"))
        self.assertFalse(self.host.writes)
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "bindings.db"
            result = reconcile(self.host, state, req, revision)
            self.assertEqual(result["repository_id"], 42)
            writes = self.host.writes.copy()
            self.assertEqual(
                writes[0],
                (
                    "POST",
                    TEMPLATE + "/generate",
                    {"owner": "store", "name": "hello-world", "private": True},
                ),
            )
            self.assertEqual(writes[-2][:2], ("PUT", TARGET + "/branches/main/protection"))
            self.assertTrue(writes[-2][2]["required_pull_request_reviews"]["dismiss_stale_reviews"])
            self.assertEqual(
                writes[-1], ("PUT", TEAM + "/repos/store/hello-world", {"permission": "push"})
            )
            self.assertEqual(reconcile(self.host, state, req, revision)["status"], "unchanged")
            self.api[TARGET]["id"] = 43
            with self.assertRaises(ValueError):
                reconcile(self.host, state, req, revision)
            self.assertEqual(self.host.writes, writes)

    def assert_refused(self):
        with self.assertRaises(ValueError):
            self.host.approved_request(7)
        self.assertFalse(self.host.writes)

    def test_only_approved_merges_on_protected_main(self):
        for route, key, value in [
            (PR, "merged", False),
            (PR, "changed_files", 2),
            (REG + "/branches/main", "protected", False),
            (TEAM + "/memberships/reviewer", "state", "pending"),
            (REG + f"/compare/{MERGE}...{CURRENT}?per_page=1", "status", "diverged"),
        ]:
            with self.subTest(route=route, key=key), patch.dict(self.api[route], {key: value}):
                self.assert_refused()

    def test_rejects_changed_authority_duplicate_or_replaced_declaration(self):
        variants = [
            {DOMAIN: "replacement"},
            {"catalog.yaml": "replacement"},
            {self.req.path: "replacement"},
            {"domains/other/workloads/hello-world.yaml": "copy"},
        ]
        route = REG + f"/git/trees/{CURRENT}?recursive=1"
        for variant in variants:
            with (
                self.subTest(variant=variant),
                patch.dict(self.api, {route: tree(self.after | variant)}),
            ):
                self.assert_refused()

    def test_merge_blob_must_match_reviewed_blob(self):
        self.api[REG + "/commits/" + MERGE]["files"][0]["sha"] = "replacement"
        self.assert_refused()

    def test_approval_cannot_be_reused_for_a_new_template(self):
        path = f"templates/{self.req.template}/k8s/base/deployment.yaml"
        for revision in (HEAD, PARENT, CURRENT):
            route = REG + f"/git/trees/{revision}?recursive=1"
            files = self.api[route]["tree"]
            deployment = next(item for item in files if item["path"] == path)
            with self.subTest(revision=revision), patch.dict(deployment, sha="old-template"):
                self.assert_refused()

    def test_second_page_dismissal_supersedes_approval(self):
        self.api[PR + "/reviews?per_page=100&page=1"] += [{"state": "COMMENTED"}] * 99
        self.api[PR + "/reviews?per_page=100&page=2"] = [dict(self.review, state="DISMISSED")]
        self.assert_refused()

    def test_changed_template_stops_before_creation(self):
        self.prepare_template()
        self.api[TEMPLATE + "/git/trees/main?recursive=1"]["tree"][0]["sha"] = "drift"
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            reconcile(self.host, Path(tmp) / "bindings.db", self.req, MERGE)
        self.assertFalse(self.host.writes)

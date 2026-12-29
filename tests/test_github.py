"""Exercise the registration adapter with a closed set of in-memory GitHub responses."""

import base64
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from registry.github import GitHub, blob_id, hashes
from registry.model import EXAMPLE, ROOT, document, read, scaffold, validate
from registry.protection import verify_rules
from registry.provision import reconcile

REG = "/repos/store/platform-domains"
PR = REG + "/pulls/7"
TARGET = "/repos/store/hello-world"
TEAM = "/orgs/store/teams/orders-engineering"
DOMAIN = "domains/orders/domain.yaml"
PARENT, HEAD, MERGE, CURRENT = (c * 40 for c in "abcd")


def passed(name, head):
    return {"total_count": 1, "check_runs": [dict(name=name, head_sha=head,
            app={"id": 15368}, status="completed", conclusion="success")]}


def rules():
    return {
        "enforce_admins": {"enabled": True},
        "required_status_checks": {"strict": True,
                                   "checks": [{"context": "verify", "app_id": 15368}]},
        "required_pull_request_reviews": {"dismiss_stale_reviews": True,
            "require_code_owner_reviews": True, "require_last_push_approval": True,
            "required_approving_review_count": 1},
        "allow_deletions": {"enabled": False},
        "allow_force_pushes": {"enabled": False},
    }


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
        if path == TARGET + "/branches/main/protection":
            if method == "PUT":
                self.protected = True
            if not getattr(self, "protected", False):
                return None
        if method == "POST" and path == self.template + "/generate":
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
            self.responses[TARGET + "/git/ref/heads/main"]["object"]["sha"] = data["sha"]
            return {}
        return self.responses[path]


class GitHubTests(unittest.TestCase):
    template = "dotnet-webapi"
    profile = None

    def setUp(self):
        self.host = FakeGitHub()
        self.api = self.host.responses
        catalog = read(EXAMPLE / "catalog.yaml")
        if self.template == "container":
            # Simulate an installation with an enabled, reviewed template.
            catalog["templates"]["container"]["repository"] = "template-container"
        local = patch("registry.github.read", return_value=catalog)
        local.start()
        self.addCleanup(local.stop)
        path = "domains/orders/workloads/hello-world.yaml"
        obj = document("orders", "hello-world", self.template, catalog, self.profile)
        self.req = validate(path, obj, read(EXAMPLE / DOMAIN), catalog)
        self.host.template = f"/repos/store/{self.req.source}"
        body = yaml.safe_dump(obj)
        inputs = {
            p: ((ROOT if p.startswith(".github/") else EXAMPLE) / p).read_text()
            for p in [DOMAIN, "catalog.yaml", ".github/CODEOWNERS", ".github/workflows/validate.yml"]
        }
        if self.template == "container":
            inputs["catalog.yaml"] = yaml.safe_dump(catalog)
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
                REG + f"/commits/{HEAD}/check-runs?check_name=registry&filter=latest":
                    passed("registry", HEAD),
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
                self.host.template: dict(is_template=True, owner={"id": 11}, default_branch="main"),
                self.host.template + "/git/trees/main?recursive=1": tree(self.host.initial),
                TEAM: {"id": 33},
                TARGET: None,
                TARGET + "/git/ref/heads/main": {"object": {"sha": "initial"}},
                TARGET + "/git/trees/initial?recursive=1": tree(self.host.initial),
                TARGET + "/git/commits/initial": {"tree": {"sha": "original"}},
                TARGET + "/git/commits": {"sha": "prepared"},
                TARGET + "/branches/main/protection": rules(),
                TARGET + "/commits/prepared/check-runs?check_name=verify&filter=latest":
                    passed("verify", "prepared"),
                TEAM + "/repos/store/hello-world": None,
            }
        )

    def test_missing_forged_failed_or_stale_registry_check(self):
        route = REG + f"/commits/{HEAD}/check-runs?check_name=registry&filter=latest"
        for change in ({"app": {"id": 1}}, {"head_sha": PARENT}, {"conclusion": "failure"}):
            with self.subTest(change=change), patch.dict(self.api[route]["check_runs"][0], change):
                self.assert_refused()
        self.api[route] = {"total_count": 0, "check_runs": []}
        self.assert_refused()

    def test_no_grant_until_verified(self):
        self.prepare_template()
        self.api[TARGET + "/branches/main/protection"]["required_status_checks"]["checks"] = []
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ValueError, "branch protection"):
                reconcile(self.host, Path(tmp) / "state", self.req, MERGE)
        self.assertFalse(any("/teams/" in path for _, path, _ in self.host.writes))

    def test_conflicting_check_issuers_or_ambiguous_approvals_stop_access(self):
        protection = rules()
        reviews = protection["required_pull_request_reviews"]
        for changes in (
            {"required_approving_review_count": True},
            {"bypass_pull_request_allowances": {"users": ["example"]}},
            {"bypass_pull_request_allowances": {"teams": None}},
        ):
            with self.subTest(change=changes), patch.dict(reviews, changes):
                with self.assertRaisesRegex(ValueError, "branch protection"):
                    verify_rules(protection)
        protection["required_status_checks"]["checks"].append({"context": "verify", "app_id": 99})
        with self.assertRaisesRegex(ValueError, "branch protection"):
            verify_rules(protection)

    def test_success_is_rechecked_before_granting_owner_write(self):
        self.prepare_template()
        self.host.contributions = {"memberTeam": "everyone", "restrictedRepositories": []}
        public_team = "/orgs/store/teams/everyone"
        self.api[public_team] = {"id": 123}
        self.api[public_team + "/repos/store/hello-world"] = {}
        route = TARGET + "/commits/prepared/check-runs?check_name=verify&filter=latest"
        original = self.host.api

        def serve(path, *args, **kwargs):
            result = original(path, *args, **kwargs)
            if path == route:
                self.api[route] = {"total_count": 0, "check_runs": []}
            return result

        with tempfile.TemporaryDirectory() as tmp, patch.object(self.host, "api", serve):
            with self.assertRaisesRegex(ValueError, "successful trusted check"):
                reconcile(self.host, Path(tmp) / "state", self.req, MERGE)
        grants = [data for _, path, data in self.host.writes if "/teams/" in path]
        self.assertEqual(grants, [{"permission": "pull"}])

    def test_never_replace_existing_operator_rules(self):
        self.prepare_template()
        self.host.protected = True
        self.api[TARGET + "/branches/main/protection"]["required_status_checks"]["checks"] = []
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "branch protection"):
            reconcile(self.host, Path(tmp) / "state", self.req, MERGE)
        self.assertFalse(any("/protection" in path for _, path, _ in self.host.writes))

    def test_unrelated_member_can_propose_without_push_or_cloud_permissions(self):
        self.prepare_template()
        self.host.contributions = {"memberTeam": "everyone", "restrictedRepositories": []}
        public_team = "/orgs/store/teams/everyone"
        self.api[public_team] = {"id": 123}
        self.api[public_team + "/repos/store/hello-world"] = {}
        with tempfile.TemporaryDirectory() as tmp:
            reconcile(self.host, Path(tmp) / "state", self.req, MERGE)
        grant = self.host.writes[-2]
        self.assertEqual(grant, ("PUT", public_team + "/repos/store/hello-world",
                                 {"permission": "pull"}))
        self.assertEqual(self.host.writes[-1][2], {"permission": "push"})
        self.assertEqual(self.host.changes[".github/CODEOWNERS"],
                         blob_id("* @store/orders-engineering\n/.github/ @store/platform\n"))
        self.api[TEAM + "/memberships/reviewer"] = None
        with self.assertRaisesRegex(ValueError, "independent approval"):
            self.host.approved_request(7)

    def test_restricted_repository_is_never_shared(self):
        self.prepare_template()
        self.host.contributions = {"memberTeam": "everyone",
                                   "restrictedRepositories": ["hello-world"]}
        with tempfile.TemporaryDirectory() as tmp:
            reconcile(self.host, Path(tmp) / "state", self.req, MERGE)
        self.assertFalse(any("/everyone/" in path for _, path, _ in self.host.writes))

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
                    self.host.template + "/generate",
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

    def test_drift_in_reviewed_head_and_control_paths_stops_registration(self):
        route = REG + f"/git/trees/{HEAD}?recursive=1"
        for path in (DOMAIN, "catalog.yaml", self.req.path):
            with self.subTest(path=path), patch.dict(self.api, {route: tree(self.after | {path: "different"})}):
                self.assert_refused()
        for revision in (HEAD, PARENT, CURRENT):
            route = REG + f"/git/trees/{revision}?recursive=1"
            for path in (".github/CODEOWNERS", ".github/workflows/validate.yml", ".github/workflows/extra.yml"):
                previous = {item["path"]: item["sha"] for item in self.api[route]["tree"]}
                with self.subTest(path=path), patch.dict(self.api, {route: tree(previous | {path: "different"})}):
                    self.assert_refused()

    def test_approval_cannot_be_reused_for_a_new_template(self):
        path = f"templates/{self.req.template}/workload.yaml"
        for revision in (HEAD, PARENT, CURRENT):
            route = REG + f"/git/trees/{revision}?recursive=1"
            files = self.api[route]["tree"]
            entry = next(item for item in files if item["path"] == path)
            with self.subTest(revision=revision), patch.dict(entry, sha="old-template"):
                self.assert_refused()

    def test_second_page_dismissal_supersedes_approval(self):
        self.api[PR + "/reviews?per_page=100&page=1"] += [{"state": "COMMENTED"}] * 99
        self.api[PR + "/reviews?per_page=100&page=2"] = [dict(self.review, state="DISMISSED")]
        self.assert_refused()

    def test_changed_template_stops_before_creation(self):
        self.prepare_template()
        self.api[self.host.template + "/git/trees/main?recursive=1"]["tree"][0]["sha"] = "drift"
        with tempfile.TemporaryDirectory() as tmp, self.assertRaises(ValueError):
            reconcile(self.host, Path(tmp) / "bindings.db", self.req, MERGE)
        self.assertFalse(self.host.writes)


class ContainerGitHubTests(GitHubTests):
    """Run the same review, template integrity and replay checks for a non-HTTP profile."""

    template = "container"
    profile = "worker"

    def test_generated_identity_uses_the_reviewed_profile(self):
        self.prepare_template()
        req, rev, _ = self.host.approved_request(7)
        self.assertEqual(req.source, "template-container")
        with tempfile.TemporaryDirectory() as tmp:
            reconcile(self.host, Path(tmp) / "bindings.db", req, rev)
        self.assertEqual(self.host.writes[0][1], "/repos/store/template-container/generate")
        tree_request = self.host.writes[1][2]["tree"]
        parsed = yaml.safe_load(
            next(x["content"] for x in tree_request if x["path"] == "workload.yaml")
        )
        self.assertEqual(parsed["runtime"], "worker")

    def test_unfillable_starter_stops_before_creation(self):
        self.prepare_template()
        with patch.dict("registry.model.PROFILE_SETTINGS", clear=True):
            with tempfile.TemporaryDirectory() as tmp:
                with self.assertRaisesRegex(ValueError, "Unfilled placeholder"):
                    reconcile(self.host, Path(tmp) / "bindings.db", self.req, MERGE)
        self.assertFalse(self.host.writes)

    def test_archived_template_stops_before_creation(self):
        self.prepare_template()
        self.api[self.host.template]["archived"] = True
        with tempfile.TemporaryDirectory() as tmp, self.assertRaisesRegex(ValueError, "Untrusted"):
            reconcile(self.host, Path(tmp) / "bindings.db", self.req, MERGE)
        self.assertFalse(self.host.writes)

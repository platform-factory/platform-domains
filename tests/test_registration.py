"""Local integration and failure cases. No live credentials or network."""

import hmac
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from registry import cli, model, provision, worker
from tests import starter

ARGS = ("orders", "hello-world", "dotnet-webapi")


class RegistrationTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "domains/orders").mkdir(parents=True)
        for path in ["catalog.yaml", "domains/orders/domain.yaml"]:
            shutil.copyfile(model.EXAMPLE / path, self.root / path)
        self.req, self.body = model.propose(self.root, *ARGS, write=False)
        self.state = self.root / "ledger.sqlite"
        self.host = provision.Local(self.root)

    def run_request(self, sha="approved-revision"):
        return provision.reconcile(self.host, self.state, self.req, sha)

    def test_create_is_one_immutable_request_only(self):
        target = self.root / self.req.path
        self.assertFalse(target.exists())
        model.propose(self.root, *ARGS)
        self.assertEqual(target.read_text(), self.body)
        self.assertIsNone(self.host.lookup(self.req))
        with self.assertRaisesRegex(ValueError, "Already registered"):
            model.propose(self.root, *ARGS)

    def test_generated_workload_satisfies_domain_quota(self):
        starter.check(self, model.scaffold(self.req), self.req.name, "http")

    def test_unfilled_placeholder_is_refused(self):
        folder = self.root / "templates" / "container"
        folder.mkdir(parents=True)
        (folder / "workload.yaml").write_text("name: __WORKLOAD__\n")
        req = model.Request("orders", "api", "container", "team", None, "http")
        for stray in (
            "__UNKNOWN__",
            "__PROFILE_SETTINGS__",
            "workload:\n    __PROFILE_SETTINGS__",
            "    __PROFILE_SETTINGS_2__",
            "name: __WORKLOD__",
        ):
            (folder / "values.yaml").write_text(stray + "\n")
            with self.subTest(stray=stray), self.assertRaisesRegex(ValueError, "Unfilled"):
                model.scaffold(req, self.root)

    def test_filling_never_edits_workflows_or_checks(self):
        # The worker's GitHub token cannot write workflow files.
        for template, profile in [
            ("dotnet-webapi", None),
            *(("container", p) for p in cli.PROFILES),
        ]:
            req, _ = model.propose(
                self.root, "orders", "api", template, write=False, profile=profile
            )
            raw, filled = model.scaffold(req, render=False), model.scaffold(req)
            checked = [p for p in raw if p.startswith((".github/workflows/", "tests/"))]
            self.assertIn(".github/workflows/ci.yaml", checked)
            for path in checked:
                with self.subTest(template=template, profile=req.profile, path=path):
                    self.assertEqual(filled[path], raw[path])

    def test_forbidden_input(self):
        for values in [
            ("payments", ARGS[1], ARGS[2]),
            ("orders", "../x", ARGS[2]),
            ("orders", "bad_name", ARGS[2]),
            ("orders", "api", "untrusted"),
            # The workload chart allows 40 characters.
            ("orders", "a" * 41, ARGS[2]),
        ]:
            with self.subTest(values=values), self.assertRaises(ValueError):
                model.propose(self.root, *values)
        for suffix in [
            "  approval: true",
            "  domain: orders",
            "  ownerGroup: other",
            "  deploy: production",
            "  repository: existing",
        ]:
            with self.subTest(suffix=suffix), self.assertRaises(ValueError):
                model.propose(self.root, *ARGS)
                (self.root / self.req.path).write_text(self.body + suffix)
                model.inventory(self.root)
            (self.root / self.req.path).unlink()

    def test_retired_names_are_rejected(self):
        for entry, value in [("retiredDomains", "orders"), ("retiredWorkloads", "hello-world")]:
            original = (model.EXAMPLE / "catalog.yaml").read_text()
            (self.root / "catalog.yaml").write_text(
                original.replace(f"{entry}: []", f"{entry}: [{value}]")
            )
            with self.assertRaisesRegex(ValueError, "retired"):
                model.propose(self.root, *ARGS)

    def test_domain_names_the_clusters_refuse_are_rejected(self):
        catalog = model.read(model.EXAMPLE / "catalog.yaml")
        record = model.read(model.EXAMPLE / "domains/orders/domain.yaml")
        refused = ["service", "service-desk", "dev-tools", "edge-x", "platform-data", "kube-tools"]
        for domain in [*refused, "scripts", "tests", "argocd", "a" * 41]:
            with self.subTest(domain=domain), self.assertRaisesRegex(ValueError, "reserved"):
                model.team_for(domain, dict(record, name=domain), catalog)
        for domain in ["services", "device", "testing", "edgeworks"]:
            with self.subTest(domain=domain):
                model.team_for(domain, dict(record, name=domain), catalog)

    def test_membership_and_final_review(self):
        pr = {
            "merged": True,
            "base": {"ref": "main"},
            "head": {"sha": "a" * 40},
            "user": {"id": 1},
            "merged_at": "2026-12-13T12:00:00Z",
        }
        review = dict(
            user=dict(id=2, login="reviewer", type="User"),
            state="APPROVED",
            commit_id="a" * 40,
            submitted_at="2026-12-13T11:00:00Z",
        )

        def member(team, login):
            return (team, login) == ("orders-engineering", "reviewer")

        self.assertEqual(provision.approve(pr, [review], self.req, member), "reviewer")
        for changes in (
            {"merged": "false"}, {"head": {"sha": "head"}}, {"user": {"id": "1"}},
            {"user": {"id": True}}, {"merged_at": "unknown"},
        ):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                provision.approve(pr | changes, [review], self.req, member)
        for reviews in [
            [],
            [dict(review, commit_id="stale")],
            [dict(review, user=dict(review["user"], id=1))],
            [dict(review, user=dict(review["user"], id="1"))],
            [dict(review, user=dict(review["user"], id=True))],
            [dict(review, submitted_at="")],
            [dict(review, user=dict(review["user"], login="outsider"))],
            [dict(review, user=dict(review["user"], type="Bot"))],
            [dict(review, submitted_at="2026-12-14T00:00:00Z")],
            [review, dict(review, state="CHANGES_REQUESTED")],
        ]:
            with self.subTest(reviews=reviews), self.assertRaises(ValueError):
                provision.approve(pr, reviews, self.req, member)

    def test_occupied_name_is_not_adopted(self):
        (self.root / self.req.name).mkdir()
        with self.assertRaisesRegex(ValueError, "occupied"):
            self.run_request()

    def test_interrupted_creation_is_never_repeated(self):
        with patch.object(self.host, "create", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.run_request()
        with self.assertRaisesRegex(ValueError, "Unconfirmed"):
            self.run_request()

    def test_failed_configuration_retries_without_recreating(self):
        with patch.object(self.host, "configure", side_effect=TimeoutError):
            with self.assertRaises(TimeoutError):
                self.run_request()
        expected = self.host.lookup(self.req)
        self.assertEqual(self.run_request()["repository_id"], expected)
        with self.assertRaisesRegex(ValueError, "conflicts"):
            self.run_request("different")

    def test_replay_preserves_edits_and_refuses_a_replacement(self):
        first = self.run_request()
        path = self.root / self.req.name
        (path / "README.md").write_text("Developer changes")
        self.assertEqual(self.run_request()["status"], "unchanged")
        self.assertEqual((path / "README.md").read_text(), "Developer changes")
        (path / ".git/demo-id").write_text(str(first["repository_id"] + 1))
        with self.assertRaisesRegex(ValueError, "replaced"):
            self.run_request()

    def test_demo_creates_a_rendered_git_repository(self):
        result = cli.demo(self.root / "trial", example="dotnet")
        self.assertEqual((result["unapproved"], result["replay"]), ("blocked", "unchanged"))
        repo = Path(result["repository"])
        self.assertEqual(provision.git(repo, "status", "--porcelain"), "")
        self.assertEqual(repo.name, "hello-world")
        self.assertEqual(result["template"], "dotnet-webapi")
        self.assertNotIn("http", result)
        workload = model.read(repo / "workload.yaml")
        self.assertEqual(workload["name"], repo.name)
        self.assertEqual(workload["domain"], "orders")
        self.assertEqual(workload["dependencies"], [])
        for name in model.scaffold(self.req):
            self.assertIsNone(model.PLACEHOLDER.search((repo / name).read_text()), name)
        starter.check(self, starter.read_tree(repo), repo.name, "http")
        with self.assertRaises(FileExistsError):
            cli.demo(self.root / "trial")

    def test_signed_delivery_selects_only_number(self):
        payload = json.dumps(
            dict(
                repository={"full_name": "store/platform-domains"},
                number=15,
                action="closed",
                pull_request={"merged": True},
            )
        ).encode()
        signature = "sha256=" + hmac.digest(b"test", payload, "sha256").hex()
        self.assertEqual(worker.delivery("store", payload, signature, "test"), 15)
        with self.assertRaises(ValueError):
            worker.delivery("store", payload + b" ", signature, "test")
        with self.assertRaises(ValueError):
            worker.delivery("another", payload, signature, "test")

    @patch("registry.worker.GitHub")
    def test_worker_defaults_to_no_writes(self, api):
        api.return_value.approved_request.return_value = self.req, "sha", "sue"
        self.assertEqual(worker.process("store", 7, False, None)["status"], "approval-verified")
        api.return_value.create.assert_not_called()

    @patch("registry.cli.subprocess.check_output")
    def test_registration_pr_submits_only_one_file(self, gh):
        gh.side_effect = ["developer", "start", "ref", "file", "https://example.invalid/pr/2"]
        url = cli.submit("store", self.req, self.body)
        self.assertEqual(url, "https://example.invalid/pr/2")
        self.assertEqual(gh.call_count, 5)
        self.assertEqual(
            gh.call_args_list[3].args[0][2],
            f"repos/store/platform-domains/contents/{self.req.path}",
        )
        self.assertIn("store/orders-engineering", gh.call_args.args[0])

    def test_pr_diff_rejects_co_edited_authority(self):
        git = provision.git
        git(self.root, "init", "-q", "-b", "main")
        git(self.root, "add", "--all")
        git(self.root, "commit", "-qm", "Domain approval")
        base = git(self.root, "rev-parse", "HEAD")
        model.propose(self.root, *ARGS)
        git(self.root, "add", "--all")
        git(self.root, "commit", "-qm", "Workload registration")
        cli.check_change(self.root, base)
        with (self.root / "catalog.yaml").open("a") as catalog:
            catalog.write("# edit\n")
        git(self.root, "commit", "-qam", "Authority changed")
        with self.assertRaisesRegex(ValueError, "one new workload"):
            cli.check_change(self.root, base)

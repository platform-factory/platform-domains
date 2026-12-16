"""The container path uses the same approval boundary as the optional .NET starter."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml
from registry import cli, model, provision
from registry.github import GitHub


class Containers(unittest.TestCase):
    def test_default_demo_runs_python_after_registration(self):
        with tempfile.TemporaryDirectory() as tmp:
            args = cli.parser().parse_args(["demo", "--output", str(Path(tmp) / "trial")])
            result = cli.run(args)
            self.assertEqual(result["example"], "python")
            self.assertEqual(result["http"], {"/": 200, "/healthz": 200, "/missing": 404})
            self.assertEqual(result["template"], "container")
            self.assertEqual(result["profile"], "http")
            self.assertEqual(result["unapproved"], "blocked")
            self.assertEqual(result["initial"]["status"], "provisioned")
            self.assertEqual(result["replay"], "unchanged")
            repo = Path(result["repository"])
            self.assertEqual(provision.git(repo, "status", "--porcelain"), "")
            self.assertEqual(provision.git(repo, "rev-list", "--count", "HEAD"), "2")
            self.assertNotIn("server.py", provision.git(repo, "ls-tree", "--name-only", "HEAD^"))
            self.assertEqual(
                (repo / "server.py").read_bytes(),
                (model.ROOT / "examples/python-http/server.py").read_bytes(),
            )
            for env in ("dev", "staging", "prod"):
                self.assertIsNone(yaml.safe_load((repo / "k8s" / env / "workload.yaml").read_text()))

    def test_local_examples_cannot_be_registered_as_templates(self):
        for example in ("python", "dotnet"):
            with self.subTest(example=example), self.assertRaisesRegex(ValueError, "Unapproved"):
                model.propose(model.EXAMPLE, "orders", "sample", example, write=False)

    def test_unconfigured_container_never_submits_or_generates(self):
        req, body = model.propose(model.EXAMPLE, "orders", "status-api", "container",
                                  write=False, profile="http")
        self.assertIsNone(req.source)
        with patch("registry.cli.subprocess.check_output") as gh:
            with self.assertRaisesRegex(ValueError, "local only"):
                cli.submit("store", req, body)
            gh.assert_not_called()
        with patch.object(GitHub, "api", return_value={"id": 1}) as api:
            with patch.dict("os.environ", {"PF_APP_TOKEN": "synthetic"}):
                host = GitHub("store")
            api.reset_mock()
            for operation in (host.preflight, host.create):
                with self.assertRaisesRegex(ValueError, "No GitHub template"):
                    operation(req)
            api.assert_not_called()

    def test_registration_and_demo(self):
        for profile in ("http", "worker", "job", "cronjob"):
            with self.subTest(profile=profile), tempfile.TemporaryDirectory() as tmp:
                name = f"sample-{profile}"
                args = cli.parser().parse_args(
                    [
                        "workload",
                        "create",
                        name,
                        "--domain",
                        "orders",
                        "--profile",
                        profile,
                        "--dry-run",
                    ]
                )
                with patch.object(cli, "ROOT", model.EXAMPLE):
                    result = cli.run(args)
                self.assertEqual(result["status"], "preview")
                self.assertEqual(result["reviewer"], "orders-engineering")
                self.assertEqual(
                    result["request"]["spec"],
                    {"domain": "orders", "template": "container", "type": profile},
                )
                run = cli.demo(Path(tmp) / "demo", profile=profile)
                self.assertEqual(run["unapproved"], "blocked")
                self.assertEqual(run["initial"]["status"], "provisioned")
                self.assertEqual(run["replay"], "unchanged")
                repo = Path(run["repository"])
                self.assertEqual(
                    model.read(repo / "workload.yaml"),
                    {
                        "name": name, "domain": "orders", "runtime": profile, "dependencies": [],
                        "build": {"language": "python", "version": "3.13"},
                    },
                )
                self.assertNotIn("http", run)
                self.assertFalse((repo / "server.py").exists())
                self.assertFalse((repo / "Dockerfile").exists())
                self.assertFalse((repo / "src").exists())
                self.assertNotIn("__PROFILE__", (repo / "README.md").read_text())
                for env in ("dev", "staging", "prod"):
                    env_dir = repo / "k8s" / env
                    self.assertIsNone(yaml.safe_load((env_dir / "workload.yaml").read_text()))
                    self.assertEqual(
                        model.read(env_dir / "kustomization.yaml")["namespace"], "orders"
                    )

    def test_request_cannot_approve_an_image_or_change_authority(self):
        catalog, domains, _ = model.inventory(model.EXAMPLE)
        doc = model.document("orders", "report", "container", catalog, "job")
        for changes in (
            {"image": "x:latest"},
            {"approved": True},
            {"repository": "mine"},
            {"type": "unknown"},
            {"type": None},
            {"template": "dotnet-webapi"},
        ):
            modified = dict(doc, spec=doc["spec"] | changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                model.validate(
                    "domains/orders/workloads/report.yaml", modified, domains["orders"], catalog
                )

    def test_require_explicit_profile_and_deployable_names(self):
        for name, profile in (
            ("orders", "http"),
            ("default", "worker"),
            ("x" * 41, "job"),
            ("cart", None),
            ("cart", "pod"),
        ):
            with self.subTest(name=name, profile=profile), self.assertRaises(ValueError):
                model.propose(model.EXAMPLE, "orders", name, "container", write=False, profile=profile)

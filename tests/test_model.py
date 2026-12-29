"""Domains, service names and filled starters. No credentials or network."""

import shutil
import tempfile
import unittest
from pathlib import Path

from registry import model
from registry.cli import PROFILES
from tests import starter

STARTERS = [("dotnet-webapi", None), *(("container", profile) for profile in PROFILES)]


class ModelTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "domains/orders").mkdir(parents=True)
        for path in ["catalog.yaml", "domains/orders/domain.yaml"]:
            shutil.copyfile(model.EXAMPLE / path, self.root / path)

    def test_filled_starter_satisfies_domain_quota(self):
        for template, profile in STARTERS:
            with self.subTest(template=template, profile=profile):
                req = model.request(self.root, "orders", "api", template, profile)
                starter.check(self, model.scaffold(req), "api", req.profile)

    def test_unfilled_placeholder_is_refused(self):
        folder = self.root / "templates" / "container"
        folder.mkdir(parents=True)
        (folder / "workload.yaml").write_text("name: __WORKLOAD__\n")
        req = model.request(self.root, "orders", "api", "container", "http")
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
        # A service starts with the same checks as the published starter.
        for template, profile in STARTERS:
            filled = model.scaffold(model.request(self.root, "orders", "api", template, profile))
            checked = [p for p in filled if p.startswith((".github/workflows/", "tests/"))]
            self.assertIn(".github/workflows/ci.yaml", checked)
            for path in checked:
                with self.subTest(template=template, profile=profile, path=path):
                    source = model.ROOT / "templates" / template / path
                    self.assertEqual(filled[path], source.read_text())

    def test_forbidden_input(self):
        for domain, name, template, profile in [
            ("payments", "api", "container", "http"),
            ("orders", "../x", "container", "http"),
            ("orders", "bad_name", "container", "http"),
            ("orders", "api", "untrusted", "http"),
            ("orders", "api", "container", None),
            ("orders", "api", "container", "pod"),
            ("orders", "api", "dotnet-webapi", "worker"),
        ]:
            with self.subTest(name=name, template=template, profile=profile):
                with self.assertRaises(ValueError):
                    model.request(self.root, domain, name, template, profile)

    def test_names_platform_apps_refuses_are_rejected(self):
        for template, profile in (("container", "http"), ("dotnet-webapi", None)):
            for name in ("orders", "default", "a" * 41):
                with self.subTest(template=template, name=name):
                    with self.assertRaisesRegex(ValueError, "at most 40"):
                        model.request(self.root, "orders", name, template, profile)

    def test_domain_and_service_fit_a_helm_release_name(self):
        catalog, _ = model.inventory(self.root)
        domain = "a" * 22
        model.document(domain, "b" * 30, "container", catalog, "http")
        with self.assertRaisesRegex(ValueError, "53"):
            model.document(domain, "b" * 31, "container", catalog, "http")

    def test_services_are_not_listed_here(self):
        folder = self.root / "domains/orders/workloads"
        folder.mkdir()
        (folder / "api.yaml").write_text("name: api\n")
        with self.assertRaisesRegex(ValueError, "platform-apps"):
            model.inventory(self.root)

    def test_record_cannot_name_an_image_or_change_authority(self):
        catalog, domains = model.inventory(self.root)
        doc = model.document("orders", "report", "container", catalog, "job")
        model.validate("orders", "report", doc, domains["orders"], catalog)
        for changes in (
            {"image": "x:latest"},
            {"approved": True},
            {"repository": "mine"},
            {"domain": "payments"},
            {"type": "unknown"},
            {"type": None},
            {"template": "dotnet-webapi"},
        ):
            modified = dict(doc, spec=doc["spec"] | changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                model.validate("orders", "report", modified, domains["orders"], catalog)

    def test_retired_domain_is_rejected(self):
        path = self.root / "catalog.yaml"
        path.write_text(
            path.read_text().replace("retiredDomains: []", "retiredDomains: [orders]")
        )
        with self.assertRaisesRegex(ValueError, "retired"):
            model.request(self.root, "orders", "api", "container", "http")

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

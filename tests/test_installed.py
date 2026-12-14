"""Examples must remain independent of the active, reviewed installation."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import yaml

from registry import cli, model


class InstalledRegistry(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.catalog = model.read(model.EXAMPLE / "catalog.yaml")
        self.catalog["groups"] = {"catalog-owner": "catalog-reviewers"}
        self.catalog["templates"]["container"]["repository"] = "template-container"
        self.catalog["retiredDomains"] = ["orders"]
        self.catalog["retiredWorkloads"] = ["hello-world"]
        folder = self.root / "domains/catalog"
        folder.mkdir(parents=True)
        (folder / "domain.yaml").write_text(
            "name: catalog\nownerGroup: catalog-owner\nenvironments: [development]\n"
        )
        active = patch.object(cli, "ROOT", self.root)
        active.start()
        self.addCleanup(active.stop)

    def validate(self):
        (self.root / "catalog.yaml").write_text(yaml.safe_dump(self.catalog))
        return cli.run(cli.parser().parse_args(["validate"]))

    def test_adopter_configuration_and_local_demo(self):
        self.assertEqual(self.validate()["domains"], ["catalog"])
        request, _ = model.propose(
            self.root, "catalog", "lookup", "container", profile="http"
        )
        self.assertEqual(request.team, "catalog-reviewers")
        self.assertEqual(request.source, "template-container")
        self.assertEqual(self.validate()["workloads"], ["lookup"])
        report = cli.demo(self.root / "sample", profile="worker")
        self.assertEqual(report["replay"], "unchanged")

    def test_validator_still_checks_active_domains(self):
        self.catalog["groups"] = {}
        with self.assertRaisesRegex(ValueError, "No approved team"):
            self.validate()

    def test_validator_catches_bad_template_before_first_registration(self):
        for record in (
            {"repository": "../other", "profiles": ["http"]},
            {"repository": "template-container", "profiles": ["unsupported"]},
            {"repository": "template-container", "profiles": ["job", "job"]},
        ):
            self.catalog["templates"]["container"] = record
            with self.subTest(record=record), self.assertRaises(ValueError):
                self.validate()

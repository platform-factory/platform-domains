"""Examples must remain independent of the active, reviewed installation."""

import json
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
        self.catalog["organization"] = "example-org"
        self.catalog["retiredDomains"] = ["orders"]
        self.catalog["paths"] = {"solo@1": ["development"]}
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
        return json.loads(cli.run(cli.parser().parse_args(["validate"])))

    def test_adopter_configuration(self):
        self.assertEqual(self.validate()["domains"], ["catalog"])
        request = model.request(self.root, "catalog", "lookup", "container", "http")
        self.assertEqual(request.team, "catalog-reviewers")
        self.assertEqual(request.environments, ("development",))
        self.assertEqual(
            model.scaffold(request)[".github/CODEOWNERS"],
            "* @example-org/catalog-reviewers\n/.github/ @example-org/platform\n",
        )

    def test_validator_still_checks_active_domains(self):
        self.catalog["groups"] = {}
        with self.assertRaisesRegex(ValueError, "No approved team"):
            self.validate()

    def test_validator_catches_a_bad_starter(self):
        for record in (
            {"profiles": ["unsupported"]},
            {"profiles": ["job", "job"]},
            {"profiles": ["http"], "image": "registry/other"},
        ):
            self.catalog["templates"]["container"] = record
            with self.subTest(record=record), self.assertRaises(ValueError):
                self.validate()

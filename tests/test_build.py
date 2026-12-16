import unittest

from registry import build, model


class BuildDeclaration(unittest.TestCase):
    def test_supported_templates(self):
        for template, profile in [
            ("dotnet-webapi", None),
            *(("container", p) for p in ("http", "worker", "job", "cronjob")),
        ]:
            req, _ = model.propose(
                model.EXAMPLE, "orders", "api", template, write=False, profile=profile
            )
            workload = model.parse(model.scaffold(req)["workload.yaml"])
            self.assertEqual(build.validate(workload, req)["profile"], req.profile)
            with self.assertRaises(ValueError):
                build.validate(workload | {"domain": "other"}, req)

    def test_refuse_unknown_or_ambiguous_builds(self):
        original = {
            "name": "api",
            "domain": "orders",
            "runtime": "http",
            "dependencies": [],
            "build": {"language": "dotnet", "version": "10"},
        }
        for patch in (
            {"version": 10},
            {"version": "12"},
            {"language": "other"},
            {"dockerfile": "Dockerfile"},
            {"image": "registry/other"},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                build.validate(original | {"build": original["build"] | patch})
        for patch in (
            {"runtime": "worker"},
            {"dockerfile": "Dockerfile"},
            {"build": None},
        ):
            with self.assertRaises(ValueError):
                build.validate(original | patch)
        with self.assertRaises(ValueError):
            model.parse("build: {language: dotnet, version: '10', version: '11'}")

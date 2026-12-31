import unittest

from registry import build, model


class BuildDeclaration(unittest.TestCase):
    def test_supported_templates(self):
        for template, profile in [
            ("python-webapi", None),
            *(("container", p) for p in ("http", "worker", "job", "cronjob")),
        ]:
            req = model.request(model.EXAMPLE, "orders", "api", template, profile)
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
            "build": {"language": "python", "version": "3.12"},
        }
        for patch in (
            {"version": 3.12},
            {"version": "12"},
            {"language": "other"},
            {"dockerfile": "Dockerfile"},
            {"image": "registry/other"},
        ):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                build.validate(original | {"build": original["build"] | patch})
        for patch in (
            {"runtime": "batch"},
            {"dockerfile": "Dockerfile"},
            {"build": None},
        ):
            with self.assertRaises(ValueError):
                build.validate(original | patch)
        with self.assertRaises(ValueError):
            model.parse("build: {language: python, version: '3.12', version: '3.13'}")

"""Render every starter for every profile with the real scaffold code and the real chart.

This needs Helm and downloads the published chart. CI installs Helm 3.19.4, the
version Argo CD v3.4.19 uses. Set HELM to use a copy that is not on PATH.
"""

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

from registry import cli, model

HELM = shutil.which(os.environ.get("HELM", "helm"))
STARTERS = [("dotnet-webapi", None), *(("container", p) for p in cli.PROFILES)]
ENVIRONMENTS = ("dev", "staging", "prod")
REPOSITORY = "us-central1-docker.pkg.dev/example-mgmt/workloads/"
RELEASES = {
    "tag": ("a1b2c3d4e5f6-20260101T090000Z", ":"),
    "digest": ("sha256:" + "a" * 64, "@"),
}
KINDS = {
    "http": ["Deployment", "Service"],
    "worker": ["Deployment"],
    "job": ["Job"],
    "cronjob": ["CronJob"],
}


@unittest.skipUnless(HELM, "Helm is not installed, so no starter was rendered with the chart")
class StarterCharts(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        # Keep Helm away from the settings and cache of whoever runs this.
        self.env = dict(os.environ)
        for name in ("CACHE", "CONFIG", "DATA"):
            self.env[f"HELM_{name}_HOME"] = str(self.root / name.lower())

    def helm(self, *args):
        result = subprocess.run(
            [HELM, *args], env=self.env, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result.stdout

    def render(self, req, folder):
        output = self.helm("template", req.name, str(folder), "--namespace", req.domain)
        return [obj for obj in yaml.safe_load_all(output) if obj]

    def test_every_starter_template_is_covered(self):
        templates = {path.name for path in (model.ROOT / "templates").iterdir()}
        self.assertEqual({template for template, _ in STARTERS}, templates)

    def test_every_starter_renders_for_every_profile(self):
        for template, profile in STARTERS:
            req, _ = model.propose(
                model.EXAMPLE, "orders", "sample-api", template, write=False, profile=profile
            )
            repo = self.root / f"{template}-{req.profile}"
            for name, body in model.scaffold(req).items():
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text(body)
            for env in ENVIRONMENTS:
                with self.subTest(template=template, profile=req.profile, env=env):
                    self.check_environment(req, repo / "k8s" / env)

    def check_environment(self, req, folder):
        self.helm("dependency", "update", str(folder))
        # As delivered, nothing is released, so nothing is rendered.
        self.assertEqual(self.render(req, folder), [])
        delivered = (folder / "values.yaml").read_text()
        unset = f"    repository: registry.invalid/{req.name}\n    tag: unpublished\n"
        self.assertEqual(delivered.count(unset), 1)
        for key, (value, separator) in RELEASES.items():
            released = f"    repository: {REPOSITORY}{req.name}\n    {key}: {value}\n"
            (folder / "values.yaml").write_text(delivered.replace(unset, released))
            self.check_objects(req, self.render(req, folder), REPOSITORY + req.name + separator + value)

    def check_objects(self, req, objects, image):
        self.assertEqual(sorted(obj["kind"] for obj in objects), KINDS[req.profile])
        for obj in objects:
            self.assertEqual(obj["metadata"], {"name": req.name, "namespace": req.domain})
        specs = {obj["kind"]: obj["spec"] for obj in objects}
        if req.profile == "http":
            self.assertEqual(
                specs.pop("Service"),
                {
                    "type": "ClusterIP",
                    "selector": {"app.kubernetes.io/name": req.name},
                    "ports": [{"name": "http", "port": 80, "targetPort": "http"}],
                },
            )
        (spec,) = specs.values()
        if req.profile in ("http", "worker"):
            self.assertEqual(spec["replicas"], 1)
            pod = spec["template"]["spec"]
        else:
            if req.profile == "cronjob":
                self.assertEqual(spec["schedule"], "0 2 * * *")
                spec = spec["jobTemplate"]["spec"]
            self.assertEqual((spec["backoffLimit"], spec["activeDeadlineSeconds"]), (1, 300))
            pod = spec["template"]["spec"]
        self.assertEqual(pod["serviceAccountName"], req.name)
        (container,) = pod["containers"]
        self.assertEqual(container["image"], image)
        self.assertEqual(
            container["resources"],
            {
                "requests": {"cpu": "50m", "memory": "96Mi"},
                "limits": {"cpu": "250m", "memory": "256Mi"},
            },
        )

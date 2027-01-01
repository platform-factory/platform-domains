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
STARTERS = [("python-webapi", None), *(("container", p) for p in cli.PROFILES)]
ENVIRONMENTS = ("dev", "staging", "prod")
REPOSITORY = "us-central1-docker.pkg.dev/example-mgmt/workloads/"
TAG = "a1b2c3d4e5f6-20260101T090000Z"
DIGEST = "sha256:" + "a" * 64
# What a release writes under the repository, and the image that comes out. A web service or worker names
# a tag and its digest. A job names the digest alone.
SERVICE_RELEASE = (f"    tag: {TAG}\n    digest: {DIGEST}\n", f":{TAG}@{DIGEST}")
JOB_RELEASE = (f"    digest: {DIGEST}\n", f"@{DIGEST}")
RELEASES = {"http": SERVICE_RELEASE, "worker": SERVICE_RELEASE, "job": JOB_RELEASE, "cronjob": JOB_RELEASE}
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
            req = model.request(model.EXAMPLE, "orders", "sample-api", template, profile)
            repo = self.root / f"{template}-{req.profile}"
            for name, body in model.scaffold(req).items():
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text(body)
            for env in ENVIRONMENTS:
                with self.subTest(template=template, profile=req.profile, env=env):
                    self.check_environment(req, repo / "k8s" / env / req.name)

    def test_the_check_of_a_new_repository_passes(self):
        """The starter's own workflow, which pf new makes a required check."""
        env = self.env | {"PATH": os.pathsep.join([str(self.root / "bin"), os.environ["PATH"]])}
        (self.root / "bin").mkdir()
        (self.root / "bin/helm").symlink_to(Path(HELM).resolve())
        for template, script in (("container", None), ("python-webapi", "tests/check.sh")):
            req = model.request(model.EXAMPLE, "orders", "sample-api", template, None if script else "http")
            repo = self.root / f"check-{template}"
            files = model.scaffold(req)
            for name, body in files.items():
                (repo / name).parent.mkdir(parents=True, exist_ok=True)
                (repo / name).write_text(body)
            if script:  # The rest builds the image, which needs Docker.
                text, separator, _ = files[script].partition("\nimage=$(docker build")
                self.assertTrue(separator)
            else:
                steps = yaml.safe_load(files[".github/workflows/ci.yaml"])["jobs"]["verify"]["steps"]
                text = steps[-1]["run"]
            values = repo / "k8s/prod/sample-api/values.yaml"
            for broken in (False, True):
                with self.subTest(template=template, broken=broken):
                    if broken:
                        values.write_text(values.read_text() + "replicas: 2\n")
                    result = subprocess.run(
                        ["bash", "-c", text], cwd=repo, env=env, capture_output=True, text=True, timeout=120
                    )
                    self.assertEqual(result.returncode != 0, broken, result.stderr)
                    if broken:
                        self.assertIn("k8s/prod/sample-api/values.yaml: start with", result.stderr)

    def check_environment(self, req, folder):
        self.helm("dependency", "update", str(folder))
        # As delivered, nothing is released, so nothing is rendered.
        self.assertEqual(self.render(req, folder), [])
        delivered = (folder / "values.yaml").read_text()
        unset = f"    repository: registry.invalid/{req.name}\n    tag: unpublished\n"
        self.assertEqual(delivered.count(unset), 1)
        lines, suffix = RELEASES[req.profile]
        released = f"    repository: {REPOSITORY}{req.name}\n{lines}"
        (folder / "values.yaml").write_text(delivered.replace(unset, released))
        self.check_objects(req, self.render(req, folder), REPOSITORY + req.name + suffix)
        if req.profile in ("http", "worker"):
            # The clusters refuse a service's tag without a digest, and the chart says so first.
            alone = f"    repository: {REPOSITORY}{req.name}\n    tag: {TAG}\n"
            (folder / "values.yaml").write_text(delivered.replace(unset, alone))
            refused = subprocess.run(
                [HELM, "template", req.name, str(folder), "--namespace", req.domain],
                env=self.env, capture_output=True, text=True, timeout=120,
            )
            self.assertNotEqual(refused.returncode, 0)
            self.assertIn("digest", refused.stderr)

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

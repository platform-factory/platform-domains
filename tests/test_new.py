"""./pf new, the commands it prints and the Python example. No credentials or network."""

import contextlib
import io
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from registry import cli, model
from tests import starter

IDENTITY = {
    "GIT_AUTHOR_NAME": "Sam Developer",
    "GIT_AUTHOR_EMAIL": "sam@example.invalid",
    "GIT_COMMITTER_NAME": "Sam Developer",
    "GIT_COMMITTER_EMAIL": "sam@example.invalid",
    # Keep the settings and hooks of whoever runs this out of the test.
    "GIT_CONFIG_GLOBAL": os.devnull,
    "GIT_CONFIG_NOSYSTEM": "1",
}
# Stands in for GitHub's command line tool. It knows the commands of steps 2, 3 and 4.
GH = """#!/bin/sh
case "$*" in
  "api repos/platform-factory/status-api/rulesets?includes_parents=false --jq length")
    test -n "$RULESETS" && echo "$RULESETS" ;;
  "api repos/platform-factory/status-api/rulesets --method POST --input $RULESET")
    echo added ;;
  "api repos/platform-factory/status-api --jq .id") echo 1495124721 ;;
  "pr create --fill") echo opened ;;
  *) exit 1 ;;
esac
"""


def git(repo, *args):
    return subprocess.check_output(["git", "-C", str(repo), *args], text=True).strip()


class New(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="pf new ")  # A path that needs quotes.
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve() / "platform-domains"
        shutil.copytree(model.EXAMPLE, self.root)
        shutil.copytree(model.ROOT / "templates", self.root / "templates")
        for patcher in (patch.dict(os.environ, IDENTITY), patch.object(cli, "ROOT", self.root)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def pf(self, *args):
        return cli.run(cli.parser().parse_args(args))

    def test_every_starter_becomes_a_repository(self):
        for option, value in (
            ("--template", "python-webapi"),
            *(("--profile", profile) for profile in cli.PROFILES),
        ):
            with self.subTest(starter=value):
                name = f"sample-{value}"
                output = self.pf("new", name, "--domain", "orders", option, value)
                repo = self.root.parent / name
                self.assertIn(str(repo), output)
                self.check_repository(repo, option, value)

    def check_repository(self, repo, option, value):
        template = value if option == "--template" else "container"
        profile = value if option == "--profile" else "http"
        source = self.root / "templates" / template
        listed = set(git(repo, "ls-files").splitlines())
        expected = {
            p.relative_to(source).as_posix().replace("__WORKLOAD__", repo.name): p
            for p in source.rglob("*")
            if p.is_file()
        }
        self.assertEqual(listed, expected.keys())
        for path in listed:
            self.assertIsNone(model.PLACEHOLDER.search((repo / path).read_text()), path)
            self.assertEqual((repo / path).stat().st_mode, expected[path].stat().st_mode, path)
        starter.check(self, starter.read_tree(repo), repo.name, profile)
        workload = model.read(repo / "workload.yaml")
        self.assertEqual(
            (workload["name"], workload["domain"], workload["runtime"]),
            (repo.name, "orders", profile),
        )
        self.assertEqual(git(repo, "status", "--porcelain"), "")
        self.assertEqual(git(repo, "branch", "--show-current"), "main")
        # The commit goes public, so it carries the caller's name.
        self.assertEqual(git(repo, "log", "--format=%an <%ae>"), "Sam Developer <sam@example.invalid>")

    def print_steps(self):
        """Run pf new, and set up a checkout of platform-apps and a stand-in for GitHub."""
        output = self.pf("new", "status-api", "--domain", "orders", "--profile", "http")
        self.remote = self.root.parent / "remote"
        self.apps = self.root.parent / "platform-apps"
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.remote)], check=True)
        git(self.remote, "commit", "-q", "--allow-empty", "-m", "Start")
        subprocess.run(["git", "clone", "-q", str(self.remote), str(self.apps)], check=True)
        gh = self.root.parent / "gh"
        gh.write_text(GH)
        gh.chmod(0o755)
        return output

    def run_step(self, output, number, rulesets="0"):
        """Paste one printed step, by itself, into a shell in platform-apps."""
        paragraphs = output.split("\n\n")
        (heading,) = [i for i, text in enumerate(paragraphs) if text.startswith(f"{number}. ")]
        return subprocess.run(
            ["sh", "-c", paragraphs[heading + 1]],
            cwd=self.apps,
            env=os.environ
            | {
                "PATH": os.pathsep.join([str(self.root.parent), os.environ["PATH"]]),
                "RULESET": str(cli.RULESET),
                "RULESETS": rulesets,
            },
            capture_output=True,
            text=True,
        )

    def test_printed_commands_run_as_they_are(self):
        output = self.print_steps()
        (create,) = [
            shlex.split(line) for line in output.splitlines() if line.startswith("gh ")
        ]
        repo = self.root.parent / "status-api"
        self.assertEqual(
            create,
            ["gh", "repo", "create", "platform-factory/status-api", "--public"]
            + ["--source", str(repo), "--push"],
        )
        self.assertIn("If the name is taken, stop here and choose another.", output)

        # Run the other steps for real, with a stand-in for GitHub.
        for step, last in ((2, "added\n"), (3, ""), (4, "opened\n")):
            result = self.run_step(output, step)
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(result.stdout.endswith(last), result.stdout)
        self.assertEqual(
            git(self.remote, "show", "orders-status-api:orders/status-api.yaml"),
            'repositoryId: "1495124721"\n'
            # The example domain may not use production, so reference@1 does not fit.
            "pathVersion: trial@1\n"
            "state: active\n"
            "workloads:\n"
            "  status-api: {profile: http}",
        )
        self.assertEqual(
            git(self.remote, "diff", "--name-only", "main", "orders-status-api"),
            "orders/status-api.yaml",
        )

    def test_step_2_adds_no_second_ruleset(self):
        output = self.print_steps()
        result = self.run_step(output, 2, rulesets="1")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("added", result.stdout)
        self.assertIn("already has a ruleset", result.stderr)
        # No answer from GitHub is not the same as no rulesets.
        result = self.run_step(output, 2, rulesets="")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("added", result.stdout)

    def test_step_3_never_overwrites_a_service(self):
        output = self.print_steps()
        live = self.remote / "orders/status-api.yaml"
        live.parent.mkdir()
        live.write_text('repositoryId: "7"\nstate: active\n')
        git(self.remote, "add", "--all")
        git(self.remote, "commit", "-qm", "Add a live service")
        result = self.run_step(output, 3)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("orders/status-api.yaml already exists", result.stderr)
        self.assertEqual((self.apps / "orders/status-api.yaml").read_text(), live.read_text())
        self.assertEqual(git(self.apps, "status", "--porcelain"), "")
        # Pasting step 4 anyway sends nothing.
        self.assertNotEqual(self.run_step(output, 4).returncode, 0)
        self.assertEqual(git(self.remote, "branch", "--format=%(refname:short)"), "main")

    def test_owner_comes_from_the_catalogue(self):
        path = self.root / "catalog.yaml"
        path.write_text(path.read_text().replace("platform-factory", "example-org"))
        output = self.pf("new", "api", "--domain", "orders", "--template", "python-webapi")
        self.assertEqual(output.count("repos/example-org/api"), 3)  # Steps 2 and 3.
        self.assertIn("gh repo create example-org/api ", output)
        self.assertNotIn("platform-factory", output)

    def test_main_takes_changes_only_through_a_pull_request(self):
        ruleset = json.loads(cli.RULESET.read_text())
        self.assertEqual(ruleset["enforcement"], "active")
        rules = {rule["type"]: rule.get("parameters") for rule in ruleset["rules"]}
        self.assertIn("pull_request", rules)
        # A required check that no workflow runs would block every pull request.
        (check,) = rules["required_status_checks"]["required_status_checks"]
        for template in ("container", "python-webapi"):
            workflow = model.read(
                model.ROOT / "templates" / template / ".github/workflows/ci.yaml"
            )
            self.assertIn(check["context"], workflow["jobs"])

    def test_a_domain_that_no_path_fits_is_refused_before_anything_is_written(self):
        path = self.root / "catalog.yaml"
        text = path.read_text()
        path.write_text(text.replace("  trial@1: [development, staging]\n", ""))
        with self.assertRaisesRegex(ValueError, "No path in catalog.yaml stays inside"):
            self.pf("new", "api", "--domain", "orders", "--profile", "http")
        self.assertFalse((self.root.parent / "api").exists())

    def test_a_name_that_yaml_reads_as_something_else_is_refused(self):
        for name in ("y", "no", "true"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.pf("new", name, "--domain", "orders", "--profile", "http")

    def test_a_failure_leaves_nothing_behind(self):
        target = self.root.parent / "api"
        with self.assertRaises(ValueError):
            self.pf("new", "api", "--domain", "payments", "--profile", "http")
        self.assertFalse(target.exists())

    def test_an_existing_folder_is_never_touched(self):
        target = self.root.parent / "elsewhere"
        target.mkdir()
        (target / "notes").write_text("mine")
        with self.assertRaises(FileExistsError):
            self.pf(
                "new", "api", "--domain", "orders", "--profile", "http", "--output", str(target)
            )
        self.assertEqual([path.name for path in target.iterdir()], ["notes"])


class Parser(unittest.TestCase):
    def refuse(self, *args):
        with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
            cli.parser().parse_args(args)

    def test_new(self):
        args = cli.parser().parse_args(["new", "api", "--domain", "orders", "--profile", "job"])
        self.assertEqual(
            vars(args),
            dict(
                command="new",
                name="api",
                domain="orders",
                profile="job",
                template=None,
                output=None,
            ),
        )
        for wrong in (
            ["new"],
            ["new", "api"],
            ["new", "api", "--domain", "orders"],
            ["new", "api", "--profile", "http"],
            ["new", "api", "--domain", "orders", "--profile", "pod"],
            ["new", "api", "--domain", "orders", "--profile", "http"]
            + ["--template", "python-webapi"],
        ):
            with self.subTest(args=wrong):
                self.refuse(*wrong)

    def test_the_command_itself(self):
        """The real ./pf: what it prints, and its exit code."""

        def pf(*args, env=os.environ | IDENTITY):
            return subprocess.run(
                [sys.executable, "-B", str(model.ROOT / "pf"), *args],
                capture_output=True,
                text=True,
                env=env,
            )

        catalog, domains = model.inventory(model.ROOT)
        # A domain whose environments no path reaches yet has nowhere to start a service.
        domain = next(d for d in sorted(domains) if model.path_for(domains[d]["environments"], catalog))
        with tempfile.TemporaryDirectory() as tmp:
            args = ("new", "api", "--domain", domain, "--profile", "http")
            made = pf(*args, "--output", f"{tmp}/api")
            self.assertEqual((made.returncode, made.stderr), (0, ""))
            self.assertTrue(made.stdout.startswith("Wrote "))
            self.assertIn(f"gh repo create {catalog['organization']}/api ", made.stdout)
            again = pf(*args, "--output", f"{tmp}/api")
            self.assertEqual((again.returncode, again.stdout), (1, ""))
            self.assertIn("File exists", json.loads(again.stderr)["error"])
            # Without a name, Git must stop and say so, not make one up from the computer's.
            personal = ("_NAME", "_EMAIL")
            nobody = {
                key: value
                for key, value in (os.environ | IDENTITY).items()
                if not (key.startswith("GIT_") and key.endswith(personal)) and key != "EMAIL"
            }
            refused = pf(*args, "--output", f"{tmp}/unnamed", env=nobody | {"LC_ALL": "C"})
            self.assertEqual((refused.returncode, refused.stdout), (1, ""))
            self.assertIn("Please tell me who you are", refused.stderr)
            self.assertFalse(Path(tmp, "unnamed").exists())
        valid = pf("validate")
        self.assertEqual(json.loads(valid.stdout)["status"], "valid")


class PythonExample(unittest.TestCase):
    def test_it_runs_on_its_own(self):
        output = subprocess.check_output(
            [sys.executable, "-IB", str(model.ROOT / "examples/python-http/server.py"), "--check"],
            text=True,
            timeout=15,
        )
        self.assertEqual(json.loads(output), {"/": 200, "/healthz": 200, "/missing": 404})

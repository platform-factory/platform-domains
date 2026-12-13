"""No credentials, local subprocesses or API calls."""

from contextlib import redirect_stdout
from io import BytesIO, StringIO
import unittest
from unittest.mock import patch

from resources import probe_client
from resources.probe import render


def phase(name, active=True):
    return render("sample", "123456789012", "abcdef012345", name, active)


class ProbeTests(unittest.TestCase):
    def test_explicit_target_required(self):
        for p in ["bucket", "clients", "grants", "before", "withdraw", "after", "retire"]:
            with self.subTest(phase=p), self.assertRaises(ValueError):
                phase(p, False)
        for value in ["unsafe", "../../anything", "true", "hello-world"]:
            with self.assertRaises(ValueError):
                render("sample", "123456789012", value, "bucket", True)

    def test_probe_has_exact_grants_and_removals(self):
        (bucket,) = phase("bucket")
        self.assertEqual(bucket["spec"]["resourceID"], "sample-dev-orders-probe-abcdef012345")
        grants = phase("grants")
        self.assertEqual(len(grants), 3)
        self.assertCountEqual(grants, phase("withdraw") + phase("retire"))
        (reader,) = phase("withdraw")
        self.assertTrue(reader["spec"]["member"].endswith("/ns/pf-data-abcdef012345/sa/reader"))
        self.assertEqual(reader["spec"]["role"], "roles/storage.objectViewer")
        for grant in grants:
            self.assertNotIn(
                "cnrm.cloud.google.com/deletion-policy", grant["metadata"]["annotations"]
            )
            self.assertEqual(grant["spec"]["resourceRef"]["name"], bucket["metadata"]["name"])
            self.assertNotIn("hello-world", str(grant))
            self.assertNotIn("pf-other-", str(grant))

    def test_isolated_jobs_in_two_namespaces(self):
        accounts = {
            (doc["metadata"]["namespace"], doc["metadata"]["name"])
            for doc in phase("clients")
            if doc["kind"] == "ServiceAccount"
        }
        self.assertEqual(len(accounts), 3)
        for lifecycle in ["before", "after"]:
            jobs = phase(lifecycle)
            self.assertEqual(len(jobs), 3)
            for job in jobs:
                self.assertEqual(job["kind"], "Job")
                ns = job["metadata"]["namespace"]
                spec = job["spec"]["template"]["spec"]
                self.assertIn((ns, spec["serviceAccountName"]), accounts)
                self.assertFalse(spec["automountServiceAccountToken"])
                self.assertTrue(spec["securityContext"]["runAsNonRoot"])
                (container,) = spec["containers"]
                self.assertIn("@sha256:", container["image"])
                self.assertEqual(container["command"][-1], lifecycle)
                compile(container["command"][3], "probe", "exec")

    def test_http_evidence(self):
        success = (200, probe_client.MARKER)
        denied = (403, None)
        for role, when, replies, accepted in [
            ("writer", "before", [(200, None), success], True),
            ("writer", "after", [success], True),
            ("writer", "after", [(200, b"different")], False),
            ("reader", "before", [success, denied], True),
            ("reader", "before", [success, (412, None)], False),
            ("reader", "after", [denied], True),
            ("reader", "after", [success], False),
            ("foreign", "before", [(404, None)], False),
            ("foreign", "after", [(401, None)], False),
            ("foreign", "after", [denied], True),
        ]:
            with self.subTest(role=role, when=when), redirect_stdout(StringIO()) as log:
                with (
                    patch.object(
                        probe_client,
                        "urlopen",
                        return_value=BytesIO(b'{"access_token":"placeholder"}'),
                    ),
                    patch.object(probe_client, "storage", side_effect=replies),
                ):
                    self.assertEqual(probe_client.check("sample", role, when), accepted)
                self.assertNotIn("placeholder", log.getvalue())

"""Synthetic declarations only. No cloud, repository or approval operations."""

from copy import deepcopy
from pathlib import Path
import unittest
from unittest.mock import patch

from registry.model import EXAMPLE, parse, read
from resources.review import review


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class ResourceTests(unittest.TestCase):
    def setUp(self):
        registry = patch("resources.review.ROOT", EXAMPLE)
        registry.start()
        self.addCleanup(registry.stop)
        self.snapshot = read(EXAMPLES / "registration.yaml")
        self.request = read(EXAMPLES / "request.yaml")
        self.shared, self.private = self.request["resources"]

    def evaluate(self):
        return review(self.snapshot, self.request)

    def test_consumer_removed_without_data_loss(self):
        result = self.evaluate()
        self.assertEqual(result["mode"], "review-only")
        self.assertEqual(result["target"]["projectId"], "sample-dev-orders")
        self.assertEqual(result["target"]["ownerGroup"], "orders-engineering")
        drafts, journal = result["resources"]
        self.assertEqual(drafts["data"], "new-request")
        self.assertEqual(journal["data"], "retain")
        self.assertEqual(journal["consumers"], {"journal-api": "read-write"})
        self.assertEqual(
            journal["accessChanges"], [{"workload": "summary-reader", "from": "read", "to": None}]
        )

    def test_shared_permissions_and_replay(self):
        self.shared["consumers"]["summary-reader"] = "read"
        self.assertEqual(self.evaluate()["resources"][1]["accessChanges"], [])
        self.shared["consumers"]["summary-reader"] = "read-write"
        self.assertEqual(
            self.evaluate()["resources"][1]["accessChanges"],
            [{"workload": "summary-reader", "from": "read", "to": "read-write"}],
        )

    def test_remove_every_consumer_and_retain_data(self):
        self.shared["consumers"] = {}
        journal = self.evaluate()["resources"][1]
        self.assertEqual(journal["data"], "retain")
        self.assertEqual(len(journal["accessChanges"]), 2)
        self.assertTrue(all(item["to"] is None for item in journal["accessChanges"]))
        self.request["resources"].remove(self.shared)
        with self.assertRaisesRegex(ValueError, "Retain"):
            self.evaluate()

    def test_allowlisted_permissions(self):
        self.private["kind"] = "storage-bucket"
        self.private["consumers"]["journal-api"] = "write"
        self.evaluate()
        self.private["kind"] = "bigtable-table"
        with self.assertRaises(ValueError):
            self.evaluate()
        self.private["consumers"]["journal-api"] = "read"
        self.evaluate()
        for value in ["roles/owner", "admin", True, {"role": "editor"}, None]:
            self.private["consumers"]["journal-api"] = value
            with self.subTest(value=value), self.assertRaises(ValueError):
                self.evaluate()

    def test_exclusive_and_cross_domain_consumers(self):
        self.private["consumers"]["summary-reader"] = "read"
        with self.assertRaisesRegex(ValueError, "exclusive"):
            self.evaluate()
        self.private["consumers"] = {}
        for service in ["unregistered", "payments/reader", "*", "user@example.invalid"]:
            self.shared["consumers"] = {service: "read"}
            with self.subTest(service=service), self.assertRaises(ValueError):
                self.evaluate()
        self.shared["consumers"] = {"summary-reader": "read"}
        self.snapshot["workloads"][1]["spec"]["domain"] = "payments"
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_cannot_take_over_or_repurpose_resources(self):
        for field, value in [
            ("name", "../journal"),
            ("name", "journal"),
            ("owner", "summary-reader"),
            ("owner", "outsider"),
            ("sharing", "everyone"),
        ]:
            resource = dict(self.private, **{field: value})
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                review(self.snapshot, {"resources": [self.shared, resource]})
        current = self.snapshot["existingResources"][0]
        for field, value in [
            ("owner", "summary-reader"),
            ("kind", "storage-bucket"),
            ("sharing", "exclusive"),
        ]:
            snapshot = dict(self.snapshot, existingResources=[dict(current, **{field: value})])
            with self.subTest(field=field), self.assertRaises(ValueError):
                review(snapshot, self.request)
        del self.private["owner"]
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_unsupported_kinds_and_operator_fields(self):
        for kind in ["ComputeInstance", "Network", "CloudFunction", "IAMPolicy", "container"]:
            self.private["kind"] = kind
            with self.subTest(kind=kind), self.assertRaises(ValueError):
                self.evaluate()
        self.private["kind"] = "storage-bucket"
        for field in [
            "projectId",
            "environment",
            "domain",
            "serviceAccount",
            "roles",
            "network",
            "approved",
            "reservationOnly",
            "delete",
        ]:
            with self.subTest(field=field):
                for payload in (self.private, self.request):
                    payload[field] = "override"
                    with self.assertRaises(ValueError):
                        self.evaluate()
                    del payload[field]

    def test_registration_required(self):
        for key, value in [
            ("sourceWorkload", "ghost"),
            ("environment", "production"),
            ("projectPrefix", "../other"),
            ("domain", "other"),
            ("workloads", []),
        ]:
            with self.subTest(field=key), self.assertRaises(ValueError):
                review(dict(self.snapshot, **{key: value}), self.request)
        self.snapshot["workloads"].append(self.snapshot["workloads"][0])
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_reservation_fails_closed_without_changing_inputs(self):
        for flag in [True, "false", 0, None]:
            snapshot = dict(self.snapshot, reservationOnly=flag)
            original = deepcopy((snapshot, self.request))
            with self.subTest(flag=flag), self.assertRaisesRegex(ValueError, "Reserved"):
                review(snapshot, self.request)
            self.assertEqual((snapshot, self.request), original)
        del self.snapshot["reservationOnly"]
        with self.assertRaises(ValueError):
            self.evaluate()

    def test_duplicate_keys_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            parse("consumers: {journal-api: read, journal-api: read-write}")

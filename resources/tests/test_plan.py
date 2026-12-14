"""Offline IAM translation and access-removal checks."""

from pathlib import Path
import unittest
from unittest.mock import patch

from registry.model import EXAMPLE, read
from resources.plan import plan


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


class PlanTests(unittest.TestCase):
    def setUp(self):
        registry = patch("resources.review.ROOT", EXAMPLE)
        registry.start()
        self.addCleanup(registry.stop)
        self.registration = read(EXAMPLES / "data-registration.yaml")
        self.request = read(EXAMPLES / "data.yaml")
        self.placement = read(EXAMPLES / "placement.yaml")

    def render(self):
        return plan(self.registration, self.request, self.placement)

    def test_data_is_retained_but_removed_grants_are_not(self):
        result = self.render()
        annotation = "cnrm.cloud.google.com/deletion-policy"
        for item in result["data"]:
            self.assertEqual(item["metadata"]["annotations"][annotation], "abandon")
            self.assertEqual(item["metadata"]["namespace"], "environments")
            self.assertEqual(
                item["metadata"]["annotations"]["cnrm.cloud.google.com/project-id"],
                "sample-dev-orders",
            )
        for item in result["grants"] + result["withdraw"]:
            self.assertNotIn(annotation, item["metadata"]["annotations"])
            self.assertEqual(item["kind"], "IAMPolicyMember")
            self.assertNotEqual(item["spec"]["resourceRef"]["kind"], "Project")
            self.assertRegex(
                item["spec"]["member"],
                (
                    r"^principal://iam.googleapis.com/projects/123456789012/locations/global/"
                    r"workloadIdentityPools/sample-dev-platform\.svc\.id\.goog/subject/ns/orders/sa/"
                    r"(journal-api|summary-reader)$"
                ),
            )
        (removed,) = result["withdraw"]
        self.assertEqual(removed["spec"]["role"], "roles/storage.objectCreator")
        self.assertTrue(removed["spec"]["member"].endswith("/summary-reader"))
        (bucket,) = [item for item in result["data"] if item["kind"] == "StorageBucket"]
        self.assertTrue(bucket["spec"]["uniformBucketLevelAccess"])
        self.assertEqual(bucket["spec"]["publicAccessPrevention"], "enforced")
        self.assertEqual(removed["spec"]["resourceRef"]["name"], bucket["metadata"]["name"])
        self.assertNotIn(removed, result["grants"])
        self.assertIn(
            "roles/storage.objectViewer",
            [
                g["spec"]["role"]
                for g in result["grants"]
                if g["spec"]["member"] == removed["spec"]["member"]
            ],
        )

    def test_isolated_subscription_per_consumer(self):
        self.request["resources"][1]["consumers"]["journal-api"] = "publish-subscribe"
        result = self.render()
        roles = {
            "roles/pubsub.publisher": "PubSubTopic",
            "roles/pubsub.subscriber": "PubSubSubscription",
        }
        subscriptions = []
        for grant in result["grants"]:
            spec = grant["spec"]
            if spec["role"] in roles:
                self.assertEqual(spec["resourceRef"]["kind"], roles[spec["role"]])
                if spec["role"] == "roles/pubsub.subscriber":
                    subscriptions.append(spec["resourceRef"]["name"])
        self.assertEqual(len(set(subscriptions)), 2)
        self.registration["existingResources"] = list(self.request["resources"])
        self.request = {"resources": [dict(o, consumers={}) for o in self.request["resources"]]}
        result2 = self.render()
        self.assertEqual(result2["grants"], [])
        self.assertCountEqual(result2["withdraw"], result["grants"])
        self.assertCountEqual(
            [d["metadata"]["name"] for d in result2["retainWithoutChanges"]], subscriptions
        )
        self.assertCountEqual(result["data"], result2["data"] + result2["retainWithoutChanges"])

    def test_sql_privileges_fail_closed(self):
        result = self.render()
        (sql,) = [obj["spec"] for obj in result["data"] if obj["kind"] == "SQLDatabase"]
        self.assertEqual(sql["instanceRef"], {"name": "sample-dev-orders-sql"})
        self.assertEqual(sql["deletionPolicy"], "ABANDON")
        self.request["resources"][3]["consumers"] = {"journal-api": "read"}
        with self.assertRaisesRegex(ValueError, "database owner"):
            self.render()
        self.registration["existingResources"].append(self.request["resources"][3])
        self.request["resources"][3] = dict(self.request["resources"][3], consumers={})
        with self.assertRaisesRegex(ValueError, "database owner"):
            self.render()

    def test_bigtable_only_at_table_scope(self):
        self.request["resources"][2]["consumers"]["journal-api"] = "read"
        result = self.render()
        (table,) = [obj for obj in result["data"] if obj["kind"] == "BigtableTable"]
        self.assertEqual(table["spec"]["deletionProtection"], "true")
        (member,) = [
            obj["spec"]
            for obj in result["grants"]
            if obj["spec"]["role"].startswith("roles/bigtable.")
        ]
        self.assertEqual(member["role"], "roles/bigtable.reader")
        self.assertEqual(member["resourceRef"]["name"], table["metadata"]["name"])

    def test_reject_unverified_placement_and_reservations(self):
        for key, value in [
            ("platformProjectId", "another-platform"),
            ("domainProjectId", "another-domain"),
            ("platformProjectNumber", "../malformed"),
            ("directWorkloads", ["journal-api"]),
            ("directWorkloads", ["journal-api", "summary-reader", "foreign"]),
            ("instances", {}),
            ("instances", {"bigtable-table": "arbitrary"}),
            ("roles", ["roles/owner"]),
        ]:
            with self.subTest(key=key), self.assertRaises(ValueError):
                plan(self.registration, self.request, dict(self.placement, **{key: value}))
        self.registration["reservationOnly"] = True
        with self.assertRaisesRegex(ValueError, "Reserved"):
            self.render()

    def test_repeatable_changes_and_noncolliding_names(self):
        self.request["resources"].append(dict(self.request["resources"][0], name="a" * 63))
        self.request["resources"].append(dict(self.request["resources"][0], name="a" * 62 + "b"))
        result = self.render()
        self.assertEqual(result, self.render())
        names = [obj["metadata"]["name"] for obj in result["data"]]
        self.assertTrue(all(len(n) <= 63 for n in names))
        self.assertEqual(len(names), len(set(names)))
        self.registration["existingResources"] = self.request["resources"]
        replay = self.render()
        self.assertEqual(replay["withdraw"], [])
        self.assertEqual(replay["grants"], result["grants"])
        self.assertEqual(replay["data"], result["data"])

    def test_namespace_default_identity_cannot_receive_data(self):
        self.registration["workloads"][1]["metadata"]["name"] = "default"
        self.placement["directWorkloads"][1] = "default"
        for item in self.registration["existingResources"] + self.request["resources"]:
            if "summary-reader" in item["consumers"]:
                item["consumers"]["default"] = item["consumers"].pop("summary-reader")
        with self.assertRaisesRegex(ValueError, "dedicated Kubernetes"):
            self.render()

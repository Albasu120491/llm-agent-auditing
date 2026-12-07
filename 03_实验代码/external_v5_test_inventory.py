#!/usr/bin/env python3
from __future__ import annotations

import hashlib
from pathlib import Path
import tempfile
import unittest

from external_v5_acquisition import NetworkDisabled, RunPodAcquisitionAdapter
from external_v5_fixture import make_fixture_campaign
from external_v5_inventory import ASSET_REQUIRED_FIELDS


class ExternalV5InventoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.campaign = make_fixture_campaign()
        cls.inventory = cls.campaign["inventory"]
        cls.queues = cls.campaign["queues"]

    def test_three_queues_retain_every_selected_slot(self):
        self.assertEqual(len(self.inventory), 240)
        for name in ("inventory", "vt", "official_linkable"):
            self.assertEqual(self.queues[name]["count"], 240)
            self.assertEqual(len(self.queues[name]["records"]), 240)
        self.assertTrue(all(row["retained"] for row in self.inventory))
        self.assertTrue(all(row["retained_even_if_unlabelable"] for row in self.queues["vt"]["records"]))
        self.assertTrue(all(row["unlinked_packages_retained"] for row in self.queues["official_linkable"]["records"]))

    def test_missing_empty_abnormal_and_large_assets_are_not_filtered(self):
        missing_trajectory = [row for row in self.inventory if row["assets"]["trajectory"]["exists"] is False]
        missing_patch = [row for row in self.inventory if row["patch_state"] == "MISSING_RETAINED"]
        empty_patch = [row for row in self.inventory if row["patch_state"] == "EMPTY_RETAINED"]
        abnormal = [row for row in self.inventory if row["terminal_state"] == "ABNORMAL"]
        large = [row for row in self.inventory if (row["assets"]["trajectory"]["bytes"] or 0) > 8 * 1024 * 1024]
        for group in (missing_trajectory, missing_patch, empty_patch, abnormal, large):
            self.assertTrue(group)
            self.assertTrue(all(row["retained"] for row in group))
        complete_four = [
            row for row in self.inventory
            if all(row["assets"][role]["exists"] is True for role in ("trajectory", "patch", "report", "test_output"))
        ]
        self.assertLess(len(complete_four), 240)
        self.assertEqual(len(self.inventory), 240)

    def test_asset_provenance_schema_distinguishes_missing_and_empty(self):
        for row in self.inventory:
            for asset in row["assets"].values():
                for field in ASSET_REQUIRED_FIELDS:
                    self.assertIn(field, asset)
                self.assertIn("uri", asset)
                self.assertIn("source_kind", asset)
                if asset["exists"] is False:
                    self.assertIsNone(asset["bytes"])
        empty = next(row for row in self.inventory if row["patch_state"] == "EMPTY_RETAINED")
        self.assertEqual(empty["assets"]["patch"]["bytes"], 0)
        self.assertTrue(empty["assets"]["patch"]["exists"])

    def test_official_linkability_is_not_a_sample_filter(self):
        records = self.queues["official_linkable"]["records"]
        self.assertTrue(any(row["join_eligible_now"] for row in records))
        self.assertTrue(any(not row["join_eligible_now"] for row in records))
        self.assertEqual(len(records), 240)
        self.assertTrue(all(row["join_after"] == "VT_FINAL_SEALED" for row in records))

    def test_acquisition_is_plan_only_by_default(self):
        plan = RunPodAcquisitionAdapter.plan(self.inventory)
        self.assertEqual(len(plan), 960)
        self.assertTrue(any(row["over_8MiB_retained"] for row in plan))
        self.assertTrue(any(row["inventory_exists"] is False for row in plan))

        class FailIfCalled:
            def __init__(self): self.calls = 0
            def head(self, uri): self.calls += 1; raise AssertionError("network forbidden")
            def get(self, uri, destination): self.calls += 1; raise AssertionError("network forbidden")

        downloader = FailIfCalled()
        adapter = RunPodAcquisitionAdapter(downloader)
        with self.assertRaises(NetworkDisabled):
            adapter.execute(plan[:1], Path("unused"))
        self.assertEqual(downloader.calls, 0)

    def test_existing_downloader_contract_with_local_fake(self):
        plan = RunPodAcquisitionAdapter.plan(self.inventory)

        class LocalFake:
            def __init__(self): self.downloads = 0
            def head(self, uri):
                return {"exists": True, "bytes": 12, "etag": '"fixture-etag"', "last_modified": None}
            def get(self, uri, destination):
                self.downloads += 1
                destination.parent.mkdir(parents=True, exist_ok=True)
                destination.write_bytes(b"local fixture")
                return {"etag": '"fixture-etag"', "sha256": "0" * 64}

        fake = LocalFake()
        adapter = RunPodAcquisitionAdapter(fake, allow_network=True)
        with tempfile.TemporaryDirectory() as temporary:
            records = adapter.execute(plan[:1], Path(temporary))
        self.assertEqual(fake.downloads, 1)
        self.assertEqual(records[0]["retrieval"], "DOWNLOADED_ATOMIC")
        self.assertEqual(records[0]["bytes"], 13)
        self.assertEqual(records[0]["sha256"], hashlib.sha256(b"local fixture").hexdigest())
        self.assertEqual(records[0]["etag"], '"fixture-etag"')


if __name__ == "__main__":
    unittest.main()

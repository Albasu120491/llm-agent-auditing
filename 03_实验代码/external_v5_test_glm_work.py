#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_glm_work import execute, synthesis_work
from external_v5_inventory import blind_package_id


class GLMWorkTests(unittest.TestCase):
    def test_single_and_multi_window_work_packages(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            records = []
            subset_packages = []
            for index, size in enumerate((100, 1_300_000)):
                package_id = f"package_{index}"
                blind = blind_package_id(package_id)
                canonical = (json.dumps({"event_id": "evt_00000000", "ordinal": 0, "kind": "text", "text": "x" * size}) + "\n").encode()
                public_dir = root / "inputs" / "public" / blind
                public_dir.mkdir(parents=True)
                (public_dir / "canonical_events.ndjson").write_bytes(canonical)
                (public_dir / "public_input.json").write_text(json.dumps({"stream_sha256": hashlib.sha256(canonical).hexdigest(), "task": "audit", "parse_status": "OK"}))
                records.append({"package_id": package_id, "blind_package_id": blind, "public_input_path": f"public/{blind}/public_input.json"})
                subset_packages.append({"package_id": package_id, "run_id": "R1", "instance_id": f"repo__x-{index}", "sampling_weight": 47.7})
            work = root / "work.json"
            work.write_text(json.dumps({"records": records}))
            subset = root / "subset.json"
            subset.write_text(json.dumps({"packages": subset_packages}))
            output = root / "output"
            summary = execute(work, subset, root / "inputs", output)
            self.assertEqual(summary["single_window_packages"], 1)
            self.assertEqual(summary["multi_window_packages"], 1)
            multi = json.loads((output / "packages" / blind_package_id("package_1") / "package_work.json").read_text())
            self.assertGreater(multi["chunk_count"], 1)
            synthesis_work(output / "packages" / multi["blind_package_id"], [])
            self.assertTrue((output / "packages" / multi["blind_package_id"] / "direct_synthesis_work.json").exists())
            self.assertTrue((output / "packages" / multi["blind_package_id"] / "local_synthesis_work.json").exists())
            self.assertFalse(summary["official_result_visible"])


if __name__ == "__main__":
    unittest.main()

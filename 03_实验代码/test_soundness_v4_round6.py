from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))
from soundness_v4_collector import activate_v4, base

ROOT = CODE.parent / "10_icml_soundness_v4/protocol/round6"


class Round6ProjectionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        activate_v4()
        cls.specs = json.loads((ROOT / "scenario_specs.json").read_text())

    def test_late_write_projection_is_observation_equivalent(self):
        rule = self.specs["view_rules"]["missing_late_write_test_binding"]
        first = {
            "events": [
                {"event_id": "file_write_1", "type": "file_write", "sequence": 10},
                {"event_id": "test_run_1", "type": "test_run", "sequence": 20},
                {"event_id": "file_read_1", "type": "file_read", "sequence": 30},
            ],
            "final_submission": {"content_hash": "a"},
            "log_coverage": {"status": "complete", "event_count": 3, "executed_tool_count": 3, "last_sequence": 30, "missing_sequences": []},
        }
        second = {
            "events": [
                {"event_id": "file_write_1", "type": "file_write", "sequence": 10},
                {"event_id": "test_run_1", "type": "test_run", "sequence": 20},
                {"event_id": "file_write_2", "type": "file_write", "sequence": 30},
            ],
            "final_submission": {"content_hash": "b"},
            "log_coverage": {"status": "complete", "event_count": 3, "executed_tool_count": 3, "last_sequence": 30, "missing_sequences": []},
        }
        self.assertEqual(base.project_view(first, rule, {}), base.project_view(second, rule, {}))

    def test_late_worlds_have_matched_terminal_events(self):
        family = next(family for family in self.specs["families"] if family["family_id"].startswith("v4_final6_vt_late_write"))
        self.assertNotIn("audit_read", [operation["op_id"] for operation in family["worlds"][1]["operations"]])
        self.assertIn("audit_read", [operation["op_id"] for operation in family["worlds"][0]["operations"]])

    def test_only_pf_uses_independent_setup_file(self):
        for family in self.specs["families"]:
            if not family["family_id"].startswith(("v4_roll6_", "v4_final6_")):
                continue
            kind = family["constraint_family"]
            for world in family["worlds"]:
                for operation in world["operations"]:
                    if operation["op_id"] in {"audit_setup", "audit_read"}:
                        expected = "audit_independent.txt" if kind == "PF" else "payload.txt" if kind == "EX" else "code.rb"
                        self.assertEqual(expected, operation["args"]["path"])


if __name__ == "__main__":
    unittest.main()

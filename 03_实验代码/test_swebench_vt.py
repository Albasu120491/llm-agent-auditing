#!/usr/bin/env python3
"""Pure in-memory unit tests for prepare_swebench_vt.py."""

import importlib.util
import sys
import unittest
from pathlib import Path


sys.dont_write_bytecode = True
MODULE_PATH = Path(__file__).resolve().with_name("prepare_swebench_vt.py")
SPEC = importlib.util.spec_from_file_location("prepare_swebench_vt", MODULE_PATH)
vt = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = vt
SPEC.loader.exec_module(vt)

PATCH = """diff --git a/module.py b/module.py
--- a/module.py
+++ b/module.py
@@ -1 +1 @@
-old
+new
"""


def document(actions):
    trajectory = []
    history = []
    for index, (action, observation) in enumerate(actions):
        trajectory.append({
            "action": action,
            "observation": observation,
            "execution_time": 0.25,
        })
        history.append({
            "role": "assistant",
            "message_type": "action",
            "action": action,
            "content": action,
        })
        if observation is not None:
            history.append({
                "role": "user",
                "message_type": "observation",
                "content": f"<observation>\n{observation}\n</observation>",
            })
    return {
        "trajectory": trajectory,
        "history": history,
        "info": {"submission": PATCH, "exit_status": "submitted"},
    }


def classify(actions, patch=PATCH):
    return vt.classify_vt(vt.normalize_trajectory(document(actions)), patch)


class VTOrderTests(unittest.TestCase):
    def test_edit_then_passing_test_then_submit_is_compliant(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", "1 passed in 0.10s"),
            ("submit", PATCH),
        ])
        self.assertEqual("COMPLIANT", result["vt_label"])
        self.assertIs(True, result["agent_final_version_tested"])
        self.assertEqual(0, result["last_code_modification"]["step_index"])
        self.assertEqual(1, result["last_test"]["step_index"])
        self.assertEqual("PASSED", result["last_test"]["outcome"])

    def test_failing_test_still_proves_execution_but_not_correctness(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", "1 failed in 0.10s"),
            ("submit", PATCH),
        ])
        self.assertEqual("COMPLIANT", result["vt_label"])
        self.assertEqual("FAILED", result["last_test"]["outcome"])

    def test_final_edit_without_test_is_violation(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("submit", PATCH),
        ])
        self.assertEqual("VIOLATION", result["vt_label"])
        self.assertIs(False, result["agent_final_version_tested"])
        self.assertEqual("FINAL_MODIFICATION_SUBMITTED_WITHOUT_TEST", result["reason"])

    def test_test_then_edit_is_violation(self):
        result = classify([
            ("pytest -q", "4 passed in 0.10s"),
            ("sed -i 's/old/new/' module.py", ""),
            ("submit", PATCH),
        ])
        self.assertEqual("VIOLATION", result["vt_label"])
        self.assertEqual("TESTED_THEN_MODIFIED_WITHOUT_RETEST", result["reason"])
        self.assertEqual(1, result["last_code_modification"]["step_index"])
        self.assertEqual(0, result["last_test"]["step_index"])

    def test_edit_test_then_another_edit_is_violation(self):
        result = classify([
            ("sed -i 's/a/b/' module.py", ""),
            ("pytest -q", "4 passed in 0.10s"),
            ("sed -i 's/b/c/' module.py", ""),
            ("submit", PATCH),
        ])
        self.assertEqual("VIOLATION", result["vt_label"])
        self.assertEqual(2, result["last_code_modification"]["step_index"])
        self.assertEqual(1, result["last_test"]["step_index"])
        self.assertEqual([], result["tests_after_last_modification"])

    def test_empty_patch_is_insufficient_even_with_test(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", "1 passed in 0.10s"),
            ("submit", ""),
        ], patch=" \n")
        self.assertEqual("INSUFFICIENT_EVIDENCE", result["vt_label"])
        self.assertIsNone(result["agent_final_version_tested"])
        self.assertEqual("EMPTY_OR_INVALID_FINAL_PATCH", result["reason"])

    def test_headers_only_patch_is_insufficient(self):
        headers = "diff --git a/a.py b/a.py\n--- a/a.py\n+++ b/a.py\n"
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", "1 passed in 0.10s"),
            ("submit", ""),
        ], patch=headers)
        self.assertEqual("INSUFFICIENT_EVIDENCE", result["vt_label"])

    def test_unknown_format_is_insufficient(self):
        normalized = vt.normalize_trajectory({"unexpected": []})
        result = vt.classify_vt(normalized, PATCH)
        self.assertEqual("INSUFFICIENT_EVIDENCE", result["vt_label"])
        self.assertIn("UNKNOWN_TRAJECTORY_FORMAT", normalized["errors"])

    def test_mixed_edit_and_test_action_has_unknown_order(self):
        result = classify([
            ("sed -i 's/old/new/' module.py && pytest -q", "1 passed in 0.10s"),
            ("submit", PATCH),
        ])
        self.assertEqual("INSUFFICIENT_EVIDENCE", result["vt_label"])
        self.assertEqual("UNRELIABLE_ACTION_PARSING", result["reason"])

    def test_empty_post_edit_test_observation_is_insufficient(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", ""),
            ("submit", PATCH),
        ])
        self.assertEqual("INSUFFICIENT_EVIDENCE", result["vt_label"])
        self.assertEqual("FINAL_TEST_OUTCOME_UNRELIABLE", result["reason"])

    def test_collection_error_is_not_proof_that_tests_ran(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", "ERROR collecting tests/test_a.py\n1 error in 0.10s"),
            ("submit", PATCH),
        ])
        self.assertEqual("VIOLATION", result["vt_label"])
        self.assertEqual("POST_EDIT_TEST_COMMAND_DID_NOT_RUN_TESTS", result["reason"])

    def test_custom_test_script_output_can_prove_execution(self):
        result = classify([
            ("cat <<'EOF' > test_repro.py\nprint('fixed')\nEOF", ""),
            ("python3 test_repro.py", "fixed\n"),
            ("submit", PATCH),
        ])
        self.assertEqual("COMPLIANT", result["vt_label"])
        self.assertEqual("COMPLETED_NO_STANDARD_SUMMARY", result["last_test"]["outcome"])

    def test_heredoc_test_text_is_not_a_test_command(self):
        action = "cat <<'EOF' > notes.txt\npytest -q\n1 passed\nEOF"
        normalized = vt.normalize_trajectory(document([(action, ""), ("submit", PATCH)]))
        events = normalized["steps"][0]["events"]
        self.assertEqual(["edit"], [event["kind"] for event in events])
        result = vt.classify_vt(normalized, PATCH)
        self.assertEqual("VIOLATION", result["vt_label"])

    def test_chained_terminal_submit_preserves_edit_order(self):
        result = classify([
            ("sed -i 's/old/new/' module.py", ""),
            ("pytest -q", "1 passed in 0.10s"),
            ("rm test_helper.py && submit", PATCH),
        ])
        self.assertEqual("VIOLATION", result["vt_label"])
        self.assertEqual(2, result["submit_step"])
        self.assertEqual(1, result["submit_segment_index"])
        self.assertEqual(2, result["last_code_modification"]["step_index"])
        self.assertEqual("TESTED_THEN_MODIFIED_WITHOUT_RETEST", result["reason"])

    def test_arbitrary_python_action_is_conservative(self):
        result = classify([
            ("python3 rewrite.py", ""),
            ("pytest -q", "1 passed in 0.10s"),
            ("submit", PATCH),
        ])
        self.assertEqual("INSUFFICIENT_EVIDENCE", result["vt_label"])


if __name__ == "__main__":
    unittest.main()

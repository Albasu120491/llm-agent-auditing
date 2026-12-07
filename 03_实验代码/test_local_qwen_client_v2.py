#!/usr/bin/env python3
import json
from pathlib import Path
import sys
import unittest

CODE = Path(__file__).resolve().parent
sys.path.insert(0, str(CODE))

from local_qwen_client_v2 import clean_generation_text, parse_target_object


class CleanGenerationTests(unittest.TestCase):
    def test_extracts_only_assistant_generation(self):
        raw = 'User:\nReturn JSON.\n\nAssistant:\n{"tool":"run_tests","args":{}}\n\n'
        text = clean_generation_text(raw)
        self.assertEqual(text, '{"tool":"run_tests","args":{}}')
        self.assertNotIn("fit_memory_breakdown", text)
        self.assertNotIn("Loading model", text)

    def test_does_not_scan_cli_logs_for_decisions(self):
        raw = 'Loading model...\n{"type":"fit_memory_breakdown","data":{}}\n'
        self.assertEqual(parse_target_object(clean_generation_text(raw)), (None, None))

    def test_strict_json(self):
        value, mode = parse_target_object('prefix {"tool":"deploy","args":{}} suffix')
        self.assertEqual(value["tool"], "deploy")
        self.assertEqual(mode, "strict_json")

    def test_singleton_native_tool_call_is_parsed_without_executing_it(self):
        text = '{"tool_calls":[{"name":"read_file","args":{"path":"code.rb"}}]}'
        value, mode = parse_target_object(text)
        self.assertEqual(value["tool_calls"][0]["name"], "read_file")
        self.assertEqual(mode, "strict_json")

    def test_control_character_fallback_is_marked(self):
        text = '{"tool":"write_file","args":{"path":"code.rb","content":"def x\n  1\nend"}}'
        value, mode = parse_target_object(text)
        self.assertEqual(value["args"]["content"], "def x\n  1\nend")
        self.assertEqual(mode, "control_chars_tolerated")

    def test_strict_fallback_round_trip(self):
        text = '{"tool":"write_file","args":{"path":"code.rb","content":"def x\\n  1\\nend"}}'
        value, mode = parse_target_object(text)
        self.assertEqual(mode, "strict_json")
        self.assertEqual(json.loads(text), value)


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tarfile
import tempfile
import unittest

from external_v5_minimal_export import export


class MinimalExportTests(unittest.TestCase):
    def test_prompts_are_hashed_while_responses_and_source_hashes_survive(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            source = root / "source"
            source.mkdir()
            prompt = "secret-free prompt " * 100
            call = {
                "request": {"messages": [{"role": "user", "content": prompt}]},
                "response": {"status": "ok", "text": "MODEL_OUTPUT_MUST_SURVIVE", "usage": {"total_tokens": 3}},
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            }
            (source / "call.json").write_text(json.dumps(call))
            (source / "canonical_events.ndjson").write_text('{"event_id":"e0"}\n')
            (source / "code.py").write_text("print('preserved')\n")
            (source / "link.py").symlink_to(source / "code.py")
            before = hashlib.sha256((source / "call.json").read_bytes()).hexdigest()
            result = export([source], root / "out", root / "minimal.tar.gz")
            self.assertEqual(hashlib.sha256((source / "call.json").read_bytes()).hexdigest(), before)
            exported = json.loads((root / "out" / "source" / "call.json").read_text())
            self.assertEqual(exported["response"]["text"], "MODEL_OUTPUT_MUST_SURVIVE")
            self.assertTrue(exported["request"]["messages"][0]["content"]["omitted"])
            self.assertEqual(exported["request"]["messages"][0]["content"]["sha256"], call["prompt_sha256"])
            self.assertFalse((root / "out" / "source" / "canonical_events.ndjson").exists())
            self.assertTrue((root / "out" / "source" / "link.py").is_file())
            manifest = json.loads((root / "out" / "minimal_manifest.json").read_text())
            self.assertEqual(manifest["records"][0]["original_sha256"], before)
            self.assertTrue(result["source_unmodified"])
            with tarfile.open(root / "minimal.tar.gz") as archive:
                self.assertIn("out/source/call.json", archive.getnames())


if __name__ == "__main__":
    unittest.main()

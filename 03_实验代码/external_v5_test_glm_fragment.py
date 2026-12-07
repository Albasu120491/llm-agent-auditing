#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_glm_fragment import fragment_prompt, upgrade


class GLMFragmentTests(unittest.TestCase):
    def test_fragments_preserve_exact_prompt_and_hash(self) -> None:
        prompt = "prefix\n" + "abc123" * 15_000 + "\nsuffix"
        messages = fragment_prompt(prompt)
        fragments = []
        for message in messages[1:-1]:
            text = message["content"]
            fragment = text.split("BEGIN_EXACT_FRAGMENT\n", 1)[1].rsplit("\nEND_EXACT_FRAGMENT", 1)[0]
            fragments.append(fragment)
        self.assertEqual("".join(fragments), prompt)
        self.assertTrue(all(len(fragment) <= 40_000 for fragment in fragments))
        self.assertTrue(all(message["role"] == "user" for message in messages))

    def test_chunk_work_is_also_fragmented(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / "packages" / "BLIND_X"
            package.mkdir(parents=True)
            prompt = "z" * 50_000
            work = package / "chunk_work" / "chunk_000000.json"
            work.parent.mkdir()
            work.write_text(json.dumps({"prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}))
            summary = upgrade(root)
            self.assertEqual(summary["records"][0]["status"], "FRAGMENTED_UNCHANGED_PROMPT")
            self.assertIn("message_batches", json.loads(work.read_text()))

    def test_upgrade_does_not_modify_executed_work(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / "packages" / "BLIND_X"
            package.mkdir(parents=True)
            executed = package / "direct_work.json"
            prompt = "x" * 50_000
            executed.write_text(json.dumps({"prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest()}))
            (package / "responses").mkdir()
            (package / "responses" / "direct_work.json").write_text("{}")
            summary = upgrade(root)
            self.assertEqual(summary["records"][0]["status"], "ALREADY_EXECUTED_UNCHANGED")
            self.assertNotIn("message_batches", json.loads(executed.read_text()))


if __name__ == "__main__":
    unittest.main()

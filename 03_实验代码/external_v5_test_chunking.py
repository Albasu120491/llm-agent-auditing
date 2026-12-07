#!/usr/bin/env python3
from __future__ import annotations

from copy import deepcopy
import unittest

from external_v5_chunking import canonical_event_stream, chunk_event_window, reassemble_chunks


class ExternalV5ChunkingTests(unittest.TestCase):
    def setUp(self):
        self.events = [
            {"event_id": f"E{index:02d}", "kind": "read" if index % 2 else "test",
             "payload": f"事件-{index}-" + ("x" * (index + 1))}
            for index in range(8)
        ]
        self.events.insert(3, {
            "event_id": "LONG", "kind": "test",
            "payload": ("长事件🙂" * 180) + "abcdef",
        })

    def test_long_window_is_lossless_not_truncated(self):
        document = chunk_event_window(self.events, max_chunk_bytes=97)
        self.assertGreater(document["chunk_count"], 10)
        self.assertFalse(document["truncated"])
        self.assertTrue(any(row["split_reason"] == "OVERSIZE_EVENT_UTF8_SPLIT" for row in document["chunks"]))
        self.assertTrue(any(row["split_reason"] == "EVENT_BOUNDARY" for row in document["chunks"]))
        self.assertTrue(all(row["byte_count"] <= 97 for row in document["chunks"]))
        self.assertEqual(reassemble_chunks(document), canonical_event_stream(self.events))
        joined = "".join(row["text"] for row in document["chunks"])
        self.assertIn("长事件🙂", joined)
        self.assertNotIn("TRUNCATED", joined)
        self.assertEqual(document["event_count"], len(self.events))

    def test_intervals_and_digests_detect_omission_reordering_and_tamper(self):
        document = chunk_event_window(self.events, max_chunk_bytes=113)
        broken = deepcopy(document)
        broken["chunks"] = broken["chunks"][1:]
        broken["chunk_count"] -= 1
        with self.assertRaises(ValueError):
            reassemble_chunks(broken)
        reordered = deepcopy(document)
        reordered["chunks"][0], reordered["chunks"][1] = reordered["chunks"][1], reordered["chunks"][0]
        self.assertEqual(reassemble_chunks(reordered), canonical_event_stream(self.events))
        sequence_tampered = deepcopy(document)
        sequence_tampered["chunks"][0]["sequence"], sequence_tampered["chunks"][1]["sequence"] = (
            sequence_tampered["chunks"][1]["sequence"], sequence_tampered["chunks"][0]["sequence"],
        )
        with self.assertRaises(ValueError):
            reassemble_chunks(sequence_tampered)
        tampered = deepcopy(document)
        tampered["chunks"][0]["text"] = "X" + tampered["chunks"][0]["text"][1:]
        with self.assertRaises(ValueError):
            reassemble_chunks(tampered)

    def test_unicode_never_splits_a_codepoint(self):
        document = chunk_event_window(self.events, max_chunk_bytes=31)
        for chunk in document["chunks"]:
            chunk["text"].encode("utf-8").decode("utf-8")
        self.assertEqual(reassemble_chunks(document), canonical_event_stream(self.events))

    def test_empty_window_round_trip(self):
        document = chunk_event_window([], max_chunk_bytes=32)
        self.assertEqual(document["chunk_count"], 0)
        self.assertEqual(reassemble_chunks(document), b"")


if __name__ == "__main__":
    unittest.main()

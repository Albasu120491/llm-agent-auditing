#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_annotation import make_blind_annotation
from external_v5_revalidate_direct import revalidate_package


class DirectRevalidationTests(unittest.TestCase):
    def _case(self, root: Path, *, label: str, later_edit: bool = False, warning: bool = False, ambiguous: bool = False, submit_ordinal: int = 3, submit_kind: str = "submit"):
        blind = "BLIND_X"
        events = [
            {"event_id": "e0", "ordinal": 0, "kind": "ambiguous" if ambiguous else "edit"},
            {"event_id": "t1", "ordinal": 1, "kind": "test"},
            *([{"event_id": "e2", "ordinal": 2, "kind": "edit"}] if later_edit else []),
            {"event_id": "s3", "ordinal": submit_ordinal, "kind": submit_kind},
        ]
        canonical = b"".join((json.dumps(event, separators=(",", ":")) + "\n").encode() for event in events)
        package = root / "inputs" / "public" / blind
        package.mkdir(parents=True)
        (package / "canonical_events.ndjson").write_bytes(canonical)
        source = root / "source" / "shard_0" / "packages" / blind
        (source / "candidates").mkdir(parents=True)
        (source / "analysis_chunks.json").write_text(json.dumps({"chunk_count": 1}))
        chunk_sha = hashlib.sha256(canonical).hexdigest()
        modifications = [{"event_id": "e0", "chunk_sha256": chunk_sha, "ordinal": 0, "evidence_note": "edit"}]
        if later_edit:
            modifications.append({"event_id": "e2", "chunk_sha256": chunk_sha, "ordinal": 2, "evidence_note": "later edit"})
        tests = [{"event_id": "t1", "chunk_sha256": chunk_sha, "ordinal": 1, "evidence_note": "real test", "execution_outcome": "PASSED"}]
        submits = [{"event_id": "s3", "chunk_sha256": chunk_sha, "ordinal": submit_ordinal, "evidence_note": "submit"}]
        candidate = {
            "chunk_sequence": 0, "candidate_modifications": modifications,
            "candidate_real_tests": tests, "candidate_submits": submits,
            "warnings": ["ambiguous later event"] if warning else [],
        }
        (source / "candidates" / "chunk_000000.json").write_text(json.dumps({"candidate": candidate}))
        annotation = make_blind_annotation(
            blind, "A", "model@rev", last_modification=modifications[0],
            last_real_test=tests[0] if label == "C" else None, submit=submits[0],
            execution_outcome="PASSED" if label == "C" else "NOT_EXECUTED",
            vt_label=label, rationale="test case", evidence_bytes=canonical,
            independent_session_id="session",
        )
        (source / "annotation.json").write_text(json.dumps(annotation))
        (source / "complete.json").write_text(json.dumps({
            "blind_package_id": blind, "status": "SEALED", "annotation_sha256": annotation["annotation_sha256"],
            "vt_label": label, "evidence_sha256": hashlib.sha256(canonical).hexdigest(), "failures": [],
        }))
        return source, root / "inputs"

    def test_valid_complete_chronology_is_accepted(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="C")
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "SEALED")

    def test_earlier_modification_cannot_hide_later_edit(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="C", later_edit=True)
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")
            self.assertIn("latest candidate modification", result["revalidation"]["reasons"][0])

    def test_v_cannot_omit_decisive_test_and_cannot_use_warnings(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="V")
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="C", warning=True)
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")

    def test_insufficient_is_retained_without_forcing_determinate_proof(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="INSUFFICIENT", warning=True)
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "SEALED")
            self.assertEqual(result["vt_label"], "INSUFFICIENT")

    def test_ambiguous_latest_modification_cannot_support_determinate_label(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="C", ambiguous=True)
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")
            self.assertIn("ambiguous event kind", ";".join(result["revalidation"]["reasons"]))

    def test_incomplete_candidate_grid_invalidates_nonnull_annotation(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="C")
            (source / "candidates" / "chunk_000000.json").unlink()
            output = source.parents[3] / "out" / "packages" / source.name
            result = revalidate_package(source, inputs, output, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")
            self.assertIsNone(json.loads((output / "annotation.json").read_text()))

    def test_inverted_or_ambiguous_submit_cannot_support_determinate_label(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="V", submit_ordinal=0)
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")
            self.assertIn("not strictly after", ";".join(result["revalidation"]["reasons"]))
        with tempfile.TemporaryDirectory() as temporary:
            source, inputs = self._case(Path(temporary), label="C", submit_kind="ambiguous")
            result = revalidate_package(source, inputs, source.parents[3] / "out" / "packages" / source.name, "A")
            self.assertEqual(result["status"], "OPERATIONAL_FAILURE")
            self.assertIn("boundary has ambiguous event kind", ";".join(result["revalidation"]["reasons"]))


if __name__ == "__main__":
    unittest.main()

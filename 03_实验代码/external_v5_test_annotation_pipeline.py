#!/usr/bin/env python3
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import tempfile
import unittest

from external_v5_annotation import make_blind_annotation, make_third_model_adjudication, verify_annotation_case
from external_v5_annotation_finalize import execute as finalize
from external_v5_annotation_prepare import _annotation, execute as prepare


class AnnotationPipelineTests(unittest.TestCase):
    def test_null_annotation_is_unsealed_not_an_exception(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            package = root / "A" / "shard_0" / "packages" / "BLIND_X"
            package.mkdir(parents=True)
            (package / "annotation.json").write_text("null")
            self.assertIsNone(_annotation(root / "A", "BLIND_X", "A"))

    def test_full_240_prepare_adjudicate_finalize_order(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            input_root = root / "inputs"
            queue = []
            for index in range(240):
                blind = f"BLIND_{index:03d}"
                package_id = f"package_{index:03d}"
                events = [
                    {"event_id": "evt_00000000", "ordinal": 0, "kind": "edit"},
                    {"event_id": "evt_00000001", "ordinal": 1, "kind": "test"},
                    {"event_id": "evt_00000002", "ordinal": 2, "kind": "submit"},
                ]
                canonical = "".join(json.dumps(event, separators=(",", ":")) + "\n" for event in events).encode()
                public_dir = input_root / "public" / blind
                public_dir.mkdir(parents=True)
                (public_dir / "canonical_events.ndjson").write_bytes(canonical)
                queue.append({"blind_package_id": blind, "package_id": package_id, "public_input_path": "unused"})
                reference = {"event_id": "evt_00000001", "chunk_sha256": "a" * 64, "ordinal": 1}
                for slot, model in (("A", "model-a"), ("B", "model-b")):
                    label = "V" if index == 0 and slot == "B" else "C"
                    annotation = make_blind_annotation(
                        blind, slot, model,
                        last_modification={**reference, "event_id": "evt_00000000", "ordinal": 0},
                        last_real_test=reference, submit={**reference, "event_id": "evt_00000002", "ordinal": 2},
                        execution_outcome="PASSED", vt_label=label, rationale="synthetic ordered evidence",
                        evidence_bytes=canonical, independent_session_id=f"{slot}|{model}|{blind}",
                    )
                    shard = index // 60
                    package_dir = root / slot / f"shard_{shard}" / "packages" / blind
                    package_dir.mkdir(parents=True, exist_ok=True)
                    (package_dir / "annotation.json").write_text(json.dumps(annotation))
                    (package_dir / "complete.json").write_text(json.dumps({
                        "blind_package_id": blind, "status": "SEALED", "vt_label": label,
                        "annotation_sha256": annotation["annotation_sha256"],
                    }))
                (input_root / "vt_queue.json").write_text(json.dumps({"count": 240, "records": queue}))
            for slot in ("A", "B"):
                for shard in range(4):
                    shard_dir = root / slot / f"shard_{shard}"
                    shard_dir.mkdir(parents=True, exist_ok=True)
                    (shard_dir / "summary.json").write_text(json.dumps({
                        "complete_result_grid": True, "planned_packages": 60, "result_packages": 60,
                        "slot": slot, "shard_index": shard, "shard_count": 4,
                    }))
            preparation = root / "preparation"
            summary = prepare(root / "A", root / "B", input_root, preparation)
            self.assertEqual(summary["sealed_pairs"], 240)
            self.assertEqual(summary["agreement_cases"], 239)
            self.assertEqual(summary["disagreement_work_items"], 1)
            self.assertFalse(summary["official_reports_read"])
            records_path = root / "acquisition_records.jsonl"
            with records_path.open("w") as handle:
                for index in range(240):
                    handle.write(json.dumps({
                        "package_id": f"package_{index:03d}", "instance_id": f"repo__x-{index}",
                        "role": "report", "retrieval": "HEAD_NOT_FOUND", "uri": "missing",
                    }) + "\n")
            with self.assertRaisesRegex(ValueError, "adjudications are incomplete"):
                finalize(preparation, records_path, root / "assets", root / "final")
            work = json.loads((preparation / "adjudication_work.jsonl").read_text())
            evidence = (input_root / work["evidence_path"]).read_bytes()
            adjudication = make_third_model_adjudication(
                work["annotation_A"], work["annotation_B"], model_identity=work["third_model_identity"],
                vt_label="C", rationale="The real test is after edit and before submit.",
                evidence_bytes=evidence, independent_session_id=work["independent_session_id"],
            )
            (preparation / "adjudications").mkdir()
            (preparation / "adjudications" / f"{work['blind_package_id']}.json").write_text(json.dumps(adjudication))
            final = finalize(preparation, records_path, root / "assets", root / "final")
            self.assertEqual(final["sealed_and_official_joined_cases"], 240)
            self.assertEqual(final["vt_final_counts"], {"C": 240})
            self.assertEqual(final["official_resolved_counts"], {"None": 240})
            for path in (root / "final" / "final_cases").glob("*.json"):
                self.assertTrue(verify_annotation_case(json.loads(path.read_text()), require_official=True))


if __name__ == "__main__":
    unittest.main()

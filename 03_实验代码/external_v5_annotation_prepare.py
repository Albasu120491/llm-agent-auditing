#!/usr/bin/env python3
"""Prepare A/B agreement cases and third-model work without reading official reports."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
from typing import Any

from external_v5_annotation import make_annotation_case, raw_agreement_metrics, verify_annotation_case, verify_blind_annotation
from external_v5_registry import canonical_json, sha256_text

THIRD_MODEL_IDENTITY = "GLM-5.3@RunPodPublicEndpoint:b1dd8hy2hqo1nb"
THIRD_INSTRUCTION = """You are the third independent model adjudicator in a blind audit.
You receive two disagreeing annotations, their chunk-level candidates, and targeted
raw events. You are not human and must not use external lookup or official outcomes.
Return exactly one compact raw JSON object with keys vt_label and rationale. vt_label
is C only when a real process executed after the last code modification and before
submit/final; V only when reliable chronology proves no such execution; otherwise
INSUFFICIENT. Generated test text, model claims and patches are not execution evidence.
Failed real execution still counts. Address the disagreement and decisive chronology.
The first character must be { and the last must be }; no markdown or outside prose.
"""


def canonical_bytes(value: Any) -> bytes:
    return (canonical_json(value) + "\n").encode("utf-8")


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _load_grid(root: Path, slot: str) -> dict[str, dict[str, Any]]:
    shards = []
    for index in range(4):
        summary_path = root / f"shard_{index}" / "summary.json"
        summary = json.loads(summary_path.read_text())
        if not summary.get("complete_result_grid") or summary.get("planned_packages") != 60 or summary.get("result_packages") != 60:
            raise ValueError(f"Incomplete {slot} shard {index}")
        if summary.get("slot") != slot or summary.get("shard_index") != index or summary.get("shard_count") != 4:
            raise ValueError(f"Wrong {slot} shard identity {index}")
        shards.append(summary)
    results = {}
    for path in sorted(root.glob("shard_*/packages/*/complete.json")):
        result = json.loads(path.read_text())
        blind_id = result["blind_package_id"]
        if blind_id in results:
            raise ValueError(f"Duplicate {slot} result: {blind_id}")
        results[blind_id] = result
    if len(results) != 240:
        raise ValueError(f"{slot} requires 240 unique results, found {len(results)}")
    return results


def _usage(root: Path) -> dict[str, Any]:
    summaries = [json.loads((root / f"shard_{index}" / "summary.json").read_text()) for index in range(4)]
    usages = [summary["provider_and_synthesis_usage"] for summary in summaries if "provider_and_synthesis_usage" in summary]
    return {
        "calls": sum(usage["calls"] for usage in usages),
        "usage_complete_calls": sum(usage["usage_complete_calls"] for usage in usages),
        "usage_missing_calls": sum(usage["usage_missing_calls"] for usage in usages),
        "prompt_tokens_known_sum": sum(usage["prompt_tokens_known_sum"] for usage in usages),
        "completion_tokens_known_sum": sum(usage["completion_tokens_known_sum"] for usage in usages),
        "total_tokens_known_sum": sum(usage["total_tokens_known_sum"] for usage in usages),
        "latency_ms_known_sum": sum(usage["latency_ms_known_sum"] for usage in usages),
        "endpoint_cost_usd_known_sum": sum(usage["endpoint_cost_usd_known_sum"] for usage in usages if usage.get("endpoint_cost_usd_known_sum") is not None) if any(usage.get("endpoint_cost_usd_known_sum") is not None for usage in usages) else None,
    }


def _annotation(root: Path, blind_id: str, slot: str) -> dict[str, Any] | None:
    path = next(root.glob(f"shard_*/packages/{blind_id}/annotation.json"), None)
    if path is None:
        return None
    annotation = json.loads(path.read_text())
    if annotation is None:
        return None
    verify_blind_annotation(annotation)
    if annotation["annotator_slot"] != slot:
        raise ValueError(f"Wrong annotation slot for {blind_id}")
    return annotation


def _candidates(root: Path, blind_id: str) -> list[dict[str, Any]]:
    values = []
    for path in sorted(root.glob(f"shard_*/packages/{blind_id}/candidates/chunk_*.json")):
        record = json.loads(path.read_text())
        if record.get("candidate") is not None:
            values.append(record["candidate"])
    return values


def _targeted_events(input_root: Path, blind_id: str, annotations: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], str]:
    path = input_root / "public" / blind_id / "canonical_events.ndjson"
    data = path.read_bytes()
    events = [json.loads(line) for line in data.splitlines()]
    references = set()
    for annotation in annotations:
        for field in ("last_modification", "last_real_test", "submit"):
            reference = annotation.get(field)
            if reference:
                references.add(reference["ordinal"])
    targeted = set()
    for ordinal in references:
        targeted.update(range(max(0, ordinal - 2), min(len(events), ordinal + 3)))
    return [events[index] for index in sorted(targeted)], hashlib.sha256(data).hexdigest()


def _work_prompt(blind_id: str, a: dict[str, Any], b: dict[str, Any], candidates_a: list, candidates_b: list, events: list) -> str:
    payload = {
        "blind_package_id": blind_id,
        "annotation_A": a,
        "annotation_B": b,
        "chunk_candidates_A": candidates_a,
        "chunk_candidates_B": candidates_b,
        "targeted_raw_events": events,
        "note": "A/B labels are visible only to the third adjudicator. No official outcome is present.",
    }
    return THIRD_INSTRUCTION + "\nBEGIN_ADJUDICATION_INPUT\n" + canonical_json(payload) + "\nEND_ADJUDICATION_INPUT\n"


def execute(a_root: Path, b_root: Path, input_root: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse preparation output: {output}")
    output.mkdir(parents=True)
    queue = json.loads((input_root / "vt_queue.json").read_text())
    package_mapping = {record["blind_package_id"]: record["package_id"] for record in queue["records"]}
    if len(package_mapping) != 240:
        raise ValueError("Blind/package mapping is incomplete")
    write_json(output / "package_mapping.json", package_mapping)
    a_results = _load_grid(a_root, "A")
    b_results = _load_grid(b_root, "B")
    all_ids = sorted(set(a_results) | set(b_results))
    annotations_a = {blind_id: _annotation(a_root, blind_id, "A") for blind_id in all_ids}
    annotations_b = {blind_id: _annotation(b_root, blind_id, "B") for blind_id in all_ids}
    paired = [blind_id for blind_id in all_ids if annotations_a[blind_id] and annotations_b[blind_id]]
    agreement = raw_agreement_metrics([annotations_a[blind_id] for blind_id in paired], [annotations_b[blind_id] for blind_id in paired])
    if not paired:
        raise ValueError("No sealed A/B pairs")
    first_a = annotations_a[paired[0]]
    first_b = annotations_b[paired[0]]
    if first_a["model_identity_sha256"] == first_b["model_identity_sha256"]:
        raise ValueError("A/B model identities are not independent")
    if first_a["independent_session_id_sha256"] == first_b["independent_session_id_sha256"]:
        raise ValueError("A/B sessions are not independent")
    work_items = []
    agreement_count = 0
    for blind_id in paired:
        a, b = annotations_a[blind_id], annotations_b[blind_id]
        if a["evidence_sha256"] != b["evidence_sha256"]:
            raise ValueError(f"A/B evidence hash mismatch for {blind_id}")
        if a["vt_label"] == b["vt_label"]:
            case = make_annotation_case(a, b)
            verify_annotation_case(case)
            write_json(output / "agreement_cases" / f"{blind_id}.json", case, exclusive=True)
            agreement_count += 1
            continue
        candidates_a = _candidates(a_root, blind_id)
        candidates_b = _candidates(b_root, blind_id)
        events, evidence_sha256 = _targeted_events(input_root, blind_id, [a, b])
        if evidence_sha256 != a["evidence_sha256"]:
            raise ValueError(f"Canonical evidence mismatch for {blind_id}")
        prompt = _work_prompt(blind_id, a, b, candidates_a, candidates_b, events)
        disagreement_sha256 = sha256_text(canonical_json({"A": a["annotation_sha256"], "B": b["annotation_sha256"]}))
        work_items.append({
            "blind_package_id": blind_id,
            "third_model_identity": THIRD_MODEL_IDENTITY,
            "third_model_endpoint_id": "b1dd8hy2hqo1nb",
            "independent_session_id": f"external-v5|C|{THIRD_MODEL_IDENTITY}|{blind_id}|{disagreement_sha256}",
            "disagreement_sha256": disagreement_sha256,
            "annotation_A": a,
            "annotation_B": b,
            "evidence_path": f"public/{blind_id}/canonical_events.ndjson",
            "evidence_sha256": evidence_sha256,
            "prompt": prompt,
            "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(),
            "response_contract": {"exact_keys": ["vt_label", "rationale"], "allowed_labels": ["C", "V", "INSUFFICIENT"]},
            "official_result_visible": False,
        })
    with (output / "adjudication_work.jsonl").open("wb") as handle:
        for item in work_items:
            handle.write(canonical_bytes(item))
    operational = {
        "A": dict(sorted(Counter(result["status"] for result in a_results.values()).items())),
        "B": dict(sorted(Counter(result["status"] for result in b_results.values()).items())),
    }
    summary = {
        "schema_version": "external_v5_annotation_preparation_v1",
        "retained_slots": 240,
        "sealed_pairs": len(paired),
        "agreement_cases": agreement_count,
        "disagreement_work_items": len(work_items),
        "operational_status_by_arm": operational,
        "provider_usage_by_arm": {"A": _usage(a_root), "B": _usage(b_root)},
        "unsealed_A": sum(annotations_a[blind_id] is None for blind_id in all_ids),
        "unsealed_B": sum(annotations_b[blind_id] is None for blind_id in all_ids),
        "raw_agreement_metrics": agreement,
        "human_double_annotation": False,
        "third_model_identity": THIRD_MODEL_IDENTITY,
        "official_reports_read": False,
        "official_join_executed": False,
        "model_calls_by_preparer": 0,
        "icml_ready": False,
    }
    write_json(output / "summary.json", summary)
    hashes = {
        "summary_sha256": sha256_file(output / "summary.json"),
        "package_mapping_sha256": sha256_file(output / "package_mapping.json"),
        "adjudication_work_sha256": sha256_file(output / "adjudication_work.jsonl"),
        "agreement_case_sha256": {path.name: sha256_file(path) for path in sorted((output / "agreement_cases").glob("*.json"))},
        "official_join_executed": False,
    }
    write_json(output / "preparation_freeze.json", hashes)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--a-root", type=Path, required=True)
    parser.add_argument("--b-root", type=Path, required=True)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = execute(args.a_root, args.b_root, args.input_root, args.output)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

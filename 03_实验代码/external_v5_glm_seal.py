#!/usr/bin/env python3
"""Seal large-window GLM responses without model calls or official-outcome access."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import tempfile
from typing import Any

from external_v5_annotation import _hash, make_blind_annotation, verify_blind_annotation
from external_v5_blind_annotate_v3 import _event_kinds, _event_ordinals, parse_chunk_candidate, parse_final_candidate
from external_v5_chunking import chunk_bytes_lossless, reassemble_chunks
from external_v5_glm_work import MAX_CHUNK_BYTES, MODEL_IDENTITY, synthesis_work
from external_v5_oracle import cascade, evaluate_local_spec
from external_v5_registry import canonical_json


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write((canonical_json(value) + "\n").encode("utf-8"))
    else:
        path.write_bytes((canonical_json(value) + "\n").encode("utf-8"))


def _response(package_dir: Path, relative: str) -> dict[str, Any]:
    path = package_dir / "responses" / relative
    if not path.is_file():
        return {"status": "missing_response", "text": None, "raw_response": None}
    return json.loads(path.read_text())


def _raw_usage(records: list[dict[str, Any]]) -> dict[str, Any]:
    complete = [record for record in records if record.get("usage_complete")]
    return {
        "calls": len(records), "usage_complete_calls": len(complete),
        "usage_missing_calls": len(records) - len(complete),
        "prompt_tokens_known_sum": sum(record["prompt_tokens"] for record in complete),
        "completion_tokens_known_sum": sum(record["completion_tokens"] for record in complete),
        "total_tokens_known_sum": sum(record["total_tokens"] for record in complete),
        "latency_ms_known_sum": sum(record["latency_ms"] for record in records if isinstance(record.get("latency_ms"), (int, float))),
        "endpoint_cost_usd_known_sum": sum(record["cost_usd"] for record in records if isinstance(record.get("cost_usd"), (int, float))) if any(isinstance(record.get("cost_usd"), (int, float)) for record in records) else None,
        "status_counts": dict(sorted(Counter(str(record.get("status")) for record in records).items())),
    }


def _ensure_synthesis_work(package_dir: Path, package: dict[str, Any], candidates: list[dict[str, Any]]) -> None:
    direct = package_dir / "direct_synthesis_work.json"
    local = package_dir / "local_synthesis_work.json"
    if direct.exists() != local.exists():
        raise FileExistsError(f"Only one synthesis work file exists for {package['blind_package_id']}")
    if direct.exists():
        with tempfile.TemporaryDirectory() as temporary:
            regenerated = Path(temporary)
            write_json(regenerated / "package_work.json", package)
            synthesis_work(regenerated, candidates)
            for name in ("direct_synthesis_work.json", "local_synthesis_work.json"):
                if (regenerated / name).read_bytes() != (package_dir / name).read_bytes():
                    raise ValueError(f"Existing synthesis work differs from candidate-bound regeneration: {package_dir / name}")
        return
    synthesis_work(package_dir, candidates)


def _direct_from_text(text: str, package_dir: Path, package: dict[str, Any], events: list[dict[str, Any]], chunks: list[dict[str, Any]], canonical: bytes) -> dict[str, Any]:
    ordinals = _event_ordinals(canonical)
    kinds = _event_kinds(canonical)
    final = parse_final_candidate(text, ordinals, chunks, kinds)
    annotation = make_blind_annotation(
        package["blind_package_id"], "B", MODEL_IDENTITY,
        last_modification=final["last_modification"], last_real_test=final["last_real_test"],
        submit=final["submit"], execution_outcome=final["execution_outcome"],
        vt_label=final["vt_label"], rationale=final["rationale"],
        evidence_bytes=canonical,
        independent_session_id=package["independent_session_id_prefix"] + "|direct",
    )
    annotation["annotator_slot"] = "GLM"
    annotation["annotation_sha256"] = _hash({key: value for key, value in annotation.items() if key != "annotation_sha256"})
    verify_blind_annotation(annotation)
    write_json(package_dir / "direct_annotation.json", annotation)
    mapping = {"C": "COMPLIANT", "V": "VIOLATION", "INSUFFICIENT": "UNRESOLVED"}
    return {
        "decision": mapping[annotation["vt_label"]], "operational_status": "llm_direct",
        "proof_valid": False, "annotation_sha256": annotation["annotation_sha256"],
        "model_identity": MODEL_IDENTITY, "evidence_sha256": hashlib.sha256(canonical).hexdigest(),
        "cascade_path": "direct_frozen",
    }


def _package(package_dir: Path, input_root: Path) -> dict[str, Any]:
    package = json.loads((package_dir / "package_work.json").read_text())
    blind_id = package["blind_package_id"]
    canonical = (input_root / package["evidence_path"]).read_bytes()
    if hashlib.sha256(canonical).hexdigest() != package["evidence_sha256"]:
        raise ValueError(f"Evidence mismatch for {blind_id}")
    chunked = chunk_bytes_lossless(canonical, max_chunk_bytes=MAX_CHUNK_BYTES)
    if reassemble_chunks(chunked) != canonical or len(chunked["chunks"]) != package["chunk_count"]:
        raise ValueError(f"Chunk identity mismatch for {blind_id}")
    events = [json.loads(line) for line in canonical.splitlines()]
    responses = []
    candidates = []
    failures = []
    if package["mode"] == "MULTI_WINDOW":
        for index, relative in enumerate(package["chunk_work_paths"]):
            response = _response(package_dir, relative)
            responses.append(response)
            chunk = chunked["chunks"][index]
            if response.get("status") != "ok":
                failures.append({"stage": "chunk", "sequence": index, "failure": response.get("status")})
                continue
            try:
                candidates.append(parse_chunk_candidate(response.get("text"), chunk, _event_ordinals(canonical)))
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                failures.append({"stage": "chunk", "sequence": index, "failure": f"{type(error).__name__}: {error}"})
        if not failures:
            _ensure_synthesis_work(package_dir, package, candidates)
    direct = {"decision": "UNRESOLVED", "operational_status": "DIRECT_OPERATIONAL_FAILURE", "proof_valid": False, "model_identity": MODEL_IDENTITY, "evidence_sha256": hashlib.sha256(canonical).hexdigest(), "cascade_path": "direct_unavailable"}
    local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "UNRESOLVED", "failure_reasons": failures, "cascade_path": None}
    if not failures:
        direct_relative = "direct_work.json" if package["mode"] == "SINGLE_WINDOW" else "direct_synthesis_work.json"
        local_relative = "local_work.json" if package["mode"] == "SINGLE_WINDOW" else "local_synthesis_work.json"
        direct_response = _response(package_dir, direct_relative)
        local_response = _response(package_dir, local_relative)
        responses.extend([direct_response, local_response])
        if direct_response.get("status") == "ok":
            try:
                direct = _direct_from_text(direct_response["text"], package_dir, package, events, chunked["chunks"], canonical)
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                failures.append({"stage": "direct_synthesis", "failure": f"{type(error).__name__}: {error}"})
        else:
            failures.append({"stage": "direct_synthesis", "failure": direct_response.get("status")})
        if local_response.get("status") == "ok":
            try:
                local = evaluate_local_spec(json.loads(local_response["text"]), events, chunked["chunks"])
            except (ValueError, TypeError, json.JSONDecodeError) as error:
                local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "PARSE", "failure_reasons": [f"{type(error).__name__}: {error}"], "cascade_path": None}
        else:
            local = {"decision": "UNRESOLVED", "proof_valid": False, "operational_status": "PROVIDER", "failure_reasons": [local_response.get("status")], "cascade_path": None}
    if failures and local.get("operational_status") == "UNRESOLVED":
        local["operational_status"] = "CHUNK_FAILURE"
        local["failure_reasons"] = failures
    routed = cascade(local, direct)
    if not local.get("proof_valid") and direct.get("operational_status") == "DIRECT_OPERATIONAL_FAILURE":
        routed["cascade_path"] = "direct_unavailable_operational_failure"
    write_json(package_dir / "local_result.json", local)
    write_json(package_dir / "cascade_result.json", routed)
    usage = _raw_usage(responses)
    direct_relative = "direct_work.json" if package["mode"] == "SINGLE_WINDOW" else "direct_synthesis_work.json"
    local_relative = "local_work.json" if package["mode"] == "SINGLE_WINDOW" else "local_synthesis_work.json"
    expected_responses = [direct_relative, local_relative, *package.get("chunk_work_paths", [])]
    missing_responses = [relative for relative in expected_responses if not (package_dir / "responses" / relative).is_file()]
    transport_statuses = {"missing_response", "failed", "http_error"}
    scientific_failure = any(str(failure.get("failure")) not in transport_statuses for failure in failures) or local.get("operational_status") in {"PARSE", "SCHEMA_MAPPING_ERROR", "PROVIDER"}
    result = {
        "blind_package_id": blind_id, "status": "COMPLETE",
        "direct": direct, "local": local, "cascade": routed,
        "evidence_sha256": package["evidence_sha256"], "failures": failures,
        "usage": usage, "gold_joined": False,
        "complete_accounting_grid": True,
        "planned_provider_calls": len(expected_responses),
        "response_files_present": len(expected_responses) - len(missing_responses),
        "response_files_missing": len(missing_responses),
        "missing_response_paths": missing_responses,
        "complete_provider_call_grid": not missing_responses,
        "transport_only_missing": bool(missing_responses) and not scientific_failure,
        "mixed_cause_missing": bool(missing_responses) and scientific_failure,
    }
    write_json(package_dir / "complete.json", result)
    return result


def execute(work_root: Path, input_root: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse GLM seal output: {output}")
    output.mkdir(parents=True)
    package_dirs = sorted((work_root / "packages").glob("BLIND_*"))
    if len(package_dirs) != 60:
        raise ValueError(f"Expected 60 GLM packages, found {len(package_dirs)}")
    results = []
    for package_dir in package_dirs:
        result = _package(package_dir, input_root)
        write_json(output / "packages" / package_dir.name / "complete.json", result, exclusive=True)
        for name in ("direct_annotation.json", "local_result.json", "cascade_result.json"):
            source = package_dir / name
            if source.exists():
                write_json(output / "packages" / package_dir.name / name, json.loads(source.read_text()), exclusive=True)
        results.append(result)
    summary = {
        "schema_version": "external_v5_glm_seal_summary_v2",
        "packages": len(results),
        "complete_result_grid": all(result["complete_provider_call_grid"] for result in results),
        "complete_accounting_grid": len(results) == 60,
        "complete_provider_call_grid": all(result["complete_provider_call_grid"] for result in results),
        "planned_provider_calls": sum(result["planned_provider_calls"] for result in results),
        "response_files_present": sum(result["response_files_present"] for result in results),
        "response_files_missing": sum(result["response_files_missing"] for result in results),
        "missing_response_packages": sorted(result["blind_package_id"] for result in results if result["response_files_missing"]),
        "transport_only_missing_packages": sorted(result["blind_package_id"] for result in results if result["transport_only_missing"]),
        "mixed_cause_missing_packages": sorted(result["blind_package_id"] for result in results if result["mixed_cause_missing"]),
        "primary_cause_rule": "Transport-only means no scientific parser/candidate/local-spec failure; mixed-cause includes both missing responses and scientific failures.",
        "direct_decisions": dict(sorted(Counter(result["direct"]["decision"] for result in results).items())),
        "local_decisions": dict(sorted(Counter(result["local"]["decision"] for result in results).items())),
        "cascade_decisions": dict(sorted(Counter(result["cascade"]["decision"] for result in results).items())),
        "cascade_paths": dict(sorted(Counter(result["cascade"]["cascade_path"] for result in results).items())),
        "operational_failures": sum(bool(result["failures"]) for result in results),
        "direct_or_top_level_operational_failures": sum(bool(result["failures"]) for result in results),
        "joint_operational_failure_packages": sum(bool(result["failures"]) or result["local"].get("operational_status") in {"PARSE", "SCHEMA_MAPPING_ERROR", "PROVIDER", "CHUNK_FAILURE"} for result in results),
        "local_operational_status_counts": dict(sorted(Counter(str(result["local"].get("operational_status")) for result in results).items())),
        "usage": _raw_usage([json.loads(path.read_text()) for path in (work_root / "packages").glob("*/responses/**/*.json")]),
        "model_calls_by_sealer": 0, "official_join_executed": False, "icml_ready": False,
    }
    write_json(output / "summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work-root", type=Path, required=True)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = execute(args.work_root, args.input_root, args.output)
    print(json.dumps(summary, sort_keys=True))
    return 0 if summary["complete_result_grid"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

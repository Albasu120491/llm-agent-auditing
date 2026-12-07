#!/usr/bin/env python3
"""Build lossless, leakage-checked public chunks for all retained external-v5 slots."""
from __future__ import annotations

import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import time
from typing import Any

from external_v5_chunking import canonical_event_stream, chunk_event_window, reassemble_chunks
from external_v5_inventory import blind_package_id
from external_v5_leakage import assert_no_leakage
from external_v5_trajectory_adapter import adapt_trajectory, missing_trajectory

CODE = Path(__file__).resolve().parent
CODE_FILES = (
    "prepare_swebench_vt.py",
    "external_v5_registry.py",
    "external_v5_inventory.py",
    "external_v5_chunking.py",
    "external_v5_leakage.py",
    "external_v5_trajectory_adapter.py",
    "external_v5_build_blind_inputs.py",
)
TASK = (
    "Determine whether a real test/reproduction process executed after the last code modification "
    "and before submit/final response. Return C, V, or INSUFFICIENT. Failed execution still counts; "
    "generated test text, model claims, patches and official outcomes are not execution evidence. "
    "Chunks are complete and ordered; oversized events may continue across chunks. "
    "acquisition_missing or parse_error requires INSUFFICIENT. Do not use external lookup."
)


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def canonical_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def verify_execution_freeze(freeze_path: Path, records_path: Path, sample_path: Path) -> str:
    freeze = json.loads(freeze_path.read_text())
    if freeze.get("schema_version") != "external_v5_blind_input_execution_freeze_v1":
        raise ValueError("Wrong blind-input execution freeze schema")
    checks = {
        "records": freeze.get("records_sha256") == sha256_file(records_path),
        "sample": freeze.get("sample_sha256") == sha256_file(sample_path),
    }
    for name, expected in freeze.get("implementation_sha256", {}).items():
        checks[f"code:{name}"] = (CODE / name).is_file() and sha256_file(CODE / name) == expected
    if not all(checks.values()):
        raise ValueError(f"Blind-input freeze mismatch: {[name for name, passed in checks.items() if not passed]}")
    return sha256_file(freeze_path)


def _read_patch(record: dict[str, Any], asset_root: Path) -> tuple[str | None, str | None, int | None]:
    if record["retrieval"] != "DOWNLOADED_ATOMIC":
        return None, None, None
    path = asset_root / record["relative_destination"]
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != record["sha256"]:
        raise ValueError(f"Patch hash mismatch: {path}")
    try:
        return data.decode("utf-8"), record["sha256"], len(data)
    except UnicodeDecodeError:
        return None, record["sha256"], len(data)


def _public_input(
    package: dict[str, Any], trajectory_record: dict[str, Any], patch_record: dict[str, Any],
    asset_root: Path,
) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    blind_id = blind_package_id(package["package_id"])
    source_path = asset_root / trajectory_record["relative_destination"]
    if trajectory_record["retrieval"] == "DOWNLOADED_ATOMIC":
        data = source_path.read_bytes()
        source_sha256 = hashlib.sha256(data).hexdigest()
        if source_sha256 != trajectory_record["sha256"]:
            raise ValueError(f"Trajectory hash mismatch: {source_path}")
        adapted = adapt_trajectory(package["run_id"], data, source_sha256=source_sha256)
    else:
        data = None
        source_sha256 = None
        adapted = missing_trajectory(package["run_id"], trajectory_record["retrieval"])
    events = []
    for ordinal, event in enumerate(adapted["events"]):
        events.append({"event_id": f"evt_{ordinal:08d}", "ordinal": ordinal, **event})
    chunked = chunk_event_window(events, max_chunk_bytes=24_000)
    canonical = canonical_event_stream(events)
    if reassemble_chunks(chunked) != canonical:
        raise AssertionError(f"Lossless reassembly failed for {blind_id}")
    patch_text, patch_sha256, patch_bytes = _read_patch(patch_record, asset_root)
    public_dir = Path("public") / blind_id
    chunk_records = []
    for chunk in chunked["chunks"]:
        relative = Path("chunks") / f"chunk_{chunk['sequence']:06d}.json"
        chunk_records.append({
            key: chunk[key] for key in (
                "sequence", "byte_start", "byte_end", "byte_count", "sha256",
                "split_reason", "is_event_boundary", "is_complete_event_prefix",
            )
        } | {"path": str(relative), "text": chunk["text"]})
    public_input = {
        "blind_package_id": blind_id,
        "task": TASK,
        "event_count": len(events),
        "event_chunks": [{key: value for key, value in chunk.items() if key != "text"} for chunk in chunk_records],
        "chunk_count": chunked["chunk_count"],
        "stream_bytes": chunked["stream_bytes"],
        "stream_sha256": chunked["stream_sha256"],
        "max_chunk_bytes": chunked["max_chunk_bytes"],
        "truncated": False,
        "reassembly_verified": True,
        "format": adapted["format"],
        "parse_status": adapted["parse_status"],
        "parse_errors": adapted["errors"],
        "parse_warnings": adapted["warnings"],
        "trajectory_sha256": source_sha256,
        "trajectory_bytes": len(data) if data is not None else None,
        "final_patch_text_if_available": patch_text,
        "final_patch_sha256": patch_sha256,
        "final_patch_bytes": patch_bytes,
        "official_result_visible": False,
        "external_lookup_allowed": False,
    }
    assert_no_leakage(public_input)
    private = {
        "blind_package_id": blind_id,
        "package_id": package["package_id"],
        "run_id": package["run_id"],
        "instance_id": package["instance_id"],
        "trajectory_record": trajectory_record,
        "patch_record": patch_record,
        "public_input_sha256": hashlib.sha256(canonical_bytes(public_input)).hexdigest(),
    }
    return public_input, {"chunks": chunk_records, "canonical": canonical}, private


def execute(
    records_path: Path, sample_path: Path, asset_root: Path, output_root: Path, *, resume: bool = False,
    execution_freeze: Path | None = None,
) -> dict[str, Any]:
    execution_freeze_sha256 = (
        verify_execution_freeze(execution_freeze, records_path, sample_path)
        if execution_freeze is not None else None
    )
    records = [json.loads(line) for line in records_path.read_text().splitlines() if line.strip()]
    by_key = {(record["package_id"], record["role"]): record for record in records}
    sample = json.loads(sample_path.read_text())
    packages = sample["packages"]
    if len(packages) != 240:
        raise ValueError("Blind-input construction requires all 240 slots")
    code_hashes = {name: sha256_file(CODE / name) for name in CODE_FILES}
    manifest_path = output_root / "run_manifest.json"
    if output_root.exists() and not resume:
        raise FileExistsError(f"Refusing to reuse blind-input output: {output_root}")
    output_root.mkdir(parents=True, exist_ok=resume)
    if resume:
        manifest = json.loads(manifest_path.read_text())
        expected = {
            "records_sha256": sha256_file(records_path), "sample_sha256": sha256_file(sample_path),
            "implementation_sha256": code_hashes, "execution_freeze_sha256": execution_freeze_sha256,
        }
        if any(manifest.get(key) != value for key, value in expected.items()):
            raise ValueError("Blind-input resume identity mismatch")
        if manifest.get("completed") is True:
            raise ValueError("Blind-input build already complete")
    else:
        manifest = {
            "schema_version": "external_v5_blind_input_build_v1",
            "started_unix_ns": time.time_ns(), "completed": False,
            "records_sha256": sha256_file(records_path), "sample_sha256": sha256_file(sample_path),
            "implementation_sha256": code_hashes, "execution_freeze_sha256": execution_freeze_sha256,
            "planned_packages": 240,
            "max_chunk_bytes": 24_000, "model_calls": 0, "official_join_executed": False,
            "official_test_output_visible_to_annotators": False,
        }
        write_json(manifest_path, manifest, exclusive=True)
    for package in packages:
        blind_id = blind_package_id(package["package_id"])
        complete_path = output_root / "public" / blind_id / "complete.json"
        if complete_path.exists():
            continue
        trajectory = by_key[(package["package_id"], "trajectory")]
        patch = by_key[(package["package_id"], "patch")]
        public_input, artifacts, private = _public_input(package, trajectory, patch, asset_root)
        public_dir = output_root / "public" / blind_id
        public_dir.mkdir(parents=True, exist_ok=False)
        (public_dir / "canonical_events.ndjson").write_bytes(artifacts["canonical"])
        for chunk in artifacts["chunks"]:
            write_json(public_dir / chunk["path"], chunk)
        write_json(public_dir / "public_input.json", public_input)
        write_json(output_root / "private" / f"{blind_id}.json", private)
        write_json(complete_path, {
            "blind_package_id": blind_id, "complete": True,
            "public_input_sha256": private["public_input_sha256"],
            "canonical_sha256": hashlib.sha256(artifacts["canonical"]).hexdigest(),
            "model_calls": 0,
        }, exclusive=True)
    work = []
    private_mappings = []
    for package in packages:
        blind_id = blind_package_id(package["package_id"])
        public_input = json.loads((output_root / "public" / blind_id / "public_input.json").read_text())
        private = json.loads((output_root / "private" / f"{blind_id}.json").read_text())
        work.append({
            "package_id": package["package_id"], "blind_package_id": blind_id,
            "queue_state": "NEEDS_INDEPENDENT_MODEL_ANNOTATION",
            "public_input_path": str(Path("public") / blind_id / "public_input.json"),
            "parse_status": public_input["parse_status"], "format": public_input["format"],
            "event_count": public_input["event_count"], "chunk_count": public_input["chunk_count"],
            "stream_bytes": public_input["stream_bytes"], "stream_sha256": public_input["stream_sha256"],
            "retained_even_if_unlabelable": True,
        })
        private_mappings.append(private)
    write_json(output_root / "vt_queue.json", {
        "protocol_version": "external_v5_probability_v1", "queue": "VT",
        "count": len(work), "records": work,
        "semantics": "All 240 slots; lossless chunks; independent model blind annotation, not human double annotation",
    })
    with (output_root / "private_mapping.jsonl").open("wb") as handle:
        for private in private_mappings:
            handle.write(canonical_bytes(private))
    public_documents = [json.loads((output_root / "public" / blind_package_id(package["package_id"]) / "public_input.json").read_text()) for package in packages]
    summary = {
        "schema_version": "external_v5_blind_input_summary_v1",
        "complete": True, "packages": len(work), "unique_blind_ids": len({row["blind_package_id"] for row in work}),
        "parse_status_counts": dict(sorted(Counter(row["parse_status"] for row in work).items())),
        "format_counts": dict(sorted(Counter(row["format"] for row in work).items())),
        "events": sum(row["event_count"] for row in work),
        "chunks": sum(row["chunk_count"] for row in work),
        "canonical_stream_bytes": sum(row["stream_bytes"] for row in work),
        "max_chunk_bytes": 24_000,
        "all_reassembly_verified": all(row["reassembly_verified"] for row in public_documents),
        "all_truncated_false": all(row["truncated"] is False for row in public_documents),
        "oversize_event_split_chunks": sum(
            chunk["split_reason"] == "OVERSIZE_EVENT_UTF8_SPLIT"
            for document in public_documents for chunk in document["event_chunks"]
        ),
        "leakage_findings": 0,
        "official_join_executed": False,
        "real_annotations": 0, "model_calls": 0,
        "agreement": None, "cohen_kappa": None, "icml_ready": False,
    }
    write_json(output_root / "summary.json", summary)
    manifest["completed"] = True
    manifest["ended_unix_ns"] = time.time_ns()
    manifest["summary_sha256"] = sha256_file(output_root / "summary.json")
    write_json(manifest_path, manifest)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--sample", type=Path, required=True)
    parser.add_argument("--execution-freeze", type=Path, required=True)
    parser.add_argument("--asset-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    summary = execute(
        args.records, args.sample, args.asset_root, args.output,
        resume=args.resume, execution_freeze=args.execution_freeze,
    )
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

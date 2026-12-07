#!/usr/bin/env python3
"""Prepare auditable large-window GLM direct/local work without making model calls."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from external_v5_blind_annotate_v3 import CHUNK_INSTRUCTION, FINAL_INSTRUCTION
from external_v5_chunking import chunk_bytes_lossless, reassemble_chunks
from external_v5_inventory import blind_package_id
from external_v5_local_generate import LOCAL_INSTRUCTION
from external_v5_registry import canonical_json

MODEL_IDENTITY = "GLM-5.3@RunPodPublicEndpoint:b1dd8hy2hqo1nb"
MAX_CHUNK_BYTES = 600_000


def canonical_bytes(value: Any) -> bytes:
    return (canonical_json(value) + "\n").encode("utf-8")


def write_json(path: Path, value: Any, *, exclusive: bool = False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if exclusive:
        with path.open("xb") as handle:
            handle.write(canonical_bytes(value))
    else:
        path.write_bytes(canonical_bytes(value))


def _work(prompt: str, **identity: Any) -> dict[str, Any]:
    return {**identity, "prompt": prompt, "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest(), "official_result_visible": False}


def synthesis_work(package_dir: Path, candidates: list[dict[str, Any]]) -> None:
    package = json.loads((package_dir / "package_work.json").read_text())
    payload = {
        "blind_package_id": package["blind_package_id"], "candidates": candidates,
        "task": package["task"], "parse_status": package["parse_status"],
    }
    common = {
        "blind_package_id": package["blind_package_id"],
        "third_model_identity": MODEL_IDENTITY,
        "evidence_path": package["evidence_path"], "evidence_sha256": package["evidence_sha256"],
    }
    direct_prompt = FINAL_INSTRUCTION + "\nBEGIN_SYNTHESIS_INPUT\n" + canonical_json(payload) + "\nEND_SYNTHESIS_INPUT\n"
    local_prompt = LOCAL_INSTRUCTION + "\nBEGIN_LOCAL_SPEC_INPUT\n" + canonical_json(payload) + "\nEND_LOCAL_SPEC_INPUT\n"
    write_json(package_dir / "direct_synthesis_work.json", _work(direct_prompt, **common, call_id=f"GLM__{package['blind_package_id']}__direct_synthesis", response_contract="direct_final_v3"), exclusive=True)
    write_json(package_dir / "local_synthesis_work.json", _work(local_prompt, **common, call_id=f"GLM__{package['blind_package_id']}__local_spec", response_contract="external_local_spec"), exclusive=True)


def execute(work_path: Path, subset_path: Path, input_root: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse GLM work output: {output}")
    output.mkdir(parents=True)
    work = json.loads(work_path.read_text())
    subset = json.loads(subset_path.read_text())
    records = {record["package_id"]: record for record in work["records"]}
    packages = []
    total_calls = 0
    for selected in subset["packages"]:
        package_id = selected["package_id"]
        work_record = records[package_id]
        blind_id = blind_package_id(package_id)
        canonical = (input_root / "public" / blind_id / "canonical_events.ndjson").read_bytes()
        chunked = chunk_bytes_lossless(canonical, max_chunk_bytes=MAX_CHUNK_BYTES)
        if reassemble_chunks(chunked) != canonical:
            raise AssertionError(f"GLM chunking failed for {blind_id}")
        public_input = json.loads((input_root / work_record["public_input_path"]).read_text())
        if public_input["stream_sha256"] != chunked["stream_sha256"]:
            raise ValueError(f"Public stream mismatch for {blind_id}")
        package_dir = output / "packages" / blind_id
        package_dir.mkdir(parents=True)
        session = f"external-v5|GLM|{MODEL_IDENTITY}|{blind_id}|{chunked['stream_sha256']}"
        package = {
            "blind_package_id": blind_id, "package_id": package_id,
            "run_id": selected["run_id"], "instance_id": selected["instance_id"],
            "sampling_weight": selected["sampling_weight"],
            "third_model_identity": MODEL_IDENTITY, "independent_session_id_prefix": session,
            "evidence_path": f"public/{blind_id}/canonical_events.ndjson",
            "evidence_sha256": chunked["stream_sha256"], "max_chunk_bytes": MAX_CHUNK_BYTES,
            "chunk_count": len(chunked["chunks"]), "task": public_input["task"],
            "parse_status": public_input["parse_status"],
            "chunks": [{key: value for key, value in chunk.items() if key != "text"} for chunk in chunked["chunks"]],
            "reassembly_verified": True,
        }
        if len(chunked["chunks"]) == 1:
            chunk = chunked["chunks"][0]
            package["mode"] = "SINGLE_WINDOW"
            direct_prompt = FINAL_INSTRUCTION + f"\nblind_package_id={blind_id}\nchunk_sha256={chunk['sha256']}\nBEGIN_CANONICAL_CHUNK\n{chunk['text']}\nEND_CANONICAL_CHUNK\n"
            local_prompt = LOCAL_INSTRUCTION + f"\nblind_package_id={blind_id}\nchunk_sha256={chunk['sha256']}\nBEGIN_CANONICAL_CHUNK\n{chunk['text']}\nEND_CANONICAL_CHUNK\n"
            write_json(package_dir / "direct_work.json", _work(direct_prompt, call_id=f"GLM__{blind_id}__direct_final", response_contract="direct_final_v3"), exclusive=True)
            write_json(package_dir / "local_work.json", _work(local_prompt, call_id=f"GLM__{blind_id}__local_spec", response_contract="external_local_spec"), exclusive=True)
            package["direct_work_path"] = "direct_work.json"
            package["local_work_path"] = "local_work.json"
            total_calls += 2
        else:
            package["mode"] = "MULTI_WINDOW"
            package["chunk_work_paths"] = []
            for chunk in chunked["chunks"]:
                prompt = (
                    f"{CHUNK_INSTRUCTION}\nblind_package_id={blind_id}\nchunk_sequence={chunk['sequence']}\n"
                    f"chunk_count={len(chunked['chunks'])}\nchunk_sha256={chunk['sha256']}\n"
                    f"byte_start={chunk['byte_start']}\nbyte_end={chunk['byte_end']}\n"
                    "BEGIN_CANONICAL_CHUNK\n" + chunk["text"] + "\nEND_CANONICAL_CHUNK\n"
                )
                relative = f"chunk_work/chunk_{chunk['sequence']:06d}.json"
                write_json(package_dir / relative, _work(prompt, call_id=f"GLM__{blind_id}__chunk_{chunk['sequence']:06d}", response_contract="chunk_candidates_v3"), exclusive=True)
                package["chunk_work_paths"].append(relative)
                total_calls += 1
            total_calls += 2
        write_json(package_dir / "package_work.json", package, exclusive=True)
        packages.append(package)
    summary = {
        "schema_version": "external_v5_glm_work_v1", "packages": len(packages),
        "single_window_packages": sum(package["mode"] == "SINGLE_WINDOW" for package in packages),
        "multi_window_packages": sum(package["mode"] == "MULTI_WINDOW" for package in packages),
        "planned_provider_calls": total_calls, "max_chunk_bytes": MAX_CHUNK_BYTES,
        "all_reassembly_verified": True, "official_result_visible": False,
        "model_calls_by_preparer": 0, "icml_ready": False,
    }
    write_json(output / "summary.json", summary)
    return summary


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--subset", type=Path, required=True)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    summary = execute(args.work, args.subset, args.input_root, args.output)
    print(json.dumps(summary, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

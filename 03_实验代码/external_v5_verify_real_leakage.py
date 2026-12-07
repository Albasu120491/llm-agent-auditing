#!/usr/bin/env python3
"""Scan actual canonical events and every supplied model work/request prompt."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from external_v5_leakage import leakage_findings
from external_v5_registry import canonical_json

FORBIDDEN_TEXT_MARKERS = (
    '"official_resolved"', '"official_result"', '"official_report"',
    '"gold_label"', '"expected_decision"', '"actual_execution_label"',
)


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical_json(value) + "\n", encoding="utf-8")


def _text_findings(path: Path, text: str) -> list[dict[str, Any]]:
    findings = []
    if "ALBA_GOLD_CANARY_" in text:
        findings.append({"source": str(path), "rule": "GOLD_CANARY"})
    for marker in FORBIDDEN_TEXT_MARKERS:
        if marker in text:
            findings.append({"source": str(path), "rule": f"FORBIDDEN_TEXT:{marker}"})
    return findings


def _work_prompt(path: Path, work: dict[str, Any]) -> tuple[list[dict[str, Any]], int]:
    prompt = work.get("prompt")
    if not isinstance(prompt, str) or not prompt:
        return [{"source": str(path), "rule": "MISSING_WORK_PROMPT"}], 0
    findings = _text_findings(path, prompt)
    if hashlib.sha256(prompt.encode("utf-8")).hexdigest() != work.get("prompt_sha256"):
        findings.append({"source": str(path), "rule": "PROMPT_SHA256_MISMATCH"})
    batches = work.get("message_batches")
    if batches is not None:
        if hashlib.sha256(canonical_json(batches).encode()).hexdigest() != work.get("message_batches_sha256"):
            findings.append({"source": str(path), "rule": "MESSAGE_BATCHES_SHA256_MISMATCH"})
        fragments = []
        for index, message in enumerate(batches[1:-1], start=1):
            content = message.get("content", "") if isinstance(message, dict) else ""
            if "BEGIN_EXACT_FRAGMENT\n" not in content or "\nEND_EXACT_FRAGMENT" not in content:
                findings.append({"source": str(path), "rule": f"MALFORMED_FRAGMENT:{index}"})
                continue
            fragment = content.split("BEGIN_EXACT_FRAGMENT\n", 1)[1].rsplit("\nEND_EXACT_FRAGMENT", 1)[0]
            expected = content.split("fragment_sha256=", 1)[1].split("\n", 1)[0] if "fragment_sha256=" in content else None
            if expected != hashlib.sha256(fragment.encode()).hexdigest():
                findings.append({"source": str(path), "rule": f"FRAGMENT_SHA256_MISMATCH:{index}"})
            fragments.append(fragment)
        if "".join(fragments) != prompt:
            findings.append({"source": str(path), "rule": "FRAGMENT_REASSEMBLY_MISMATCH"})
    return findings, len(prompt.encode("utf-8"))


def execute(input_root: Path, annotation_roots: list[Path], work_roots: list[Path], output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite real leakage report: {output}")
    findings = []
    canonical_files = sorted((input_root / "public").glob("BLIND_*/canonical_events.ndjson"))
    if len(canonical_files) != 240:
        raise ValueError(f"Expected 240 canonical streams, found {len(canonical_files)}")
    event_count = 0
    byte_count = 0
    for path in canonical_files:
        data = path.read_bytes()
        byte_count += len(data)
        for line_number, line in enumerate(data.splitlines(), start=1):
            event = json.loads(line)
            event_count += 1
            for finding in leakage_findings(event):
                findings.append({"source": str(path), "line": line_number, **finding})
    call_count = 0
    prompt_bytes = 0
    for root in annotation_roots:
        paths = set(root.glob("shard_*/packages/*/calls/*.json"))
        paths |= set(root.glob("packages/*/calls/*.json"))
        paths |= set(root.glob("shard_*/packages/*/local_generation.json"))
        paths |= set(root.glob("packages/*/local_generation.json"))
        for path in sorted(paths):
            record = json.loads(path.read_text())
            messages = record.get("request", {}).get("messages", [])
            if not messages:
                findings.append({"source": str(path), "rule": "MISSING_REQUEST_MESSAGES"})
                continue
            for message in messages:
                content = message.get("content") if isinstance(message, dict) else None
                if not isinstance(content, str) or not content:
                    findings.append({"source": str(path), "rule": "MISSING_MESSAGE_CONTENT"})
                else:
                    findings.extend(_text_findings(path, content))
                    prompt_bytes += len(content.encode("utf-8"))
            if len(messages) == 1 and isinstance(messages[0].get("content"), str):
                content = messages[0]["content"]
                if hashlib.sha256(content.encode("utf-8")).hexdigest() != record.get("prompt_sha256"):
                    findings.append({"source": str(path), "rule": "PROMPT_SHA256_MISMATCH"})
            call_count += 1
    work_count = 0
    work_bytes = 0
    for root in work_roots:
        paths = sorted(set(root.glob("**/*work.json")) | set(root.glob("**/chunk_*.json")))
        for path in paths:
            if "responses" in path.parts or path.name == "package_work.json" or path.name.startswith("._"):
                continue
            work = json.loads(path.read_text())
            new_findings, count = _work_prompt(path, work)
            findings.extend(new_findings)
            work_bytes += count
            work_count += 1
    if not annotation_roots and not work_roots:
        findings.append({"rule": "NO_PROMPT_ROOTS_SUPPLIED"})
    if call_count + work_count == 0:
        findings.append({"rule": "NO_PROMPT_SOURCES_DISCOVERED"})
    report = {
        "schema_version": "external_v5_real_input_leakage_verification_v3",
        "request_schema_contract_scan": "excluded_output_contract_keys_not_evidence",
        "canonical_packages": len(canonical_files),
        "canonical_events": event_count,
        "canonical_bytes": byte_count,
        "annotation_roots": [str(root) for root in annotation_roots],
        "work_roots": [str(root) for root in work_roots],
        "model_call_requests_scanned": call_count,
        "work_prompt_files_scanned": work_count,
        "single_message_prompt_bytes": prompt_bytes,
        "work_prompt_bytes": work_bytes,
        "findings": findings,
        "finding_count": len(findings),
        "passed": not findings,
        "private_value_reuse_check": "not_measured_no_private_documents_supplied",
        "scope": "Canonical objects plus all supplied direct/local/work prompt files, prompt hashes, fragment reassembly and explicit official/gold text markers. response_format/output-contract keys are not treated as evidence. No official reports or gold files are read; absence of findings is not proof against all semantic leakage.",
        "official_reports_read": False,
        "icml_ready": False,
    }
    write_json(output, report)
    return report


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input-root", type=Path, required=True)
    parser.add_argument("--annotation-root", type=Path, action="append", default=[])
    parser.add_argument("--work-root", type=Path, action="append", default=[])
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    report = execute(args.input_root, args.annotation_root, args.work_root, args.output)
    print(json.dumps({"passed": report["passed"], "finding_count": report["finding_count"], "canonical_events": report["canonical_events"], "model_call_requests_scanned": report["model_call_requests_scanned"], "work_prompt_files_scanned": report["work_prompt_files_scanned"]}, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

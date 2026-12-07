#!/usr/bin/env python3
"""Verify chunked minimal evidence downloads and safely inspect their manifests."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import tarfile
from typing import Any

from external_v5_registry import canonical_json

SECRET_PATTERNS = {
    "private_key": re.compile(rb"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "bearer_token": re.compile(rb"Bearer\s+[A-Za-z0-9_\-\.=]{20,}"),
    "openai_style_key": re.compile(rb"\bsk-[A-Za-z0-9_\-]{20,}"),
}


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical_json(value) + "\n", encoding="utf-8")


def reassemble(chunk_dir: Path, output: Path, *, count: int, expected_bytes: int, expected_sha256: str, suffix: str = "", digits: int = 3) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite archive: {output}")
    chunks = [chunk_dir / f"chunk_{index:0{digits}d}{suffix}" for index in range(count)]
    missing = [str(path) for path in chunks if not path.is_file()]
    if missing:
        raise FileNotFoundError(f"Missing chunks: {missing[:10]}")
    unexpected = sorted(path.name for path in chunk_dir.glob("chunk_*") if path.name not in {path.name for path in chunks})
    if unexpected:
        raise ValueError(f"Unexpected chunks: {unexpected}")
    output.parent.mkdir(parents=True, exist_ok=True)
    digest = hashlib.sha256()
    total = 0
    with output.open("xb") as handle:
        for path in chunks:
            data = path.read_bytes()
            handle.write(data)
            digest.update(data)
            total += len(data)
    if total != expected_bytes or digest.hexdigest() != expected_sha256:
        raise ValueError(f"Archive identity mismatch: bytes={total}, sha256={digest.hexdigest()}")
    return {"archive": str(output), "bytes": total, "sha256": expected_sha256, "chunks": count}


def safe_extract(archive: Path, output: Path) -> None:
    if output.exists():
        raise FileExistsError(f"Refusing to reuse extraction directory: {output}")
    output.mkdir(parents=True)
    with tarfile.open(archive, "r:gz") as handle:
        for member in handle.getmembers():
            path = Path(member.name)
            if path.is_absolute() or ".." in path.parts or not (member.isfile() or member.isdir()):
                raise ValueError(f"Unsafe archive member: {member.name}")
            target = output.joinpath(*path.parts)
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with handle.extractfile(member) as source, target.open("xb") as destination:
                if source is None:
                    raise ValueError(f"Cannot read archive member: {member.name}")
                while block := source.read(1024 * 1024):
                    destination.write(block)


def verify_manifest(extract_root: Path) -> dict[str, Any]:
    manifests = list(extract_root.glob("*/minimal_manifest.json"))
    if len(manifests) != 1:
        raise ValueError(f"Expected one minimal manifest, found {len(manifests)}")
    manifest = json.loads(manifests[0].read_text())
    if manifest.get("source_unmodified") is not True:
        raise ValueError("Manifest does not assert unmodified sources")
    mismatches = []
    archive_root = manifests[0].parent
    for record in manifest["records"]:
        expected = record.get("export_sha256")
        if expected is None:
            continue
        path = archive_root / record["export"]
        if not path.is_file() or sha256_file(path) != expected:
            mismatches.append(record["export"])
    if mismatches:
        raise ValueError(f"Exported-file hash mismatches: {mismatches[:10]}")
    response_bearing = 0
    usage_bearing = 0
    for path in extract_root.rglob("*.json"):
        if path == manifests[0]:
            continue
        try:
            value = json.loads(path.read_text())
        except (UnicodeDecodeError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            response = value.get("response")
            if isinstance(response, dict) and isinstance(response.get("text"), str):
                response_bearing += 1
            if isinstance(response, dict) and (response.get("usage_complete") is True or isinstance(response.get("usage"), dict)):
                usage_bearing += 1
            if value.get("usage_complete") is True:
                usage_bearing += 1
    return {
        "manifest": str(manifests[0]),
        "source_records": len(manifest["records"]),
        "exported_hash_records_verified": sum(record.get("export_sha256") is not None for record in manifest["records"]),
        "canonical_omissions": sum(record["action"] == "OMIT_RECONSTRUCTIBLE_CANONICAL" for record in manifest["records"]),
        "response_bearing_records": response_bearing,
        "usage_bearing_records": usage_bearing,
        "all_exported_hashes_match": True,
    }


def secret_scan(root: Path) -> list[dict[str, Any]]:
    findings = []
    for path in sorted(root.rglob("*")):
        if not path.is_file():
            continue
        data = path.read_bytes()
        for name, pattern in SECRET_PATTERNS.items():
            match = pattern.search(data)
            if match:
                findings.append({"path": str(path.relative_to(root)), "type": name, "offset": match.start()})
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chunk-dir", type=Path, required=True)
    parser.add_argument("--chunks", type=int, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--expected-bytes", type=int, required=True)
    parser.add_argument("--expected-sha256", required=True)
    parser.add_argument("--suffix", default="")
    parser.add_argument("--digits", type=int, default=3)
    parser.add_argument("--extract-root", type=Path, required=True)
    parser.add_argument("--report", type=Path, required=True)
    args = parser.parse_args()
    identity = reassemble(args.chunk_dir, args.archive, count=args.chunks, expected_bytes=args.expected_bytes, expected_sha256=args.expected_sha256, suffix=args.suffix, digits=args.digits)
    safe_extract(args.archive, args.extract_root)
    manifest = verify_manifest(args.extract_root)
    findings = secret_scan(args.extract_root)
    report = {
        "schema_version": "external_v5_download_verification_v1",
        **identity, "manifest_verification": manifest,
        "secret_findings": findings, "secret_finding_count": len(findings),
        "passed": not findings,
        "no_code_executed_from_download": True,
    }
    write_json(args.report, report)
    print(json.dumps({"passed": report["passed"], "archive": identity, "manifest": manifest, "secret_finding_count": len(findings)}, sort_keys=True))
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

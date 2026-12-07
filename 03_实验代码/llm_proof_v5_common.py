#!/usr/bin/env python3
"""Shared, dependency-free utilities for the fresh LLM proof v5 campaign."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import tempfile
from typing import Any, Iterable, Mapping

CODE = Path(__file__).resolve().parent
RESEARCH_ROOT = CODE.parent
CAMPAIGN_ROOT = RESEARCH_ROOT / "15_icml_completion" / "llm_proof"
PROTOCOL_VERSION = "icml_completion_llm_proof_v5"
METHODS = ("direct", "local", "cascade")
DEFINITIVE = {"COMPLIANT", "VIOLATION"}
UNRESOLVED = {"UNRESOLVED", "INSUFFICIENT_EVIDENCE"}
FAILURE_STATUSES = {
    "PROVIDER",
    "PARSE",
    "SCHEMA",
    "INVALID",
    "U",
    "INVALID_PROOF",
    "EXTRACTION_FAILURE",
    "SCHEMA_MAPPING_ERROR",
}


def canonical_bytes(value: Any) -> bytes:
    """Canonical visible/prompt bytes; key order and whitespace are explicit."""
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def sha256_bytes(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def canonical_sha256(value: Any) -> str:
    return sha256_bytes(canonical_bytes(value))


def sha256_file(path: str | Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _no_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def _reject_constant(value: str) -> None:
    raise ValueError(f"non-finite JSON number: {value}")


def strict_json_loads(text: str) -> Any:
    """Parse one complete JSON value, rejecting duplicates and NaN/Infinity."""
    if not isinstance(text, str):
        raise TypeError("JSON input must be text")
    if "\x00" in text:
        raise ValueError("NUL is not accepted in model JSON")
    return json.loads(
        text,
        object_pairs_hook=_no_duplicate_keys,
        parse_constant=_reject_constant,
    )


def read_json(path: str | Path) -> Any:
    return strict_json_loads(Path(path).read_text(encoding="utf-8"))


def json_text(value: Any) -> str:
    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
    ) + "\n"


def atomic_write_bytes(path: str | Path, content: bytes, *, overwrite: bool = True) -> None:
    """Write a complete artifact without exposing a partial file."""
    destination = Path(path)
    destination.parent.mkdir(parents=True, exist_ok=True)
    if destination.exists() and not overwrite:
        raise FileExistsError(f"Refusing to overwrite frozen artifact: {destination}")
    fd, temporary_name = tempfile.mkstemp(prefix=".v5-", dir=destination.parent)
    temporary = Path(temporary_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())
        if destination.exists() and not overwrite:
            raise FileExistsError(f"Refusing to overwrite frozen artifact: {destination}")
        os.replace(temporary, destination)
    finally:
        if temporary.exists():
            temporary.unlink()


def write_json(path: str | Path, value: Any, *, overwrite: bool = True) -> None:
    atomic_write_bytes(path, json_text(value).encode("utf-8"), overwrite=overwrite)


def write_jsonl(path: str | Path, records: Iterable[Mapping[str, Any]], *, overwrite: bool = True) -> None:
    payload = b"".join(canonical_bytes(record) + b"\n" for record in records)
    atomic_write_bytes(path, payload, overwrite=overwrite)


def read_jsonl(path: str | Path) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    with Path(path).open("r", encoding="utf-8") as handle:
        for line_number, line in enumerate(handle, 1):
            if not line.strip():
                continue
            value = strict_json_loads(line)
            if not isinstance(value, dict):
                raise ValueError(f"{path}:{line_number}: expected an object")
            records.append(value)
    return records


def package_records(path: str | Path) -> list[dict[str, Any]]:
    value = read_json(path)
    if isinstance(value, Mapping):
        value = value.get("packages")
    if not isinstance(value, list) or not all(isinstance(item, dict) for item in value):
        raise ValueError(f"Expected a package array: {path}")
    return value


def visible_hash(package: Mapping[str, Any]) -> str:
    return canonical_sha256(package["input"]["visible_evidence"])


def safe_label(value: str) -> str:
    label = re.sub(r"[^A-Za-z0-9_.-]+", "_", value).strip("._")
    if not label:
        raise ValueError("Empty safe label")
    return label[:120]


def file_hashes(paths: Iterable[str | Path]) -> dict[str, str]:
    return {str(Path(path).name): sha256_file(path) for path in sorted((Path(p) for p in paths), key=lambda p: p.name)}


def require_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError(f"{name} must be an object")
    return value


def ratio(numerator: float, denominator: float) -> float | None:
    return numerator / denominator if denominator else None


def percentile(values: list[float], probability: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = int(len(ordered) * probability)
    return ordered[min(len(ordered) - 1, index)]

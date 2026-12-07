#!/usr/bin/env python3
"""Export response-complete minimal reproducibility evidence without modifying sources."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tarfile
from typing import Any

from external_v5_registry import canonical_json


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def descriptor(data: str) -> dict[str, Any]:
    raw = data.encode("utf-8")
    return {"omitted": True, "utf8_bytes": len(raw), "sha256": hashlib.sha256(raw).hexdigest()}


def write_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(canonical_json(value) + "\n", encoding="utf-8")


def transform_json(path: Path, value: Any) -> Any:
    if isinstance(value, dict) and isinstance(value.get("request"), dict):
        value = dict(value)
        request = json.loads(canonical_json(value["request"]))
        messages = request.get("messages")
        if isinstance(messages, list):
            for message in messages:
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    message["content"] = descriptor(message["content"])
        value["request"] = request
        value["minimal_export"] = {"request_prompt_omitted": True, "response_preserved": True}
        return value
    if isinstance(value, dict) and isinstance(value.get("prompt"), str) and isinstance(value.get("prompt_sha256"), str):
        value = dict(value)
        if hashlib.sha256(value["prompt"].encode()).hexdigest() != value["prompt_sha256"]:
            raise ValueError(f"Prompt hash mismatch: {path}")
        value["prompt"] = descriptor(value["prompt"])
        batches = value.get("message_batches")
        if isinstance(batches, list):
            for message in batches:
                if isinstance(message, dict) and isinstance(message.get("content"), str):
                    message["content"] = descriptor(message["content"])
        value["minimal_export"] = {"input_prompt_omitted": True, "work_hashes_preserved": True}
        return value
    if isinstance(value, dict) and isinstance(value.get("text"), str) and isinstance(value.get("sha256"), str):
        value = dict(value)
        if hashlib.sha256(value["text"].encode()).hexdigest() != value["sha256"]:
            raise ValueError(f"Chunk hash mismatch: {path}")
        value["text"] = descriptor(value["text"])
        value["minimal_export"] = {"reconstructible_chunk_text_omitted": True}
        return value
    return value


def export(sources: list[Path], output: Path, archive: Path) -> dict[str, Any]:
    if output.exists() or archive.exists():
        raise FileExistsError("Refusing to reuse minimal export output")
    output.mkdir(parents=True)
    records = []
    for source in sources:
        if not source.is_dir():
            raise FileNotFoundError(source)
        for path in sorted(source.rglob("*")):
            if not path.is_file():
                continue
            relative = path.relative_to(source)
            if any(part in {"__pycache__", ".git"} for part in relative.parts) or path.suffix in {".pyc", ".pid", ".b64", ".tar", ".gz"}:
                continue
            original_sha256 = sha256_file(path)
            exported_relative = Path(source.name) / relative
            base = {"source": str(path), "export": str(exported_relative), "original_sha256": original_sha256}
            if path.is_symlink():
                base["source_link_target"] = os.readlink(path)
            if path.name == "canonical_events.ndjson":
                records.append({**base, "action": "OMIT_RECONSTRUCTIBLE_CANONICAL", "bytes": path.stat().st_size})
                continue
            if path.suffix == ".json":
                try:
                    value = json.loads(path.read_text())
                except (UnicodeDecodeError, json.JSONDecodeError):
                    value = None
                if value is not None:
                    transformed = transform_json(path, value)
                    target = output / exported_relative
                    write_json(target, transformed)
                    records.append({**base, "action": "JSON_WITH_INPUT_PROMPTS_OMITTED" if transformed != value else "JSON_PRESERVED", "export_sha256": sha256_file(target)})
                    continue
            if path.suffix == ".jsonl":
                rows = []
                transformed_any = False
                for line in path.read_text().splitlines():
                    if not line.strip():
                        continue
                    value = json.loads(line)
                    transformed = transform_json(path, value)
                    transformed_any |= transformed != value
                    rows.append(canonical_json(transformed))
                target = output / exported_relative
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text("\n".join(rows) + ("\n" if rows else ""))
                records.append({**base, "action": "JSONL_WITH_INPUT_PROMPTS_OMITTED" if transformed_any else "JSONL_PRESERVED", "export_sha256": sha256_file(target)})
                continue
            target = output / exported_relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(path.read_bytes())
            records.append({**base, "action": "BYTES_PRESERVED", "export_sha256": sha256_file(target)})
    manifest = {
        "schema_version": "external_v5_minimal_reproducibility_export_v1",
        "source_unmodified": True,
        "source_file_count": len(records),
        "exported_file_count": sum(record.get("export_sha256") is not None for record in records),
        "records": records,
        "reconstruction_contract": "All model responses/usage/annotations and original source hashes are preserved. Only prompt/canonical/chunk text reproducible from public assets and frozen code is omitted and replaced by UTF-8 byte counts and SHA256 descriptors.",
        "api_keys_or_secrets_intentionally_included": False,
        "official_outcome_content_added": False,
    }
    write_json(output / "minimal_manifest.json", manifest)
    with tarfile.open(archive, "w:gz") as handle:
        handle.add(output, arcname=output.name, recursive=True)
    result = {
        "source_files": len(records),
        "exported_files": manifest["exported_file_count"],
        "archive": str(archive),
        "archive_bytes": archive.stat().st_size,
        "archive_sha256": sha256_file(archive),
        "source_unmodified": True,
    }
    write_json(output.parent / f"{archive.name}.export_summary.json", result)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, action="append", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--archive", type=Path, required=True)
    args = parser.parse_args()
    result = export(args.source, args.output, args.archive)
    print(json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

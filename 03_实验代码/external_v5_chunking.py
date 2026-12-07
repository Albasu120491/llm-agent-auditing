#!/usr/bin/env python3
"""Lossless event-window chunking with event boundaries and UTF-8 safety."""
from __future__ import annotations

import hashlib
from bisect import bisect_right
from typing import Any, Iterable, Mapping

from external_v5_registry import canonical_json


def canonical_event_stream(events: Iterable[Mapping[str, Any]]) -> bytes:
    """Canonical NDJSON is the reversible representation used by chunk hashes."""
    return b"".join((canonical_json(dict(event)) + "\n").encode("utf-8") for event in events)


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _safe_utf8_end(data: bytes, start: int, proposed: int) -> int:
    if proposed >= len(data):
        return len(data)
    end = proposed
    # A continuation at data[end] means the slice would split its code point.
    while end > start and (data[end] & 0xC0) == 0x80:
        end -= 1
    if end == start:
        raise ValueError("max_chunk_bytes is too small for one UTF-8 code point")
    return end


def chunk_bytes_lossless(data: bytes, max_chunk_bytes: int = 256 * 1024) -> dict[str, Any]:
    """Cover [0,len(data)) exactly once, preferring NDJSON event boundaries.

    Oversized events are continued in later chunks at safe UTF-8 boundaries; they
    are never dropped or replaced by a truncation marker. Reassembly checks every
    interval and digest, making silent omission or reordering detectable.
    """
    if not isinstance(max_chunk_bytes, int) or max_chunk_bytes < 4:
        raise ValueError("max_chunk_bytes must be an integer >= 4")
    boundary_list = [index + 1 for index, byte in enumerate(data) if byte == 0x0A]
    boundaries = set(boundary_list)
    chunks = []
    start = 0
    while start < len(data):
        proposed = min(len(data), start + max_chunk_bytes)
        candidate_index = bisect_right(boundary_list, proposed) - 1
        if candidate_index >= 0 and boundary_list[candidate_index] > start:
            end = boundary_list[candidate_index]
            reason = "EVENT_BOUNDARY"
        else:
            end = _safe_utf8_end(data, start, proposed)
            reason = "OVERSIZE_EVENT_UTF8_SPLIT"
        if end == len(data):
            reason = "END_OF_STREAM" if not chunks or chunks[-1]["byte_end"] != end else reason
        payload = data[start:end]
        if not payload:
            raise AssertionError("Chunker made no progress")
        chunks.append({
            "sequence": len(chunks), "byte_start": start, "byte_end": end,
            "byte_count": len(payload), "text": payload.decode("utf-8"),
            "sha256": _sha256(payload), "split_reason": reason,
            "is_event_boundary": end in boundaries,
            "is_complete_event_prefix": start in boundaries or start == 0,
        })
        start = end
    return {
        "format": "canonical-ndjson-lossless-chunks-v1",
        "stream_bytes": len(data), "stream_sha256": _sha256(data),
        "max_chunk_bytes": max_chunk_bytes, "chunk_count": len(chunks),
        "chunks": chunks,
        "truncated": False,
        "reassembly": "Sort by sequence; require contiguous byte ranges; concatenate exact text UTF-8 bytes.",
    }


def chunk_event_window(
    events: Iterable[Mapping[str, Any]], max_chunk_bytes: int = 256 * 1024,
) -> dict[str, Any]:
    materialized = [dict(event) for event in events]
    result = chunk_bytes_lossless(canonical_event_stream(materialized), max_chunk_bytes)
    result["event_count"] = len(materialized)
    return result


def reassemble_chunks(document: Mapping[str, Any]) -> bytes:
    chunks = sorted(document["chunks"], key=lambda chunk: chunk["sequence"])
    if document["chunk_count"] != len(chunks):
        raise ValueError("Chunk count mismatch")
    output = bytearray()
    expected_sequence = 0
    for chunk in chunks:
        if chunk["sequence"] != expected_sequence:
            raise ValueError("Missing, duplicate, or reordered chunk sequence")
        if chunk["byte_start"] != len(output):
            raise ValueError("Non-contiguous chunk byte range")
        payload = chunk["text"].encode("utf-8")
        if len(payload) != chunk["byte_count"] or chunk["byte_end"] - chunk["byte_start"] != len(payload):
            raise ValueError("Chunk byte count mismatch")
        if _sha256(payload) != chunk["sha256"]:
            raise ValueError("Chunk SHA256 mismatch")
        output.extend(payload)
        expected_sequence += 1
    if len(output) != document["stream_bytes"]:
        raise ValueError("Stream length mismatch")
    if _sha256(bytes(output)) != document["stream_sha256"]:
        raise ValueError("Stream SHA256 mismatch")
    return bytes(output)
